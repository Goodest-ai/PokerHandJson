"""Render annotated frames for hands flagged needs_review, so the few uncertain
hands can be eyeballed and fixed quickly."""
from __future__ import annotations

import os

import cv2

from . import schema
from .layout import Layout, abs_box, board_slot_boxes


def _put(img, text, x, y, color=(255, 255, 255), scale=0.5):
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)


def _draw_layout(img, lay: Layout):
    h, w = img.shape[:2]
    for key, color in (("pot_text", (0, 255, 255)), ("center_info", (255, 255, 0)),
                       ("hero_cards", (255, 0, 255)), ("board", (0, 0, 255))):
        x0, y0, x1, y1 = abs_box(lay.regions[key], w, h)
        cv2.rectangle(img, (x0, y0), (x1, y1), color, 1)
    for b in board_slot_boxes(lay.regions["board"], lay.board_slots):
        x0, y0, x1, y1 = abs_box(b, w, h)
        cv2.rectangle(img, (x0, y0), (x1, y1), (0, 0, 255), 1)
    for s in lay.seats:
        for box, c in ((s.name, (0, 255, 0)), (s.stack, (180, 180, 180)),
                       (s.bet, (0, 0, 255)), (s.bubble, (0, 165, 255))):
            if box:
                x0, y0, x1, y1 = abs_box(box, w, h)
                cv2.rectangle(img, (x0, y0), (x1, y1), c, 1)


def render_overlays(video: str, layout_path: str, hands: list[schema.Hand],
                    out_dir: str, only_flagged: bool = True) -> int:
    lay = Layout.from_json(layout_path)
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    os.makedirs(out_dir, exist_ok=True)
    n = 0
    for hd in hands:
        if only_flagged and not hd.needs_review:
            continue
        t = hd.source.video_offset_sec + 2.0
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, frame = cap.read()
        if not ok:
            continue
        _draw_layout(frame, lay)
        y = 30
        _put(frame, f"{hd.hand_id}  bomb={hd.is_bomb_pot}  conf={hd.confidence}", 20, y, (0, 255, 0))
        y += 24
        _put(frame, f"board={hd.board} pot={hd.result.pot} hero_net={hd.result.hero_net}", 20, y)
        y += 22
        for st in hd.streets:
            acts = " ".join(f"{a.seat}:{a.action}{('@'+str(a.to)) if a.to else ''}"
                            for a in st.actions)
            if acts:
                _put(frame, f"{st.name}: {acts}"[:90], 20, y, (255, 255, 0))
                y += 20
        for r in hd.review_reasons:
            _put(frame, f"! {r}"[:90], 20, y, (0, 0, 255))
            y += 20
        cv2.imwrite(os.path.join(out_dir, f"{hd.hand_id}.png"), frame)
        n += 1
    cap.release()
    return n
