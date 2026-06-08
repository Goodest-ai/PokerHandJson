"""Per-hand validation gate. A hand is `gradeable` only if every check passes;
the backtester discards non-gradeable hands rather than trust them.

Checks are intentionally strict: a wrong value is worse than a missing one.
"""
from __future__ import annotations

from . import schema
from .reconstruct import DEAL_ORDER, HandRecon, assign_positions

POST = {"post_sb", "post_bb", "post_ante"}
MIN_CARD_CONF = 0.60


def _hero_net_tol(hand) -> float:
    bb = hand.game.stakes.bb or 2.0
    return max(1.0 * bb, 1.0)


def validate(h: HandRecon, hand: schema.Hand, disp_pot) -> schema.Validation:
    f: list[str] = []
    occ = [p.seat for p in hand.players]
    street_actions = [(st, a) for st in hand.streets for a in st.actions]
    acted = {a.seat for _, a in street_actions}

    # --- actions_complete: everyone dealt in is accounted for; betting closed ---
    missing = [s for s in occ if s not in acted]
    unclosed = [x for x in h.sim_flags if "did not close" in x]
    actions_complete = (not missing) and (not unclosed)
    if missing:
        f.append(f"no action recorded for {missing}")
    if unclosed:
        f.append("a betting round did not close from observations")

    # --- no_double_act: no seat acts twice consecutively within a street ---
    no_double = True
    for st in hand.streets:
        prev = None
        for a in st.actions:
            if a.action in POST:
                prev = None
                continue
            if a.seat == prev:
                no_double = False
                f.append(f"{st.name}: {a.seat} acts twice consecutively")
            prev = a.seat

    # --- actions_ordered: simulator enforces position order; ok unless flagged ---
    contradictions = [x for x in h.sim_flags if "would-fold winner" in x]
    actions_ordered = no_double and not unclosed and not contradictions
    f.extend(contradictions)

    # --- position consistency: positions are determined by button_seat ---
    seats = {p.seat for p in hand.players}
    occ_order = [s for s in DEAL_ORDER if s in seats]
    expected_pos = assign_positions(occ_order, hand.button_seat)
    position_consistent = hand.button_seat is not None and all(
        p.position == expected_pos.get(p.seat) for p in hand.players)
    if hand.button_seat is None:
        f.append("button_seat unknown -> positions undetermined")
    elif not position_consistent:
        bad = [(p.seat, p.position, expected_pos.get(p.seat))
               for p in hand.players if p.position != expected_pos.get(p.seat)]
        f.append(f"positions inconsistent with button {hand.button_seat}: {bad}")

    # --- board concatenation: per-street boards must concatenate to the final board ---
    cum = []
    for st in hand.streets:
        cum += st.board
    board_concat = (cum == hand.board)
    if not board_concat:
        f.append(f"street boards {cum} do not concatenate to final board {hand.board}")

    streets_ok = True
    pa_prev = -1.0
    for st in hand.streets:
        if st.name == "flop" and len(st.board) != 3:
            streets_ok = False
        if st.name in ("turn", "river") and len(st.board) != 1:
            streets_ok = False
        if st.pot_after is not None:
            if st.pot_after < pa_prev - 0.01:
                streets_ok = False
                f.append(f"pot decreased at {st.name}: {st.pot_after} < {pa_prev}")
            pa_prev = max(pa_prev, st.pot_after)
    if not streets_ok and board_concat:
        f.append("streets not well-formed (card counts or pot monotonicity)")

    # --- pot reconciles: amounts -> pot, awards + rake == pot ---
    total_amt = round(sum(a.amount for _, a in street_actions), 2)
    computed_pot = round(total_amt - hand.result.uncalled_returned, 2)
    pot = hand.result.pot
    sum_gross = round(sum(s.amount for s in hand.showdown if s.result == "win"), 2)
    rake = hand.result.rake
    pot_reconciles = (
        pot is not None
        and abs(computed_pot - pot) < 0.1
        and rake is not None and rake >= -0.01
        and abs((sum_gross + rake) - pot) < 0.1
    )
    if not pot_reconciles:
        f.append(f"pot does not reconcile (amounts {total_amt}, pot {pot}, "
                 f"awards {sum_gross}, rake {rake})")

    # --- hero_net reconciles (action accounting vs stack delta) ---
    hn, hns = hand.result.hero_net, hand.result.hero_net_stack
    if hn is None:
        hero_net_ok = False
        f.append("hero_net not computable")
    elif hns is None:
        hero_net_ok = False
        f.append("hero_net has no stack cross-check")
    else:
        hero_net_ok = abs(hn - hns) <= _hero_net_tol(hand)
        if not hero_net_ok:
            f.append(f"hero_net {hn} disagrees with stack delta {hns}")

    # --- hero cards present ---
    hero_cards = hand.hero.get("hole_cards")
    hero_cards_present = bool(hero_cards) and len(hero_cards) == 2
    if not hero_cards_present:
        f.append("hero hole cards not read")

    # --- min card confidence ---
    confs = [c.conf for c in hand.confidence.hero_cards] + \
            [c.conf for c in hand.confidence.board]
    min_conf_ok = (min(confs) >= MIN_CARD_CONF) if confs else False
    if confs and min(confs) < MIN_CARD_CONF:
        f.append(f"low card confidence (min {min(confs):.2f})")

    checks = schema.ValidationChecks(
        actions_complete=actions_complete,
        actions_ordered=actions_ordered,
        no_double_act=no_double,
        position_consistent=position_consistent,
        board_concat_consistent=board_concat,
        streets_well_formed=streets_ok,
        pot_reconciles=pot_reconciles,
        hero_net_reconciles=hero_net_ok,
        hero_cards_present=hero_cards_present,
        min_card_conf_ok=min_conf_ok,
    )
    gradeable = all(vars(checks).values())
    return schema.Validation(gradeable=gradeable, checks=checks, failures=f)
