"""Write reconstructed hands to JSON."""
from __future__ import annotations

import json
import os

from . import schema


def write_hands_json(hands: list[schema.Hand], path: str) -> None:
    data = [h.model_dump() for h in hands]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_per_hand(hands: list[schema.Hand], out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    for h in hands:
        with open(os.path.join(out_dir, f"{h.hand_id}.json"), "w", encoding="utf-8") as f:
            json.dump(h.model_dump(), f, indent=2)


def summary(hands: list[schema.Hand]) -> str:
    n = len(hands)
    flagged = sum(1 for h in hands if h.needs_review)
    bombs = sum(1 for h in hands if h.is_bomb_pot)
    lines = [f"{n} hands  ({bombs} bomb pots, {flagged} need review)"]
    for h in hands:
        flag = "  [review] " + "; ".join(h.review_reasons) if h.needs_review else ""
        lines.append(f"  {h.hand_id}  t={h.source.video_offset_sec:.0f}s  "
                     f"pot={h.result.pot} hero_net={h.result.hero_net}"
                     f"  conf={h.confidence}{flag}")
    return "\n".join(lines)
