"""Probe the sample video and dump evenly-spaced frames for layout inspection.

Tries OpenCV first; falls back to imageio-ffmpeg if OpenCV can't decode
(common with HEVC/H.265 phone recordings).
"""
import os
import sys

import cv2

VIDEO = sys.argv[1] if len(sys.argv) > 1 else r"samples/Sample.mp4"
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else r"samples/frames"
N = int(sys.argv[3]) if len(sys.argv) > 3 else 12

os.makedirs(OUTDIR, exist_ok=True)


def fourcc_str(cap):
    v = int(cap.get(cv2.CAP_PROP_FOURCC))
    return "".join([chr((v >> (8 * i)) & 0xFF) for i in range(4)])


cap = cv2.VideoCapture(VIDEO)
opened = cap.isOpened()
w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
fps = cap.get(cv2.CAP_PROP_FPS)
n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
codec = fourcc_str(cap)
dur = n_frames / fps if fps else 0

print(f"opened={opened} backend=OpenCV")
print(f"resolution={w}x{h}  fps={fps:.3f}  frames={n_frames}  codec={codec!r}  duration={dur:.1f}s")

# Try reading one frame to confirm decoding actually works.
ok, frame = cap.read()
print(f"first_read_ok={ok}")

if ok and n_frames > 0:
    for i in range(N):
        idx = int(n_frames * (i + 0.5) / N)
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ok, frame = cap.read()
        if not ok:
            print(f"  frame {idx}: READ FAILED")
            continue
        t = idx / fps if fps else 0
        path = os.path.join(OUTDIR, f"frame_{i:02d}_idx{idx}_t{t:.1f}s.png")
        cv2.imwrite(path, frame)
        print(f"  saved {path}  ({frame.shape[1]}x{frame.shape[0]})")
else:
    print("OpenCV could not decode frames; will need imageio-ffmpeg fallback.")

cap.release()
