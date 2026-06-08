"""Position-ordered betting-round reconstruction and chip accounting.

The reducer's job is to turn each player's observed *bet-in-front trajectory*
(which is monotonic within a street) into a faithful, ordered, COMPLETE action
sequence — without fabricating chips. Key rules:

  - Walk players in true betting order (clockwise from first-to-act), looping
    rounds until the bet is matched or only one player remains.
  - Classify each turn from the player's observed bet levels vs the current bet:
    raise (new high), call (matches), check (nothing to call), fold (faces a bet
    and never reaches it). A fold that wasn't seen as a bubble but is FORCED by
    the rules (player committed less than the bet and is not the winner) is
    inferred and marked `inferred=True`; anything genuinely ambiguous raises a flag.
  - Chip accounting handles uncalled bets: the excess of the largest commitment
    over the second-largest is returned, so pot = sum(committed) − uncalled.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

EPS = 0.01


@dataclass
class Action:
    seat: str
    action: str                 # post_sb|post_bb|post_ante|fold|check|call|bet|raise
    amount: float = 0.0         # incremental chips committed by THIS action
    to: Optional[float] = None  # total street bet level after the action
    all_in: bool = False
    inferred: bool = False      # not directly observed (forced by the rules)


@dataclass
class Obs:
    """What we observed about one player on one street."""
    levels: list = field(default_factory=list)  # sorted distinct bet-in-front values
    final: float = 0.0                          # max commitment this street
    fold_seen: bool = False
    allin: bool = False
    present: bool = False
    entering_stack: float = 0.0                 # max stack reading this street


def extract_observations(frames, occ, seeded: dict) -> dict:
    """Per-seat Obs for one street's frames. `seeded` = pre-committed blinds."""
    obs = {}
    for sid in occ:
        vals, fold_seen, allin, present = set(), False, False, False
        stacks = []
        for f in frames:
            s = f.seats.get(sid)
            if not s:
                continue
            if s.bet is not None:
                present = True
                if s.bet > EPS:
                    vals.add(round(s.bet, 2))
            if s.action == "fold":
                fold_seen = True
            if s.action == "allin":
                allin = True
            if s.stack is not None and s.occupied:
                stacks.append(s.stack)
                if s.stack <= EPS:
                    allin = True
        seed = seeded.get(sid, 0.0)
        if seed > EPS:
            vals.add(round(seed, 2))
        levels = sorted(vals)
        obs[sid] = Obs(levels=levels, final=(max(levels) if levels else seed),
                       fold_seen=fold_seen, allin=allin, present=present,
                       entering_stack=(max(stacks) if stacks else 0.0))
    return obs


