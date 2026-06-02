"""OCR engine wrapper (EasyOCR) + PPPoker text parsers.

EasyOCR is loaded once and reused. All readers run on CPU by default.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import cv2
import numpy as np

_DIGITS = "0123456789.,KMkm/"


@dataclass
class Detection:
    text: str
    conf: float
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


def read_all(frame: np.ndarray) -> list[Detection]:
    """Single full-frame OCR pass; returns detections in normalized coords."""
    h, w = frame.shape[:2]
    out = []
    for box, text, conf in get_reader().readtext(frame, detail=1):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        out.append(Detection(text, float(conf),
                             min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h))
    return out


def _center_in(det: Detection, box, pad: float = 0.0) -> bool:
    x0, y0, x1, y1 = box
    return (x0 - pad) <= det.cx <= (x1 + pad) and (y0 - pad) <= det.cy <= (y1 + pad)


def collect(dets: list[Detection], box, pad: float = 0.0) -> tuple[str, float]:
    """Join texts of detections whose center falls in `box`, left-to-right."""
    hits = [d for d in dets if _center_in(d, box, pad)]
    if not hits:
        return "", 0.0
    hits.sort(key=lambda d: d.cx)
    return " ".join(d.text for d in hits).strip(), min(d.conf for d in hits)


@lru_cache(maxsize=1)
def get_reader():
    import easyocr
    return easyocr.Reader(["en"], gpu=False, verbose=False)


def read_text(img: np.ndarray, allowlist: Optional[str] = None,
              upscale: float = 2.0) -> tuple[str, float]:
    """Return (best_text, confidence) for a small ROI. Empty -> ("", 0.0)."""
    if img.size == 0:
        return "", 0.0
    if upscale and upscale != 1.0:
        img = cv2.resize(img, None, fx=upscale, fy=upscale,
                         interpolation=cv2.INTER_CUBIC)
    kwargs = {"detail": 1}
    if allowlist:
        kwargs["allowlist"] = allowlist
    res = get_reader().readtext(img, **kwargs)
    if not res:
        return "", 0.0
    # join detections left-to-right; keep min confidence
    res.sort(key=lambda r: min(p[0] for p in r[0]))
    text = " ".join(r[1] for r in res).strip()
    conf = min(r[2] for r in res)
    return text, float(conf)


def read_number(img: np.ndarray) -> tuple[Optional[float], float]:
    """OCR a numeric ROI (stack/bet/pot) and parse it to a float."""
    text, conf = read_text(img, allowlist=_DIGITS, upscale=3.0)
    return parse_amount(text), conf


# ---- parsers ---------------------------------------------------------------

def parse_amount(s: str) -> Optional[float]:
    """'199.94' -> 199.94, '1.2K' -> 1200, '1,234' -> 1234, 'Pot: 80' -> 80."""
    if not s:
        return None
    s = s.strip().replace(" ", "")
    m = re.search(r"(\d[\d.,]*)\s*([KkMm]?)", s)
    if not m:
        return None
    num = m.group(1).replace(",", "")
    # a trailing dot or doubled dot is OCR noise
    num = num.rstrip(".")
    if num.count(".") > 1:                 # e.g. "1.234.5" -> drop thousands dots
        parts = num.split(".")
        num = "".join(parts[:-1]) + "." + parts[-1]
    try:
        val = float(num)
    except ValueError:
        return None
    mult = {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1)
    return val * mult


def parse_pot(s: str) -> Optional[float]:
    m = re.search(r"[Pp]ot[:\s]*([\d.,KkMm]+)", s)
    return parse_amount(m.group(1)) if m else parse_amount(s)


def parse_blinds(s: str) -> Optional[tuple[float, float]]:
    # anchor on the "Blinds" keyword; the bomb-pot counter is also an a/b fraction
    m = re.search(r"[Bb]linds?[:\s]*([\d.,]+)\s*/\s*([\d.,]+)", s)
    if not m:
        # fall back to a fraction that is NOT part of "Bomb Pot: a/b hands"
        cleaned = re.sub(r"[Bb]omb\s*[Pp]ot[:\s]*[0-9]+\s*/\s*[0-9]+\s*hands?", "", s)
        m = re.search(r"([\d.,]+)\s*/\s*([\d.,]+)", cleaned)
    if not m:
        return None
    sb, bb = parse_amount(m.group(1)), parse_amount(m.group(2))
    if sb is None or bb is None:
        return None
    return (sb, bb)


def parse_bomb_counter(s: str) -> Optional[tuple[int, int]]:
    """'Bomb Pot: 18/20 hands' -> (18, 20)."""
    m = re.search(r"[Bb]omb\s*[Pp]ot[:\s]*([0-9]+)\s*/\s*([0-9]+)", s)
    if not m:
        m = re.search(r"\b([0-9]{1,2})\s*/\s*([0-9]{1,2})\b", s)
        if not m:
            return None
    return (int(m.group(1)), int(m.group(2)))


def parse_table_id(s: str) -> Optional[str]:
    m = re.search(r"\(?\s*(CT\s*\d+)\s*\)?", s)
    return m.group(1).replace(" ", " ").strip() if m else None
