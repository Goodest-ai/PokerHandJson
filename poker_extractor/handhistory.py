"""Build a validated schema.Hand from a HandRecon, then run the validation gate."""
from __future__ import annotations

import os

from . import schema
from .reconstruct import HandRecon
from .validation import validate

# Game rule for this table: 7-2 offsuit bounty worth 3bb (configurable).
BOUNTY_ACTIVE = True
BOUNTY_TYPE = "72o"
BOUNTY_VALUE_BB = 3.0


def _action_to_schema(a, positions) -> schema.PlayerAction:
    return schema.PlayerAction(
        seat=a.seat, position=positions.get(a.seat), action=a.action,
        amount=round(a.amount, 2), to=(round(a.to, 2) if a.to is not None else None),
        all_in=a.all_in, inferred=a.inferred,
    )


def _is_72o(cards) -> bool:
    if not cards or len(cards) != 2:
        return False
    ranks = {c[0] for c in cards}
    suits = {c[1] for c in cards}
    return ranks == {"7", "2"} and len(suits) == 2


def _confidence(h: HandRecon) -> schema.Confidence:
    hero = [schema.CardRead(card=c, conf=round(cf, 2))
            for c, cf in zip(h.players.get("hero").hole_cards or [], h.hero_conf)] \
        if "hero" in h.players and h.players["hero"].hole_cards else []
    board = [schema.CardRead(card=c, conf=round(cf, 2))
             for c, cf in zip(h.board, h.board_conf)]
    stacks = {sid: round(p.stack_conf, 2) for sid, p in h.players.items()}
    card_confs = [c.conf for c in hero + board]
    min_card = min(card_confs) if card_confs else 0.0
    min_stack = min(stacks.values()) if stacks else 0.0
    return schema.Confidence(
        hand_level=round(min(min_card, min_stack), 2),
        hero_cards=hero, board=board, stacks=stacks,
        min_card_conf=round(min_card, 2), min_stack_conf=round(min_stack, 2),
    )


def build_hand(h: HandRecon, seq: int, video_name: str = "", max_seats: int = 7,
               disp_pot: float = 0.0) -> schema.Hand:
    positions = {seat: p.position for seat, p in h.players.items()}
    sb, bb = (h.blinds or (0.0, 0.0))

    players = [schema.Player(
        seat=seat, name=p.name, position=p.position, starting_stack=p.starting_stack,
        end_stack=p.end_stack, is_hero=p.is_hero, hole_cards=p.hole_cards,
        stack_conf=round(p.stack_conf, 2),
    ) for seat, p in h.players.items()]

    streets = [schema.Street(
        name=st.name, board=st.new_cards, pot_after=st.pot_after,
        actions=[_action_to_schema(a, positions) for a in st.actions],
    ) for st in h.streets]

    showdown = [schema.ShowdownEntry(
        seat=e["seat"], position=e.get("position"), cards=e.get("cards"),
        result=e.get("result"), amount=round(e.get("amount", 0.0), 2),
    ) for e in h.showdown]

    pots = [schema.Pot(amount=round(p["amount"], 2), eligible=p["eligible"]) for p in h.pots]

    # bounty: the 7-2o bounty is a preflop-play side bet, so it is inactive in bomb
    # pots (no preflop). holder_seat is set only when the 7-2o holder is KNOWN (we read
    # hero's cards; villains' are unread). collected only if that seat won with 7-2o.
    hero_cards = h.players["hero"].hole_cards if "hero" in h.players else None
    hero_won = any(e["seat"] == "hero" and e["result"] == "win" for e in h.showdown)
    hero_has_72o = _is_72o(hero_cards)
    bounty = schema.Bounty(
        active=BOUNTY_ACTIVE and not h.is_bomb,
        type=BOUNTY_TYPE, value_bb=BOUNTY_VALUE_BB,
        holder_seat=("hero" if hero_has_72o else None),
        collected=bool(hero_has_72o and hero_won),
    )

    counter = f"c{h.index}" if h.index is not None else "c?"
    stem = os.path.splitext(os.path.basename(video_name))[0] or "clip"
    hand = schema.Hand(
        hand_id=f"{stem}_{seq:04d}_{counter}",
        source=schema.Source(video=os.path.basename(video_name),
                             video_offset_sec=round(h.t_start, 1)),
        game=schema.Game(max_seats=max_seats,
                         stakes=schema.Stakes(sb=sb, bb=bb, ante=h.ante)),
        is_bomb_pot=h.is_bomb,
        button_seat=h.button_seat,
        hero={"seat": "hero", "position": positions.get("hero"), "hole_cards": hero_cards},
        players=players,
        board=h.board,
        streets=streets,
        pots=pots,
        showdown=showdown,
        result=schema.Result(pot=h.pot_total, rake=h.rake, uncalled_returned=round(h.uncalled, 2),
                             hero_net=h.hero_net, hero_net_stack=h.hero_net_stack),
        bounty=bounty,
        confidence=_confidence(h),
    )
    hand.validation = validate(h, hand, disp_pot)
    hand.needs_review = not hand.validation.gradeable
    hand.review_reasons = hand.validation.failures
    return hand


def build_session(hands: list[HandRecon], video_name: str = "", max_seats: int = 7):
    return [build_hand(h, i + 1, video_name, max_seats) for i, h in enumerate(hands)]
