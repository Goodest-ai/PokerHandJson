"""Experiment: detect card rectangles in a region and classify rank+suit.

Approach under test:
  - threshold for the bright white card bodies, contour -> card bboxes (L->R)
  - suit by dominant saturated color (4-color deck: spade=black, heart=red,
    diamond=blue, club=green)
  - rank by OCR of the upscaled top-left corner glyph

Usage: python scripts/card_probe.py <frame.png>
"""
import sys

import cv2
import numpy as np
import easyocr

sys.path.insert(0, ".")
from poker_extractor.layout import Layout, abs_box  # noqa: E402

frame_path = sys.argv[1] if len(sys.argv) > 1 else "samples/frames/frame_08_idx7089_t118.4s.png"
img = cv2.imread(frame_path)
H, W = img.shape[:2]
lay = Layout.from_json("layouts/pppoker_7max_1180x2556.json")
reader = easyocr.Reader(["en"], gpu=False, verbose=False)
os_dir = "samples/cards"
import os
os.makedirs(os_dir, exist_ok=True)


def find_cards(region):
    """Return list of (x,y,w,h) card boxes within region, left-to-right."""
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 170, 255, cv2.THRESH_BINARY)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    rh, rw = region.shape[:2]
    boxes = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        area = w * h
        if area < 0.05 * rw * rh:      # ignore tiny specks
            continue
        ar = w / h
        if not (0.45 < ar < 0.95):     # cards are taller than wide
            continue
        # a real card body is mostly white; reject colorful blobs (avatars, chips)
        white = (th[y:y + h, x:x + w] > 0).mean()
        if white < 0.55:
            continue
        boxes.append((x, y, w, h))
    boxes.sort(key=lambda b: b[0])
    return boxes


def classify_suit(card):
    """Dominant saturated color of the card -> suit letter."""
    hsv = cv2.cvtColor(card, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    mask = s > 80
    # black (spade/club in 2-color, but here black=spade): low value & low sat
    dark = (v < 90)
    n_dark = int(dark.sum())
    if mask.sum() < 30 and n_dark > 50:
        return "s"  # mostly black glyph
    hues = h[mask]
    if len(hues) == 0:
        return "?"
    # majority hue bucket
    med = np.median(hues)
    # OpenCV hue 0..179
    if med < 15 or med > 160:
        return "h"   # red
    if 35 < med < 85:
        return "c"   # green
    if 90 < med < 135:
        return "d"   # blue
    return "?"


def classify_rank(card):
    h, w = card.shape[:2]
    corner = card[0:int(h * 0.45), 0:int(w * 0.6)]
    corner = cv2.resize(corner, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    res = reader.readtext(corner, allowlist="0123456789TJQKA", detail=1)
    if not res:
        return "?", 0.0
    res.sort(key=lambda r: -r[2])
    txt = res[0][1].upper().replace("10", "T").strip()
    return txt, res[0][2]


for region_name in ("board", "hero_cards"):
    box = lay.regions[region_name]
    x0, y0, x1, y1 = abs_box(box, W, H)
    region = img[y0:y1, x0:x1]
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 170, 255, cv2.THRESH_BINARY)
    cv2.imwrite(f"{os_dir}/_region_{region_name}.png", region)
    cv2.imwrite(f"{os_dir}/_mask_{region_name}.png", th)
    boxes = find_cards(region)
    print(f"\n[{region_name}] found {len(boxes)} card(s)")
    for i, (x, y, w, h) in enumerate(boxes):
        card = region[y:y + h, x:x + w]
        suit = classify_suit(card)
        rank, rconf = classify_rank(card)
        cv2.imwrite(f"{os_dir}/{region_name}_{i}.png", card)
        print(f"  card{i}: box=({x},{y},{w},{h}) ar={w/h:.2f} -> rank={rank!r}({rconf:.2f}) suit={suit}")
