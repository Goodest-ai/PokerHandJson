"""Video ingest: sample frames at a fixed rate and skip near-duplicate frames.

OpenCV decodes the HEVC sample fine; imageio-ffmpeg is available as a fallback
decoder if a recording uses a codec OpenCV can't open.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator, Optional

import cv2
import numpy as np


@dataclass
class SampledFrame:
    idx: int
    t: float
    image: np.ndarray


def dhash(image: np.ndarray, hash_size: int = 8) -> int:
    """64-bit difference hash for cheap near-duplicate detection."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (hash_size + 1, hash_size))
    diff = small[:, 1:] > small[:, :-1]
    out = 0
    for bit in diff.flatten():
        out = (out << 1) | int(bit)
    return out


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


class FrameSampler:
    def __init__(self, path: str, sample_fps: float = 4.0):
        self.path = path
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError(f"Could not open video: {path}")
        self.src_fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.total = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.sample_fps = sample_fps
        self.step = max(1, int(round(self.src_fps / sample_fps)))

    def frames(self, dedup_dist: int = 4,
               start_t: float = 0.0, end_t: Optional[float] = None
               ) -> Iterator[SampledFrame]:
        """Yield sampled frames, skipping ones within `dedup_dist` of the last."""
        last_hash: Optional[int] = None
        start = int(start_t * self.src_fps)
        end = int(end_t * self.src_fps) if end_t else self.total
        idx = start
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        while idx < end:
            ok, frame = self.cap.read()
            if not ok:
                break
            if (idx - start) % self.step == 0:
                h = dhash(frame)
                if last_hash is None or hamming(h, last_hash) > dedup_dist:
                    last_hash = h
                    yield SampledFrame(idx=idx, t=idx / self.src_fps, image=frame)
            idx += 1

    def release(self):
        self.cap.release()
