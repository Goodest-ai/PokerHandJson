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
    lines = []
    for h in hands:
        g = "GRADEABLE" if h.validation.gradeable else "FLAGGED  "
        flag = ("  " + "; ".join(h.review_reasons)) if h.needs_review else ""
        lines.append(f"  {g} {h.hand_id}  t={h.source.video_offset_sec:.0f}s  "
                     f"pot={h.result.pot} rake={h.result.rake} hero_net={h.result.hero_net}"
                     f"{flag}")
    return "\n".join(lines)


def coverage_report(hands: list[schema.Hand]) -> str:
    """End-of-run report: N hands, % gradeable, histogram of failed checks."""
    from collections import Counter
    n = len(hands)
    gradeable = sum(1 for h in hands if h.validation.gradeable)
    bombs = sum(1 for h in hands if h.is_bomb_pot)
    fail_checks = Counter()
    for h in hands:
        for name, ok in vars(h.validation.checks).items():
            if not ok:
                fail_checks[name] += 1
    pct = (100.0 * gradeable / n) if n else 0.0
    lines = ["", "=" * 60, "COVERAGE REPORT",
             f"  hands:      {n}  ({bombs} bomb pots)",
             f"  gradeable:  {gradeable}/{n}  ({pct:.0f}%)",
             "  failed checks (hand count):"]
    if fail_checks:
        for name, cnt in fail_checks.most_common():
            lines.append(f"    {name:28} {cnt}")
    else:
        lines.append("    (none)")
    lines.append("=" * 60)
    return "\n".join(lines)
