"""Card detection & classification for PPPoker's 4-color deck.

Deck colors: spade=black, heart=red, diamond=blue, club=green. So suit is read
from the color of the top-left corner glyph, and rank from OCR of that glyph.

Two segmentation modes:
  - board / exposed villain cards: cards have small gaps -> contour detection.
  - hero hole cards: always exactly 2, fanned and overlapping -> split the white
    card area into N equal columns (each column keeps its own top-left corner).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from .ocr import get_reader

WHITE_THRESH = 170


@dataclass
class Card:
    rank: str            # "A","K","Q","J","T","9".."2", or "?"
    suit: str            # "s","h","d","c", or "?"
    conf: float = 0.0

    def __str__(self) -> str:
        return f"{self.rank}{self.suit}"

    @property
    def ok(self) -> bool:
        return self.rank != "?" and self.suit != "?"


def _white_mask(region: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, WHITE_THRESH, 255, cv2.THRESH_BINARY)
    return th


def detect_card_boxes(region: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Find separated card rectangles (x,y,w,h) left-to-right (board/showdown)."""
    th = _white_mask(region)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rh, rw = region.shape[:2]
    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < 0.04 * rw * rh:
            continue
        if not (0.45 < w / h < 1.05):
            continue
        if (th[y:y + h, x:x + w] > 0).mean() < 0.55:   # must be mostly white
            continue
        boxes.append((x, y, w, h))
    boxes.sort(key=lambda b: b[0])
    return boxes


def _union_card_bbox(region: np.ndarray) -> Optional[tuple[int, int, int, int]]:
    """Bounding box of all white card pixels in the region (for hero split)."""
    th = _white_mask(region)
    # keep only sizeable white blobs
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rh, rw = region.shape[:2]
    xs0, ys0, xs1, ys1 = [], [], [], []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w * h < 0.04 * rw * rh:
            continue
        if (th[y:y + h, x:x + w] > 0).mean() < 0.55:
            continue
        xs0.append(x); ys0.append(y); xs1.append(x + w); ys1.append(y + h)
    if not xs0:
        return None
    return (min(xs0), min(ys0), max(xs1), max(ys1))


def classify_suit(corner: np.ndarray) -> str:
    """Suit from the dominant ink color in a card's top-left corner."""
    hsv = cv2.cvtColor(corner, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    white_bg = (v > 180) & (s < 45)
    ink = ~white_bg
    black = ink & (v < 110) & (s < 80)
    sat = ink & (s >= 80) & (v >= 80)
    n_black = int(black.sum())
    hues = h[sat]
    n_red = int(((hues < 12) | (hues > 165)).sum())
    n_green = int(((hues >= 35) & (hues <= 85)).sum())
    n_blue = int(((hues >= 90) & (hues <= 135)).sum())
    counts = {"s": n_black, "h": n_red, "c": n_green, "d": n_blue}
    best = max(counts, key=counts.get)
    return best if counts[best] >= 15 else "?"


def classify_rank(corner: np.ndarray) -> tuple[str, float]:
    up = cv2.resize(corner, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    res = get_reader().readtext(up, allowlist="0123456789TJQKA", detail=1)
    if not res:
        return "?", 0.0
    res.sort(key=lambda r: -r[2])
    txt = res[0][1].upper().strip()
    txt = txt.replace("10", "T").replace("1O", "T").replace("IO", "T")
    if txt and txt[0] in "AKQJT98765432":
        return txt[0], float(res[0][2])
    return "?", float(res[0][2])


def _classify_corner(card: np.ndarray) -> Card:
    h, w = card.shape[:2]
    corner = card[0:int(h * 0.48), 0:int(w * 0.62)]
    suit = classify_suit(corner)
    rank, conf = classify_rank(corner)
    return Card(rank, suit, conf)


def read_board(region: np.ndarray) -> list[Card]:
    """Read 0/3/4/5 community cards from the board strip."""
    out = []
    for (x, y, w, h) in detect_card_boxes(region):
        out.append(_classify_corner(region[y:y + h, x:x + w]))
    return out


def read_fixed_n(region: np.ndarray, n: int) -> list[Card]:
    """Read exactly n overlapping cards (hero hole cards) by column split."""
    bb = _union_card_bbox(region)
    if bb is None:
        return []
    x0, y0, x1, y1 = bb
    step = (x1 - x0) / n
    out = []
    for i in range(n):
        cx0 = int(x0 + i * step)
        cx1 = int(x0 + (i + 1) * step) + (4 if i < n - 1 else 0)  # tiny overlap pad
        out.append(_classify_corner(region[y0:y1, cx0:min(cx1, region.shape[1])]))
    return out
