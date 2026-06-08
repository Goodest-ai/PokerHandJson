"""Turn the per-frame FrameState stream into per-hand reconstructions.

  segment_hands()       -> split the stream into hands via the bomb-pot counter
  reconstruct_session() -> a HandRecon per hand (two-pass, so each hand can use the
                           NEXT hand's starting stacks as its settled end stacks)

Actions are rebuilt by a position-ordered betting simulator (betting.py) fed by each
player's observed bet trajectory; nothing is fabricated to force reconciliation. Pot,
rake, and hero_net are derived from chip accounting and cross-checked.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Optional

from . import betting
from .betting import Action
from .reader import FrameState

# Physical clockwise (to-the-left / dealing) order of the 7 seats, starting at hero.
# Verified against the raw blind posts: BB is always the seat immediately after SB.
DEAL_ORDER = ["hero", "LL", "ML", "TL", "TR", "MR", "LR"]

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
EPS = 0.01


# ---- small helpers ---------------------------------------------------------

def _mode(values):
    vals = [v for v in values if v is not None]
    return Counter(vals).most_common(1)[0][0] if vals else None


def _ffill(seq):
    out, last = [], None
    for v in seq:
        if v is not None:
            last = v
        out.append(last)
    return out


def _mode_filter(seq, k=2):
    n = len(seq)
    return [_mode(seq[max(0, i - k):min(n, i + k + 1)]) for i in range(n)]


# ---- data classes ----------------------------------------------------------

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
    end_stack: Optional[float] = None
    position: Optional[str] = None
    is_hero: bool = False
    hole_cards: Optional[list] = None
    stack_conf: float = 0.0


@dataclass
class HandRecon:
    index: Optional[int]
    is_bomb: bool = False
    blinds: Optional[tuple] = None
    ante: float = 0.0
    button_seat: Optional[str] = None
    players: dict = field(default_factory=dict)
    streets: list = field(default_factory=list)
    board: list = field(default_factory=list)
    board_conf: list = field(default_factory=list)
    hero_conf: list = field(default_factory=list)
    showdown: list = field(default_factory=list)
    pots: list = field(default_factory=list)
    pot_total: Optional[float] = None
    rake: Optional[float] = None
    uncalled: float = 0.0
    hero_net: Optional[float] = None
    hero_net_stack: Optional[float] = None   # cross-check from stacks
    committed: dict = field(default_factory=dict)
    sim_flags: list = field(default_factory=list)
    t_start: float = 0.0
    t_end: float = 0.0
    n_frames: int = 0


# ---- segmentation ----------------------------------------------------------

def segment_hands(states: list[FrameState]):
    if not states:
        return []
    raw = [s.bomb[0] if s.bomb else None for s in states]
    counters = _mode_filter(_ffill(raw), k=2)
    segments, start = [], 0
    for i in range(1, len(states)):
        if counters[i] != counters[start]:
            segments.append((counters[start], states[start:i]))
            start = i
    segments.append((counters[start], states[start:]))
    merged = []
    for idx, frames in segments:
        if merged and len(frames) < 2:
            merged[-1] = (merged[-1][0], merged[-1][1] + frames)
        else:
            merged.append((idx, frames))
    return merged


# ---- field derivations -----------------------------------------------------

def _occupied_seats(frames):
    head = frames[: max(1, len(frames) // 3)]
    occ = set()
    for sid in DEAL_ORDER:
        votes = sum(1 for f in head if f.seats.get(sid) and f.seats[sid].occupied)
        if votes >= max(1, len(head) // 2):
            occ.add(sid)
    return [s for s in DEAL_ORDER if s in occ]


def _starting_stacks(frames, occ):
    # prefer clean preflop frames (board empty) to avoid boundary bleed-over from
    # the previous hand; fall back to any frame if preflop wasn't captured.
    preflop = [f for f in frames if f.n_board == 0]
    out = {}
    for sid in occ:
        got = False
        for f in (preflop or frames):
            s = f.seats.get(sid)
            if s and s.stack is not None:
                out[sid] = round(s.stack + (s.bet or 0.0), 2)
                got = True
                break
        if not got:
            for f in frames:
                s = f.seats.get(sid)
                if s and s.stack is not None:
                    out[sid] = round(s.stack + (s.bet or 0.0), 2)
                    break
    return out


def _last_stacks(frames, occ):
    out = {}
    for sid in occ:
        for f in reversed(frames):
            s = f.seats.get(sid)
            if s and s.stack is not None:
                out[sid] = s.stack
                break
    return out


def _final_board(frames):
    boards = [[c for c in f.board if c.ok] for f in frames]
    maxlen = max((len(b) for b in boards), default=0)
    if maxlen == 0:
        return [], []
    tail = boards[len(boards) * 2 // 3:]
    cands = [tuple(str(c) for c in b) for b in tail if len(b) == maxlen] \
        or [tuple(str(c) for c in b) for b in boards if len(b) == maxlen]
    final = Counter(cands).most_common(1)[0][0]
    # confidence per final-board card: best conf seen for that exact card/position
    conf = [0.0] * len(final)
    for b in boards:
        if len(b) >= len(final):
            for i, c in enumerate(b[:len(final)]):
                if str(c) == final[i]:
                    conf[i] = max(conf[i], c.conf)
    return list(final), conf


def _assign_street_frames(frames, final_board):
    by = {"preflop": [], "flop": [], "turn": [], "river": []}
    for f in frames:
        b = [str(c) for c in f.board if c.ok]
        k = len(b)
        if k not in STREET_BY_BOARD:
            continue
        if b != list(final_board[:k]):     # not a prefix -> contamination, skip
            continue
        by[STREET_BY_BOARD[k]].append(f)
    return by


def _hero_cards(frames):
    pairs = []
    for f in frames:
        hc = [c for c in f.hero_cards if c.ok]
        if len(hc) == 2:
            pairs.append((str(hc[0]), str(hc[1]), round(hc[0].conf, 2), round(hc[1].conf, 2)))
    if not pairs:
        return None, []
    key = _mode([(p[0], p[1]) for p in pairs])
    confs = [0.0, 0.0]
    for p in pairs:
        if (p[0], p[1]) == key:
            confs = [max(confs[0], p[2]), max(confs[1], p[3])]
    return list(key), confs


def assign_positions(occ_in_order, button):
    if not occ_in_order:
        return {}
    n = len(occ_in_order)
    labels = POSITIONS.get(n, ["BTN", "SB", "BB"] + [f"P{i}" for i in range(n - 3)])
    if button not in occ_in_order:
        button = occ_in_order[0]
    bi = occ_in_order.index(button)
    rotated = occ_in_order[bi:] + occ_in_order[:bi]
    return {seat: labels[i] for i, seat in enumerate(rotated) if i < len(labels)}


def _detect_blinds_button(frames, occ, blinds):
    if not blinds or not occ:
        return None, {}
    sb, bb = blinds
    pre = [f for f in frames if f.n_board == 0]
    sb_seat = None
    for f in pre:
        for sid in occ:
            s = f.seats.get(sid)
            if s and s.bet is not None and abs(s.bet - sb) < 0.5:
                sb_seat = sid
                break
        if sb_seat:
            break
    if sb_seat is None:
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
    return occ[i - 1], {"sb": sb_seat, "bb": occ[(i + 1) % len(occ)]}


# ---- per-hand reconstruction ----------------------------------------------

def _pos_order(occ, button):
    if button not in occ:
        button = occ[0]
    bi = occ.index(button)
    return occ[bi:] + occ[:bi]            # button first


def reconstruct_hand(index, frames, occ, starts, next_starts, period, prev_button):
    h = HandRecon(index=index, n_frames=len(frames))
    h.t_start, h.t_end = frames[0].t, frames[-1].t
    h.blinds = _mode([f.blinds for f in frames])
    h.is_bomb = bool(index is not None and period and index == period)

    final_board, board_conf = _final_board(frames)
    h.board, h.board_conf = final_board, board_conf
    hero_cards, hero_conf = _hero_cards(frames)
    h.hero_conf = hero_conf
    by_street = _assign_street_frames(frames, final_board)
    last_inhand = _last_stacks(frames, occ)
    disp_pot = max([f.pot for f in frames if f.pot is not None], default=0.0)

    # button / blinds (blinds = ground truth; disc only as fallback for bomb pots)
    button, blind_seats = (None, {})
    if not h.is_bomb:
        button, blind_seats = _detect_blinds_button(frames, occ, h.blinds)
    if button is None:
        disc = _mode([f.button_seat for f in frames if f.button_seat in occ])
        button = disc
    if button is None and prev_button is not None:    # carry-over (bomb pots)
        if prev_button in DEAL_ORDER:
            s = DEAL_ORDER.index(prev_button)
            for off in range(1, len(DEAL_ORDER) + 1):
                cand = DEAL_ORDER[(s + off) % len(DEAL_ORDER)]
                if cand in occ:
                    button = cand
                    break
    if button and not blind_seats and not h.is_bomb and len(occ) >= 2:
        bi = occ.index(button)
        blind_seats = {"sb": occ[(bi + 1) % len(occ)], "bb": occ[(bi + 2) % len(occ)]}
    h.button_seat = button
    positions = assign_positions(occ, button)
    order = _pos_order(occ, button)
    n = len(order)

    # ante for bomb pots
    if h.is_bomb and occ:
        first_pot = next((f.pot for f in frames if f.pot), None)
        if first_pot:
            h.ante = round(first_pot / len(occ), 2)

    # winner hint (rebuy-aware) for flagging "would fold the winner"
    winner_hint = set()
    for sid in occ:
        end = _settle_end(last_inhand.get(sid), next_starts.get(sid) if next_starts else None,
                          starts.get(sid), disp_pot)
        if end is not None and starts.get(sid) is not None and end - starts[sid] > 0.5:
            winner_hint.add(sid)

    committed_total = {s: 0.0 for s in occ}
    allin_seats: set = set()
    live = set(occ)
    streets = []

    # ----- preflop -----
    pf_actions = []
    if h.is_bomb:
        for sid in order:
            pf_actions.append(Action(sid, "post_ante", h.ante, h.ante))
            committed_total[sid] += h.ante
    else:
        sb_amt, bb_amt = h.blinds if h.blinds else (0.0, 0.0)
        committed = {s: 0.0 for s in occ}
        if blind_seats.get("sb"):
            committed[blind_seats["sb"]] = sb_amt
            pf_actions.append(Action(blind_seats["sb"], "post_sb", sb_amt, sb_amt))
        if blind_seats.get("bb"):
            committed[blind_seats["bb"]] = bb_amt
            pf_actions.append(Action(blind_seats["bb"], "post_bb", bb_amt, bb_amt))
        seeded = {blind_seats.get("sb"): sb_amt, blind_seats.get("bb"): bb_amt}
        obs = betting.extract_observations(by_street["preflop"], occ, seeded)
        first_idx = 3 if n >= 4 else 0
        acts, _cur, committed, live, flags = betting.simulate_street(
            order, first_idx, committed, bb_amt, obs, live, allin_seats, winner_hint)
        pf_actions += acts
        h.sim_flags += [f"preflop: {x}" for x in flags]
        for s in occ:
            committed_total[s] += committed[s]
        allin_seats |= {a.seat for a in acts if a.all_in}
    streets.append(("preflop", [], pf_actions))

    # ----- postflop streets, derived strictly from final board length -----
    nb = len(final_board)
    defs = []
    if nb >= 3:
        defs.append(("flop", list(final_board[:3])))
    if nb >= 4:
        defs.append(("turn", [final_board[3]]))
    if nb >= 5:
        defs.append(("river", [final_board[4]]))
    for stname, newcards in defs:
        if len([s for s in live if s not in allin_seats]) <= 1:
            streets.append((stname, newcards, []))           # no betting possible
            continue
        committed = {s: 0.0 for s in occ}
        obs = betting.extract_observations(by_street[stname], occ, {})
        acts, _cur, committed, live, flags = betting.simulate_street(
            order, 1, committed, 0.0, obs, live, allin_seats, winner_hint)
        h.sim_flags += [f"{stname}: {x}" for x in flags]
        for s in occ:
            committed_total[s] += committed[s]
        allin_seats |= {a.seat for a in acts if a.all_in}
        streets.append((stname, newcards, acts))

    # ----- chip accounting -----
    pot, uncalled, uncalled_seat = betting.account(committed_total)
    eff_committed = dict(committed_total)
    if uncalled_seat:
        eff_committed[uncalled_seat] = round(eff_committed[uncalled_seat] - uncalled, 2)
    h.pot_total, h.uncalled, h.committed = pot, uncalled, eff_committed

    # pot_after per street = cumulative matched commitment (non-decreasing)
    run, street_objs = 0.0, []
    cum = {s: 0.0 for s in occ}
    for (stname, newcards, acts) in streets:
        for a in acts:
            cum[a.seat] = round(cum[a.seat] + a.amount, 2)
        matched = _matched_pot(cum)
        run = max(run, matched)
        street_objs.append(StreetRecon(stname, newcards, acts, round(run, 2)))
    h.streets = street_objs

    # ----- settled end stacks, winners, gross awards, rake, hero_net -----
    contenders = set(live)            # did not fold
    end_stacks, gross = {}, {}
    for sid in occ:
        end = _settle_end(last_inhand.get(sid), next_starts.get(sid) if next_starts else None,
                          starts.get(sid), pot)
        end_stacks[sid] = end
    winners = {s for s in contenders
               if end_stacks.get(s) is not None and starts.get(s) is not None
               and end_stacks[s] - starts[s] > 0.5}
    for w in winners:
        gross[w] = round((end_stacks[w] - starts[w]) + eff_committed.get(w, 0.0), 2)
    sum_gross = round(sum(gross.values()), 2)
    h.rake = round(pot - sum_gross, 2) if (pot and gross) else (0.0 if pot == 0 else None)
    if h.rake is not None and (h.rake < -EPS or (pot and h.rake > 0.2 * pot)):
        h.sim_flags.append(f"implausible rake {h.rake}")
        h.rake = None

    h.pots = betting.side_pots(eff_committed, contenders)

    # showdown entries (winners + contenders who saw it through)
    for w in winners:
        h.showdown.append({"seat": w, "position": positions.get(w),
                           "cards": hero_cards if w == "hero" else None,
                           "result": "win", "amount": gross.get(w, 0.0)})
    if len(contenders) >= 2:
        for c in contenders - winners:
            h.showdown.append({"seat": c, "position": positions.get(c),
                               "cards": hero_cards if c == "hero" else None,
                               "result": "lose", "amount": 0.0})

    # hero_net from action accounting, cross-checked against stacks
    hero_committed = eff_committed.get("hero", 0.0)
    if "hero" in occ:
        if "hero" in winners:
            h.hero_net = round(gross.get("hero", 0.0) - hero_committed, 2)
        else:
            h.hero_net = round(-hero_committed, 2)
        if end_stacks.get("hero") is not None and starts.get("hero") is not None:
            h.hero_net_stack = round(end_stacks["hero"] - starts["hero"], 2)

    # ----- players -----
    for sid in occ:
        h.players[sid] = PlayerRecon(
            seat=sid,
            name=_mode([f.seats[sid].name for f in frames
                        if f.seats.get(sid) and f.seats[sid].name]) or "",
            starting_stack=starts.get(sid),
            end_stack=end_stacks.get(sid),
            position=positions.get(sid),
            is_hero=(sid == "hero"),
            hole_cards=hero_cards if sid == "hero" else None,
            stack_conf=round(_mode([f.seats[sid].stack_conf for f in frames
                                    if f.seats.get(sid)]) or 0.0, 2),
        )
    return h


def _matched_pot(cum):
    """Pot from cumulative committed, returning the uncalled excess of the top
    contributor (mirrors betting.account but for a running tally)."""
    amts = sorted((v for v in cum.values() if v > EPS), reverse=True)
    total = sum(amts)
    if len(amts) < 2:
        return 0.0
    return round(total - max(0.0, amts[0] - amts[1]), 2)


def _settle_end(last_inhand, next_start, start, pot):
    """A player's settled end stack. Prefer the next hand's start (after the pot
    award animation settles); fall back to the last in-hand reading. Detect a
    between-hand rebuy (jump far larger than the pot) and ignore it."""
    if next_start is None:
        return last_inhand
    if last_inhand is None:
        return next_start
    delta = next_start - last_inhand
    if delta > (pot or 0) + 1.0:          # rebuy, not winnings
        return last_inhand
    return next_start


def reconstruct_session(states):
    segs = segment_hands(states)
    period = _mode([s.bomb[1] for s in states if s.bomb]) or 20
    info = []
    for idx, frames in segs:
        if not frames:
            continue
        occ = _occupied_seats(frames)
        info.append((idx, frames, occ, _starting_stacks(frames, occ)))

    out, prev_button = [], None
    for i, (idx, frames, occ, starts) in enumerate(info):
        next_starts = info[i + 1][3] if i + 1 < len(info) else None
        h = reconstruct_hand(idx, frames, occ, starts, next_starts, period, prev_button)
        if h.button_seat:
            prev_button = h.button_seat
        out.append(h)
    return out
