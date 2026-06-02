"""Build the PPPoker 7-max portrait layout JSON.

Coordinates are normalized (0..1) for a 1180x2556 portrait recording, calibrated
from EasyOCR detections on real sample frames (see scripts/ocr_dump.py). Run
scripts/annotate_layout.py afterward to verify visually.
"""
import json
import os

OUT = os.path.join("layouts", "pppoker_7max_1180x2556.json")
os.makedirs("layouts", exist_ok=True)


def box_c(cx, cy, w, h):
    return [round(cx - w / 2, 4), round(cy - h / 2, 4),
            round(cx + w / 2, 4), round(cy + h / 2, 4)]


# Per-seat calibrated centers, clockwise from hero.
#   name (cx,cy), stack (cx,cy), bet (cx,cy)
# Occupied seats (hero, TL, TR, ML) are measured; empty-only seats (MR, LL, LR)
# are mirrored/offset by symmetry and flagged for refinement when occupied.
SEATS = [
    # id     name_c          stack_c         bet_c
    # bets sit on an inner ring toward the pot (not next to the avatar)
    ("hero", (0.502, 0.827), (0.501, 0.847), (0.520, 0.724)),
    ("LL",   (0.106, 0.630), (0.106, 0.649), (0.340, 0.550)),
    ("ML",   (0.108, 0.387), (0.108, 0.406), (0.318, 0.400)),
    ("TL",   (0.308, 0.252), (0.307, 0.270), (0.335, 0.300)),
    ("TR",   (0.694, 0.252), (0.693, 0.271), (0.705, 0.300)),
    ("MR",   (0.893, 0.387), (0.893, 0.406), (0.682, 0.400)),
    ("LR",   (0.893, 0.630), (0.893, 0.649), (0.660, 0.550)),
]

NAME_W, NAME_H = 0.132, 0.018
STACK_W, STACK_H = 0.118, 0.020
BET_W, BET_H = 0.095, 0.030
BUBBLE_W, BUBBLE_H = 0.105, 0.022
BUBBLE_DX, BUBBLE_DY = -0.054, -0.062   # action-verb bubble offset from name center

seats = []
for sid, (ncx, ncy), (scx, scy), (bcx, bcy) in SEATS:
    seats.append({
        "id": sid,
        "name":   box_c(ncx, ncy, NAME_W, NAME_H),
        "stack":  box_c(scx, scy, STACK_W, STACK_H),
        "bet":    box_c(bcx, bcy, BET_W, BET_H),
        "bubble": box_c(ncx + BUBBLE_DX, ncy + BUBBLE_DY, BUBBLE_W, BUBBLE_H),
    })

layout = {
    "name": "pppoker_7max_portrait",
    "resolution": [1180, 2556],
    "board_slots": 5,
    "regions": {
        "pot_text":     box_c(0.500, 0.400, 0.16, 0.020),
        "center_info":  [0.330, 0.510, 0.670, 0.548],
        "board":        [0.195, 0.402, 0.805, 0.480],
        "hero_cards":   [0.490, 0.705, 0.690, 0.820],
        "action_strip": [0.100, 0.905, 0.950, 0.945],
    },
    "seats": seats,
}

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(layout, f, indent=2)
print("wrote", OUT)
