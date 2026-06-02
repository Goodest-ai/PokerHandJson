"""Layout model: named regions-of-interest stored as normalized [x0,y0,x1,y1] boxes.

Boxes are fractions of frame width/height (0..1), so a layout calibrated at one
resolution still crops correctly if the recording resolution changes.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

Box = list[float]  # [x0, y0, x1, y1] normalized to 0..1


@dataclass
class Seat:
    id: str
    name: Optional[Box] = None
    stack: Optional[Box] = None
    bet: Optional[Box] = None
    bubble: Optional[Box] = None
    cards: Optional[Box] = None


@dataclass
class Layout:
    name: str
    resolution: tuple[int, int]  # (width, height) the layout was authored at
    regions: dict[str, Box] = field(default_factory=dict)
    seats: list[Seat] = field(default_factory=list)
    board_slots: int = 5

    @classmethod
    def from_json(cls, path: str) -> "Layout":
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        seats = [Seat(**s) for s in d.get("seats", [])]
        return cls(
            name=d["name"],
            resolution=tuple(d["resolution"]),
            regions=d.get("regions", {}),
            seats=seats,
            board_slots=d.get("board_slots", 5),
        )

    def to_json(self, path: str) -> None:
        d = {
            "name": self.name,
            "resolution": list(self.resolution),
            "board_slots": self.board_slots,
            "regions": self.regions,
            "seats": [
                {k: v for k, v in vars(s).items() if v is not None} for s in self.seats
            ],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)


def abs_box(box: Box, w: int, h: int) -> tuple[int, int, int, int]:
    """Convert a normalized box to absolute pixel corners (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    return (
        max(0, int(round(x0 * w))),
        max(0, int(round(y0 * h))),
        min(w, int(round(x1 * w))),
        min(h, int(round(y1 * h))),
    )


def crop(frame: np.ndarray, box: Box) -> np.ndarray:
    """Crop a normalized box out of a BGR frame."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = abs_box(box, w, h)
    return frame[y0:y1, x0:x1]


def board_slot_boxes(board_box: Box, slots: int) -> list[Box]:
    """Split the full board strip horizontally into `slots` equal card boxes."""
    x0, y0, x1, y1 = board_box
    out = []
    step = (x1 - x0) / slots
    for i in range(slots):
        out.append([x0 + i * step, y0, x0 + (i + 1) * step, y1])
    return out
