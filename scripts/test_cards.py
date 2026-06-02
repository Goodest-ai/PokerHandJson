"""Validate cards.py + ocr.py parsers against sample frames."""
import sys

import cv2

sys.path.insert(0, ".")
from poker_extractor import cards, ocr  # noqa: E402
from poker_extractor.layout import Layout, crop  # noqa: E402

lay = Layout.from_json("layouts/pppoker_7max_1180x2556.json")

FRAMES = sys.argv[1:] or [
    "samples/frames/frame_00_idx417_t7.0s.png",
    "samples/frames/frame_02_idx2085_t34.8s.png",
    "samples/frames/frame_04_idx3753_t62.7s.png",
    "samples/frames/frame_08_idx7089_t118.4s.png",
]

for fp in FRAMES:
    img = cv2.imread(fp)
    board = cards.read_board(crop(img, lay.regions["board"]))
    hero = cards.read_fixed_n(crop(img, lay.regions["hero_cards"]), 2)
    pot_txt, _ = ocr.read_text(crop(img, lay.regions["pot_text"]))
    info_txt, _ = ocr.read_text(crop(img, lay.regions["center_info"]))
    print(f"\n{fp.split('/')[-1]}")
    print(f"  hero : {[str(c) for c in hero]}")
    print(f"  board: {[str(c) for c in board]}")
    print(f"  pot  : {ocr.parse_pot(pot_txt)}   (raw {pot_txt!r})")
    print(f"  blinds={ocr.parse_blinds(info_txt)}  bomb={ocr.parse_bomb_counter(info_txt)}"
          f"  table={ocr.parse_table_id(info_txt)}")
