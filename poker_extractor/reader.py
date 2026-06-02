"""Per-frame state reader: one frame -> a FrameState describing the table.

Uses a single full-frame OCR pass (ocr.read_all) binned into layout regions for
text fields, plus cards.py for community/hero cards. Every field is best-effort;
downstream temporal smoothing (segment.py) cleans up noise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from . import cards as cardmod
from . import ocr
from .layout import Layout, crop


def _roi_has_digit(frame: np.ndarray, box) -> bool:
    """Cheap gate: does this ROI contain a bright (white) digit, i.e. a bet chip?
    Avoids running OCR on empty felt for non-betting seats."""
    roi = crop(frame, box)
    if roi.size == 0:
        return False
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    return (gray > 200).mean() > 0.01

# order matters; "allin" must be checked before "call"/"bet". Note bare "all"
# is intentionally absent ("call" contains the substring "all").
ACTION_KEYWORDS = [
    ("fold", "fold"),
    ("raise", "raise"),
    ("allin", "allin"),
    ("check", "check"),
    ("call", "call"),
    ("bet", "bet"),
]

MAX_PLAUSIBLE_BET = 1_000_000  # guards against the table-ID watermark etc.

EMPTY_TOKENS = {"empty", "emptyy", "empfy"}


def parse_action(text: str) -> Optional[str]:
    t = text.lower().replace(" ", "")
    for key, verb in ACTION_KEYWORDS:
        if key in t:
            return verb
    return None


@dataclass
class SeatState:
    id: str
    occupied: bool = False
    name: str = ""
    stack: Optional[float] = None
    bet: Optional[float] = None
    action: Optional[str] = None      # last action verb from the bubble
    cards: list = field(default_factory=list)
    stack_conf: float = 0.0


@dataclass
class FrameState:
    idx: int
    t: float
    pot: Optional[float] = None
    board: list = field(default_factory=list)
    hero_cards: list = field(default_factory=list)
    blinds: Optional[tuple] = None
    bomb: Optional[tuple] = None        # (counter, period) e.g. (18, 20)
    table_id: Optional[str] = None
    seats: dict = field(default_factory=dict)
    button_seat: Optional[str] = None

    @property
    def is_bomb_now(self) -> bool:
        return bool(self.bomb and self.bomb[0] >= self.bomb[1])

    @property
    def n_board(self) -> int:
        return len([c for c in self.board if c.ok])


def read_frame(frame: np.ndarray, lay: Layout, idx: int = 0, t: float = 0.0) -> FrameState:
    dets = ocr.read_all(frame)
    fs = FrameState(idx=idx, t=t)

    # center info: blinds + bomb counter + table id
    info_txt, _ = ocr.collect(dets, lay.regions["center_info"], pad=0.01)
    fs.blinds = ocr.parse_blinds(info_txt)
    fs.bomb = ocr.parse_bomb_counter(info_txt)
    fs.table_id = ocr.parse_table_id(info_txt)

    # pot
    pot_txt, _ = ocr.collect(dets, lay.regions["pot_text"], pad=0.01)
    fs.pot = ocr.parse_pot(pot_txt)

    # cards
    fs.board = cardmod.read_board(crop(frame, lay.regions["board"]))
    fs.hero_cards = cardmod.read_fixed_n(crop(frame, lay.regions["hero_cards"]), 2)

    # seats
    for s in lay.seats:
        ss = SeatState(id=s.id)
        name_txt, _ = ocr.collect(dets, s.name, pad=0.005)
        stack_txt, stack_conf = ocr.collect(dets, s.stack, pad=0.005)
        bet_txt, _ = ocr.collect(dets, s.bet, pad=0.005)
        bubble_txt, _ = ocr.collect(dets, s.bubble, pad=0.005)

        name_l = name_txt.lower().strip()
        is_empty = (not name_txt) or any(tok in name_l for tok in EMPTY_TOKENS)
        ss.stack = ocr.parse_amount(stack_txt)
        ss.bet = ocr.parse_amount(bet_txt)
        if ss.bet is not None and ss.bet > MAX_PLAUSIBLE_BET:
            ss.bet = None
        ss.action = parse_action(bubble_txt)
        ss.stack_conf = stack_conf
        # occupied if we got a non-"Empty" name or a stack reading
        ss.occupied = (not is_empty) and (bool(name_txt) or ss.stack is not None)
        ss.name = name_txt if ss.occupied else ""
        # the full-frame OCR often misses the small lone bet digit next to the
        # chip icon -> targeted, upscaled OCR on the bet ROI for occupied seats
        if ss.bet is None and ss.occupied and _roi_has_digit(frame, s.bet):
            val, _ = ocr.read_number(crop(frame, s.bet))
            if val is not None and val <= MAX_PLAUSIBLE_BET:
                ss.bet = val
        if s.id == "hero":
            ss.occupied = True
            ss.cards = fs.hero_cards
        fs.seats[s.id] = ss

    fs.button_seat = _detect_button(dets, lay)
    return fs


def _detect_button(dets, lay) -> Optional[str]:
    """Map an isolated 'D' dealer-button token to the nearest seat."""
    best_seat, best_d2 = None, 0.02 ** 2 * 20  # generous distance cap
    centers = {s.id: ((s.name[0] + s.name[2]) / 2, (s.name[1] + s.name[3]) / 2)
               for s in lay.seats}
    for d in dets:
        tok = d.text.strip().upper().strip("()[]")
        if tok != "D":
            continue
        for sid, (cx, cy) in centers.items():
            d2 = (d.cx - cx) ** 2 + (d.cy - cy) ** 2
            if d2 < best_d2:
                best_d2, best_seat = d2, sid
    return best_seat
