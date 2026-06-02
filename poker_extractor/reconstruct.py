"""Turn the per-frame FrameState stream into per-hand reconstructions.

Pipeline:
  segment_hands()      -> split the stream into hands using the bomb-pot counter
  reconstruct_hand()   -> build a HandRecon (players, streets, actions, showdown)

Heuristics, in priority order, for action detection:
  - action bubble verb (fold/check/call/bet/raise/allin) when captured
  - bet-in-front amount + deltas for the chip amounts
  - displayed pot for per-street pot sizes
  - stack increase at hand end for the winner
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from .reader import FrameState

# Physical clockwise (to-the-left / dealing) order of the 7 seats, starting at
# hero. Validated/auto-flipped against the detected blinds at runtime.
DEAL_ORDER = ["hero", "LR", "MR", "TR", "TL", "ML", "LL"]

POSITIONS = {
    2: ["BTN", "BB"],
    3: ["BTN", "SB", "BB"],
    4: ["BTN", "SB", "BB", "CO"],
    5: ["BTN", "SB", "BB", "UTG", "CO"],
    6: ["BTN", "SB", "BB", "UTG", "HJ", "CO"],
    7: ["BTN", "SB", "BB", "UTG", "MP", "HJ", "CO"],
    8: ["BTN", "SB", "BB", "UTG", "UTG1", "MP", "HJ", "CO"],
    9: ["BTN", "SB", "BB", "UTG", "UTG1", "MP", "LJ", "HJ", "CO"],
}

STREET_BY_BOARD = {0: "preflop", 3: "flop", 4: "turn", 5: "river"}


# ---- small helpers ---------------------------------------------------------

def _mode(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return Counter(vals).most_common(1)[0][0]


def _ffill(seq):
    out, last = [], None
    for v in seq:
        if v is not None:
            last = v
        out.append(last)
    return out


def _mode_filter(seq, k=2):
    """Replace each element by the mode of its +/-k neighborhood (kills blips)."""
    out = []
    n = len(seq)
    for i in range(n):
        window = seq[max(0, i - k):min(n, i + k + 1)]
        out.append(_mode(window))
    return out


# ---- data classes ----------------------------------------------------------

@dataclass
class Action:
    seat: str
    action: str
    amount: float = 0.0
    to: Optional[float] = None
    all_in: bool = False


@dataclass
class StreetRecon:
    name: str
    new_cards: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    pot_after: Optional[float] = None


@dataclass
class PlayerRecon:
    seat: str
    name: str = ""
    starting_stack: Optional[float] = None
    position: Optional[str] = None
    is_hero: bool = False
    hole_cards: Optional[list] = None


@dataclass
class HandRecon:
    index: Optional[int]
    is_bomb: bool = False
    blinds: Optional[tuple] = None
    ante: float = 0.0
    button_seat: Optional[str] = None
    players: dict = field(default_factory=dict)        # seat -> PlayerRecon
    streets: list = field(default_factory=list)
    board: list = field(default_factory=list)
    showdown: list = field(default_factory=list)
    pot_total: Optional[float] = None
    hero_net: Optional[float] = None
    t_start: float = 0.0
    t_end: float = 0.0
    n_frames: int = 0
    confidence: float = 1.0
    needs_review: bool = False
    review_reasons: list = field(default_factory=list)


# ---- segmentation ----------------------------------------------------------

def segment_hands(states: list[FrameState]) -> list[tuple[Optional[int], list[FrameState]]]:
    """Split into (hand_index, frames) using the smoothed bomb-pot counter."""
    if not states:
        return []
    period = _mode([s.bomb[1] for s in states if s.bomb]) or 20
    raw = [s.bomb[0] if s.bomb else None for s in states]
    counters = _mode_filter(_ffill(raw), k=2)

    segments, start = [], 0
    for i in range(1, len(states)):
        if counters[i] != counters[start]:
            segments.append((counters[start], states[start:i]))
            start = i
    segments.append((counters[start], states[start:]))
    # drop ultra-short fragments (transition blips) by merging into previous
    merged = []
    for idx, frames in segments:
        if merged and len(frames) < 2:
            merged[-1] = (merged[-1][0], merged[-1][1] + frames)
        else:
            merged.append((idx, frames))
    for _, frames in merged:
        for s in frames:
            s.bomb = s.bomb  # noop; keep ref
    segments_out = merged
    # attach period for downstream
    return [(idx, frames) for idx, frames in segments_out]


# ---- per-hand reconstruction ----------------------------------------------

def _street_of(n_board: int) -> Optional[str]:
    return STREET_BY_BOARD.get(n_board)


def _occupied_seats(frames: list[FrameState]) -> list[str]:
    """Seats dealt in (occupied in the early frames), in DEAL_ORDER."""
    head = frames[: max(1, len(frames) // 3)]
    occ = set()
    for sid in DEAL_ORDER:
        votes = sum(1 for f in head if f.seats.get(sid) and f.seats[sid].occupied)
        if votes >= max(1, len(head) // 2):
            occ.add(sid)
    return [s for s in DEAL_ORDER if s in occ]


def _starting_stacks(frames, occ):
    out = {}
    for sid in occ:
        for f in frames:
            s = f.seats.get(sid)
            if s and s.stack is not None:
                out[sid] = s.stack + (s.bet or 0.0)
                break
    return out


def assign_positions(occ_in_order: list[str], button: Optional[str]) -> dict:
    if not occ_in_order:
        return {}
    n = len(occ_in_order)
    labels = POSITIONS.get(n, ["BTN", "SB", "BB"] + [f"P{i}" for i in range(n - 3)])
    if button not in occ_in_order:
        button = occ_in_order[0]
    bi = occ_in_order.index(button)
    rotated = occ_in_order[bi:] + occ_in_order[:bi]   # button first
    return {seat: labels[i] for i, seat in enumerate(rotated) if i < len(labels)}


def _detect_blinds_button(frames, occ, blinds):
    """Anchor on the SB (its initial bet ~= sb=1 is unique); BB is the next
    occupied seat clockwise, button is the occupied seat before SB."""
    if not blinds or not occ:
        return None, {}
    sb, bb = blinds
    pre = [f for f in frames if f.n_board == 0]
    sb_seat = None
    # earliest small positive bet ~= sb identifies the small blind
    for f in pre:
        for sid in occ:
            s = f.seats.get(sid)
            if s and s.bet is not None and abs(s.bet - sb) < 0.5:
                sb_seat = sid
                break
        if sb_seat:
            break
    if sb_seat is None:
        # fallback: earliest seat posting ~= bb is the big blind
        bb_seat = None
        for f in pre:
            for sid in occ:
                s = f.seats.get(sid)
                if s and s.bet is not None and abs(s.bet - bb) < 0.5:
                    bb_seat = sid
                    break
            if bb_seat:
                break
        if bb_seat is None:
            return None, {}
        i = occ.index(bb_seat)
        return occ[i - 2], {"sb": occ[i - 1], "bb": bb_seat}
    i = occ.index(sb_seat)
    bb_seat = occ[(i + 1) % len(occ)]
    button = occ[i - 1]
    return button, {"sb": sb_seat, "bb": bb_seat}


def _street_frames(frames):
    order = ["preflop", "flop", "turn", "river"]
    by_street = {k: [] for k in order}
    for f in frames:
        st = _street_of(f.n_board)
        if st:
            by_street[st].append(f)
    return by_street, order


def _reconstruct_actions(frames, occ, blinds, blind_seats, is_bomb):
    """Build per-street action lists from bet deltas, using bubbles for the verb
    and folds. Blind contributions are seeded so the post isn't re-counted as a
    call; folded players are dropped from later streets."""
    by_street, order = _street_frames(frames)
    streets = {}
    folded: set[str] = set()
    bb = blinds[1] if blinds else 0.0
    prev_count = 0

    for st in order:
        fr = by_street[st]
        if not fr and st != "preflop":
            continue

        # bomb pots have no preflop betting (everyone antes, straight to flop)
        if st == "preflop" and is_bomb:
            pot_after = max([f.pot for f in fr if f.pot is not None], default=None) if fr else None
            streets[st] = StreetRecon(st, new_cards=[], actions=[], pot_after=pot_after)
            continue

        contrib = {s: 0.0 for s in occ}
        if st == "preflop" and not is_bomb:
            if blind_seats.get("sb"):
                contrib[blind_seats["sb"]] = blinds[0]
            if blind_seats.get("bb"):
                contrib[blind_seats["bb"]] = bb
        cur_max = max(contrib.values()) if contrib else 0.0
        checked: set[str] = set()
        actions: list[Action] = []

        for f in fr:
            for sid in occ:
                if sid in folded:
                    continue
                s = f.seats.get(sid)
                if not s:
                    continue
                bet = s.bet or 0.0
                verb = s.action
                if verb == "fold":
                    actions.append(Action(sid, "fold"))
                    folded.add(sid)
                    continue
                if bet > contrib[sid] + 0.01:                # put more chips in
                    added = round(bet - contrib[sid], 2)
                    if bet > cur_max + 0.01:
                        act = "raise" if (st == "preflop" or cur_max > 0.01) else "bet"
                        cur_max = bet
                    else:
                        act = "call"
                    allin = verb == "allin" or (s.stack is not None and s.stack <= 0.01)
                    actions.append(Action(sid, act, amount=added, to=round(bet, 2),
                                          all_in=allin))
                    contrib[sid] = bet
                    checked.discard(sid)
                elif (verb == "check" and sid not in checked
                      and abs(bet - contrib[sid]) < 0.01 and bet >= cur_max - 0.01):
                    actions.append(Action(sid, "check"))
                    checked.add(sid)

        pot_after = max([f.pot for f in fr if f.pot is not None], default=None) if fr else None
        full = max((f.board for f in fr), key=lambda b: len([c for c in b if c.ok]),
                   default=[]) if fr else []
        full_cards = [str(c) for c in full if c.ok]
        new_cards = full_cards[prev_count:]
        prev_count = max(prev_count, len(full_cards))
        streets[st] = StreetRecon(st, new_cards=new_cards, actions=actions,
                                  pot_after=pot_after)
    return streets, order, folded


def reconstruct_hand(index, frames, video_period=20) -> HandRecon:
    h = HandRecon(index=index, n_frames=len(frames))
    h.t_start = frames[0].t
    h.t_end = frames[-1].t
    h.blinds = _mode([f.blinds for f in frames])
    h.is_bomb = bool(index is not None and index >= (video_period or 20))

    occ = _occupied_seats(frames)
    starts = _starting_stacks(frames, occ)

    # board (full, by max seen)
    full = max((f.board for f in frames), key=lambda b: len([c for c in b if c.ok]), default=[])
    h.board = [str(c) for c in full if c.ok]

    # hero cards (stable mode of valid pairs)
    hero_pairs = []
    for f in frames:
        hc = [str(c) for c in f.hero_cards if c.ok]
        if len(hc) == 2:
            hero_pairs.append(tuple(hc))
    hero_cards = list(_mode(hero_pairs)) if hero_pairs else None

    # ante for bomb pots ~ pot / players at first postflop frame
    if h.is_bomb and occ:
        first_pot = next((f.pot for f in frames if f.pot), None)
        if first_pot:
            h.ante = round(first_pot / len(occ), 2)

    button, blind_seats = (None, {})
    if not h.is_bomb:
        button, blind_seats = _detect_blinds_button(frames, occ, h.blinds)
    # Blinds (read from actual chip posts) are ground truth for the button.
    # Fall back to the detected dealer disc only when blinds gave us nothing
    # (e.g. bomb pots, which have no blinds).
    if button is None:
        disc = _mode([f.button_seat for f in frames if f.button_seat in occ])
        if disc:
            button = disc
            if not blind_seats and not h.is_bomb and len(occ) >= 2:
                bi = occ.index(disc)
                blind_seats = {"sb": occ[(bi + 1) % len(occ)],
                               "bb": occ[(bi + 2) % len(occ)]}
    h.button_seat = button
    positions = assign_positions(occ, button)

    for sid in occ:
        h.players[sid] = PlayerRecon(
            seat=sid,
            name=_mode([f.seats[sid].name for f in frames if f.seats.get(sid) and f.seats[sid].name]) or "",
            starting_stack=starts.get(sid),
            position=positions.get(sid),
            is_hero=(sid == "hero"),
            hole_cards=hero_cards if sid == "hero" else None,
        )

    streets, order, folded = _reconstruct_actions(frames, occ, h.blinds, blind_seats, h.is_bomb)
    # prepend blind / ante posts to preflop
    pf = streets.get("preflop")
    if pf is not None:
        posts = []
        if h.is_bomb:
            for sid in occ:
                posts.append(Action(sid, "post_ante", amount=h.ante))
        else:
            if blind_seats.get("sb"):
                posts.append(Action(blind_seats["sb"], "post_sb", amount=h.blinds[0]))
            if blind_seats.get("bb"):
                posts.append(Action(blind_seats["bb"], "post_bb", amount=h.blinds[1]))
        pf.actions = posts + pf.actions
    h.streets = [streets[s] for s in order if s in streets]

    # pot + hero net
    h.pot_total = _mode([f.pot for f in frames if f.pot is not None])
    pots = [f.pot for f in frames if f.pot is not None]
    if pots:
        h.pot_total = max(pots)
    if "hero" in occ and starts.get("hero") is not None:
        end_stack = None
        for f in reversed(frames):
            s = f.seats.get("hero")
            if s and s.stack is not None:
                end_stack = s.stack
                break
        if end_stack is not None:
            h.hero_net = round(end_stack - starts["hero"], 2)

    # showdown: winner by stack increase from start to end
    for sid in occ:
        end_stack = None
        for f in reversed(frames):
            s = f.seats.get(sid)
            if s and s.stack is not None:
                end_stack = s.stack
                break
        if end_stack is not None and starts.get(sid) is not None:
            if end_stack - starts[sid] > 0.5:
                h.showdown.append(("win", sid, round(end_stack - starts[sid], 2)))

    return h


def reconstruct_session(states: list[FrameState]) -> list[HandRecon]:
    period = _mode([s.bomb[1] for s in states if s.bomb]) or 20
    out = []
    prev_button = None
    for index, frames in segment_hands(states):
        if not frames:
            continue
        h = reconstruct_hand(index, frames, video_period=period)
        # carry button across bomb pots (no blinds to derive from)
        if h.button_seat is None and prev_button is not None:
            occ = list(h.players.keys())
            if prev_button in DEAL_ORDER:
                # advance to next occupied seat clockwise
                start = DEAL_ORDER.index(prev_button)
                for off in range(1, len(DEAL_ORDER) + 1):
                    cand = DEAL_ORDER[(start + off) % len(DEAL_ORDER)]
                    if cand in occ:
                        h.button_seat = cand
                        break
                pos = assign_positions([s for s in DEAL_ORDER if s in occ], h.button_seat)
                for sid, p in h.players.items():
                    p.position = pos.get(sid)
        if h.button_seat:
            prev_button = h.button_seat
        out.append(h)
    return out