def simulate_street(order: list, first_idx: int, committed: dict,
                    current_bet: float, obs: dict, live: set,
                    allin_seats: Optional[set] = None,
                    winner_hint: Optional[set] = None):
    """Simulate one betting round. Returns (actions, current_bet, committed, live, flags).
    `allin_seats` are already all-in from a prior street (cannot act)."""
    actions: list[Action] = []
    flags: list[str] = []
    n = len(order)
    if n == 0:
        return actions, current_bet, committed, live, flags
    winner_hint = winner_hint or set()
    allin_done = set(allin_seats or set())
    to_act = set(p for p in order if p in live and p not in allin_done)
    i = first_idx
    guard = 0
    while to_act and guard < n * 12:
        guard += 1
        p = order[i % n]
        i += 1
        if p not in live or p not in to_act or p in allin_done:
            to_act.discard(p)
            continue
        o = obs.get(p) or Obs()
        c = round(committed.get(p, 0.0), 2)
        nxt = next((L for L in o.levels if L > c + EPS), None)

        if c >= current_bet - EPS:
            # nothing to call: bet, fold (a player may fold when they could check),
            # or check
            if nxt is not None and nxt > current_bet + EPS:
                act = "bet" if current_bet <= EPS else "raise"
                committed[p] = nxt
                current_bet = nxt
                allin = o.allin and abs(nxt - o.final) < EPS
                actions.append(Action(p, act, round(nxt - c, 2), round(nxt, 2), allin))
                if allin:
                    allin_done.add(p)
                to_act = set(q for q in order if q in live and q not in allin_done) - {p}
            elif o.fold_seen:
                actions.append(Action(p, "fold"))
                live.discard(p)
                to_act.discard(p)
            else:
                actions.append(Action(p, "check"))
                to_act.discard(p)
        else:
            # facing a bet
            if nxt is not None and nxt > current_bet + EPS:
                committed[p] = nxt
                current_bet = nxt
                allin = o.allin and abs(nxt - o.final) < EPS
                actions.append(Action(p, "raise", round(nxt - c, 2), round(nxt, 2), allin))
                if allin:
                    allin_done.add(p)
                to_act = set(q for q in order if q in live and q not in allin_done) - {p}
            elif nxt is not None and abs(nxt - current_bet) < EPS:
                committed[p] = current_bet
                allin = o.allin and abs(current_bet - o.final) < EPS
                actions.append(Action(p, "call", round(current_bet - c, 2),
                                      round(current_bet, 2), allin))
                if allin:
                    allin_done.add(p)
                to_act.discard(p)
            else:
                # didn't reach the bet via observed levels.
                remaining = round(o.entering_stack - c, 2) if o.entering_stack else 0.0
                if o.allin and remaining > EPS and remaining < (current_bet - c) - EPS:
                    # all-in call for less than the full bet (short stack)
                    committed[p] = round(c + remaining, 2)
                    actions.append(Action(p, "call", remaining,
                                          round(c + remaining, 2), all_in=True))
                    allin_done.add(p)
                    to_act.discard(p)
                else:
                    forced = not o.fold_seen
                    if forced and p in winner_hint:
                        flags.append(f"would-fold winner {p}")
                    actions.append(Action(p, "fold", inferred=forced))
                    live.discard(p)
                    to_act.discard(p)

    if to_act:
        flags.append("street did not close")
    return actions, current_bet, committed, live, flags


def account_by_street(street_data):
    """Live-aware pot accounting, street by street.

    `street_data` = list of (contribs:{seat:amount_this_street}, folded_this:set,
    live_after:set). A chip is in the pot only if it was matched by another player
    who stayed live; chips matched only by players who FOLDED are dead money (still
    in the pot), but the aggressor's own excess over the highest *live* call is
    returned uncalled. This makes an all-fold-to-a-raise collect just the dead
    blinds (the raise is returned), per the room's convention.

    Returns (total_pot, uncalled_by_seat:{seat:amount}, pot_after:[cumulative per street]).
    """
    pot = 0.0
    uncalled: dict = {}
    pot_after = []
    for contribs, folded_this, live_after in street_data:
        # folded players' chips this street are dead money in the pot
        for p, amt in contribs.items():
            if p in folded_this and amt > EPS:
                pot += amt
        # among players still live, the matched level is the 2nd-highest contribution
        live_amts = sorted((contribs.get(p, 0.0) for p in live_after), reverse=True)
        matched = live_amts[1] if len(live_amts) >= 2 else 0.0
        for p in live_after:
            c = contribs.get(p, 0.0)
            pot += min(c, matched)
            if c > matched + EPS:
                uncalled[p] = round(uncalled.get(p, 0.0) + (c - matched), 2)
        pot_after.append(round(pot, 2))
    return round(pot, 2), uncalled, pot_after


def side_pots(committed: dict, contenders: set):
    """Layered side pots from per-seat total commitments. Returns a list of
    {amount, eligible:[seats]} from main pot outward. `contenders` = seats that
    did NOT fold (eligible to win). Folded players' chips still feed the pots."""
    vals = sorted(set(round(v, 2) for v in committed.values() if v > EPS))
    pots = []
    prev = 0.0
    for lv in vals:
        layer = round(lv - prev, 2)
        contributors = [s for s, v in committed.items() if round(v, 2) >= lv - EPS]
        amount = round(layer * len(contributors), 2)
        eligible = sorted(s for s in contributors if s in contenders)
        if amount > EPS:
            pots.append({"amount": amount, "eligible": eligible})
        prev = lv
    return pots
