"""Run EasyOCR on a full frame and print every detected string with its
normalized center + box. Used to ground-truth the layout ROIs.

Usage: python scripts/ocr_dump.py <frame.png>
"""
import sys

import cv2
import easyocr

frame_path = sys.argv[1] if len(sys.argv) > 1 else "samples/frames/frame_02_idx2085_t34.8s.png"

img = cv2.imread(frame_path)
h, w = img.shape[:2]

reader = easyocr.Reader(["en"], gpu=False, verbose=False)
results = reader.readtext(img)

print(f"frame={frame_path} ({w}x{h})  detections={len(results)}")
print(f"{'text':<22} {'conf':>5}  {'cx':>5} {'cy':>5}   box(nx0,ny0,nx1,ny1)")
print("-" * 78)
# sort top-to-bottom for readability
def cy_of(b):
    ys = [p[1] for p in b[0]]
    return sum(ys) / len(ys)

for box, text, conf in sorted(results, key=lambda r: cy_of(r)):
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    x0, x1 = min(xs) / w, max(xs) / w
    y0, y1 = min(ys) / h, max(ys) / h
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    print(f"{text[:22]:<22} {conf:5.2f}  {cx:5.3f} {cy:5.3f}   "
          f"[{x0:.3f},{y0:.3f},{x1:.3f},{y1:.3f}]")
