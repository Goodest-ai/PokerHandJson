"""Convert a HandRecon into the validated schema.Hand JSON, with QA checks."""
from __future__ import annotations

import os
from typing import Optional

from . import schema
from .reconstruct import HandRecon

CHIP_TOLERANCE = 0.10   # 10% mismatch allowed before flagging chip-conservation


def _street_to_schema(st, positions) -> schema.Street:
    actions = []
    for a in st.actions:
        actions.append(schema.PlayerAction(
            seat=a.seat, position=positions.get(a.seat),
            action=a.action, amount=round(a.amount, 2),
            to=(round(a.to, 2) if a.to is not None else None),
            all_in=a.all_in,
        ))
    return schema.Street(name=st.name, board=st.new_cards, actions=actions,
                         pot_after=st.pot_after)


def _qa(h: HandRecon, hand: schema.Hand) -> tuple[float, bool, list[str]]:
    reasons: list[str] = []
    conf = 1.0

    # incomplete hand (joined mid-hand or counter unknown)
    if h.index is None:
        reasons.append("unknown hand counter")
    if h.n_frames < 3:
        reasons.append("very few frames captured")

    # button / positions
    if h.button_seat is None:
        reasons.append("dealer button not determined")
        conf -= 0.2

    # hero hole cards
    hero = h.players.get("hero")
    if hero and not hero.hole_cards:
        reasons.append("hero hole cards not read")
        conf -= 0.2

    # players with no actions but who reached showdown / changed stack
    acted = {a.seat for st in hand.streets for a in st.actions}
    for seat, p in h.players.items():
        if seat == "hero":
            continue
        if seat not in acted and not h.is_bomb:
            reasons.append(f"no actions captured for {seat}")
            conf -= 0.1

    # chip conservation: total wagered ~= final pot
    wagered = sum(a.amount for st in hand.streets for a in st.actions)
    if h.pot_total and wagered > 0:
        rel = abs(wagered - h.pot_total) / h.pot_total
        if rel > CHIP_TOLERANCE:
            reasons.append(f"chip mismatch: wagered {wagered:.2f} vs pot {h.pot_total:.2f}")
            conf -= 0.2

    conf = max(0.0, round(conf, 2))
    return conf, bool(reasons), reasons


def build_hand(h: HandRecon, seq: int, video_name: str = "",
               max_seats: int = 7) -> schema.Hand:
    positions = {seat: p.position for seat, p in h.players.items()}
    sb, bb = (h.blinds or (None, None))

    players = []
    for seat, p in h.players.items():
        players.append(schema.Player(
            seat=seat, name=p.name, position=p.position,
            starting_stack=p.starting_stack, is_hero=p.is_hero,
            hole_cards=p.hole_cards,
        ))

    showdown = []
    for entry in h.showdown:
        result, seat, amount = entry
        showdown.append(schema.ShowdownEntry(
            seat=seat, position=positions.get(seat), cards=None,
            result=result, amount=amount,
        ))

    counter = f"c{h.index}" if h.index is not None else "c?"
    stem = os.path.splitext(os.path.basename(video_name))[0] or "clip"
    hand = schema.Hand(
        hand_id=f"{stem}_{seq:04d}_{counter}",
        source=schema.Source(video=os.path.basename(video_name),
                             video_offset_sec=round(h.t_start, 1)),
        game=schema.Game(max_seats=max_seats,
                         stakes=schema.Stakes(sb=sb or 0, bb=bb or 0, ante=h.ante)),
        table_id=None,
        is_bomb_pot=h.is_bomb,
        button_seat=h.button_seat,
        hero={"seat": "hero",
              "position": positions.get("hero"),
              "hole_cards": (h.players["hero"].hole_cards if "hero" in h.players else None)},
        players=players,
        board=h.board,
        streets=[_street_to_schema(st, positions) for st in h.streets],
        showdown=showdown,
        result=schema.Result(pot=h.pot_total, rake=0.0, hero_net=h.hero_net),
    )
    conf, needs_review, reasons = _qa(h, hand)
    hand.confidence = conf
    hand.needs_review = needs_review
    hand.review_reasons = reasons
    return hand


def build_session(hands: list[HandRecon], video_name: str = "",
                  max_seats: int = 7) -> list[schema.Hand]:
    return [build_hand(h, i + 1, video_name, max_seats) for i, h in enumerate(hands)]
