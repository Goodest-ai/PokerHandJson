"""Draw all layout ROIs on a frame so they can be visually verified/refined.

Usage: python scripts/annotate_layout.py <frame.png> [layout.json] [out.png]
"""
import sys

import cv2

sys.path.insert(0, ".")
from poker_extractor.layout import Layout, abs_box, board_slot_boxes  # noqa: E402

frame_path = sys.argv[1] if len(sys.argv) > 1 else "samples/frames/frame_02_idx2085_t34.8s.png"
layout_path = sys.argv[2] if len(sys.argv) > 2 else "layouts/pppoker_7max_1180x2556.json"
out_path = sys.argv[3] if len(sys.argv) > 3 else "samples/annotated.png"

img = cv2.imread(frame_path)
h, w = img.shape[:2]
lay = Layout.from_json(layout_path)

GREEN = (0, 255, 0)
YELLOW = (0, 255, 255)
CYAN = (255, 255, 0)
MAGENTA = (255, 0, 255)
RED = (0, 0, 255)
ORANGE = (0, 165, 255)


def draw(box, color, label):
    x0, y0, x1, y1 = abs_box(box, w, h)
    cv2.rectangle(img, (x0, y0), (x1, y1), color, 2)
    cv2.putText(img, label, (x0, max(12, y0 - 3)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1, cv2.LINE_AA)


# Global regions
draw(lay.regions["pot_text"], YELLOW, "pot")
draw(lay.regions["center_info"], CYAN, "info")
draw(lay.regions["hero_cards"], MAGENTA, "hero_cards")
draw(lay.regions["action_strip"], ORANGE, "actions")
for i, b in enumerate(board_slot_boxes(lay.regions["board"], lay.board_slots)):
    draw(b, RED, f"b{i}")

# Seats
for s in lay.seats:
    if s.name:
        draw(s.name, GREEN, s.id)
    if s.stack:
        draw(s.stack, (200, 200, 200), "$")
    if s.bet:
        draw(s.bet, RED, "bet")
    if s.bubble:
        draw(s.bubble, ORANGE, "act")

cv2.imwrite(out_path, img)
print("wrote", out_path)
