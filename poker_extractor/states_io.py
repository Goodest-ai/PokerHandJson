"""Serialize the FrameState stream to JSONL so reconstruction can iterate
without re-running the expensive OCR pass."""
from __future__ import annotations

import dataclasses
import json
from typing import Iterator

from .cards import Card
from .reader import FrameState, SeatState


def frame_to_dict(fs: FrameState) -> dict:
    return dataclasses.asdict(fs)


def dict_to_frame(d: dict) -> FrameState:
    seats = {}
    for k, v in d.get("seats", {}).items():
        v = dict(v)
        v["cards"] = [Card(**c) for c in v.get("cards", [])]
        seats[k] = SeatState(**v)
    return FrameState(
        idx=d["idx"], t=d["t"], pot=d.get("pot"),
        board=[Card(**c) for c in d.get("board", [])],
        hero_cards=[Card(**c) for c in d.get("hero_cards", [])],
        blinds=tuple(d["blinds"]) if d.get("blinds") else None,
        bomb=tuple(d["bomb"]) if d.get("bomb") else None,
        table_id=d.get("table_id"),
        seats=seats,
        button_seat=d.get("button_seat"),
    )


def load_jsonl(path: str) -> list[FrameState]:
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(dict_to_frame(json.loads(line)))
    return out
