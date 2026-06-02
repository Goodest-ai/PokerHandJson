"""Print full FrameState for sample frames to validate the reader."""
import sys

import cv2

sys.path.insert(0, ".")
from poker_extractor.layout import Layout  # noqa: E402
from poker_extractor.reader import read_frame  # noqa: E402

lay = Layout.from_json("layouts/pppoker_7max_1180x2556.json")
FRAMES = sys.argv[1:] or [
    "samples/frames/frame_00_idx417_t7.0s.png",
    "samples/frames/frame_02_idx2085_t34.8s.png",
    "samples/frames/frame_04_idx3753_t62.7s.png",
    "samples/frames/frame_08_idx7089_t118.4s.png",
]

for fp in FRAMES:
    img = cv2.imread(fp)
    fs = read_frame(img, lay, t=0)
    print(f"\n=== {fp.split('/')[-1]} ===")
    print(f" pot={fs.pot} blinds={fs.blinds} bomb={fs.bomb} bomb_now={fs.is_bomb_now} table={fs.table_id}")
    print(f" hero={[str(c) for c in fs.hero_cards]}  board={[str(c) for c in fs.board]}")
    for sid in ["hero", "TL", "TR", "ML", "MR", "LL", "LR"]:
        s = fs.seats[sid]
        if s.occupied:
            print(f"  {sid:4} name={s.name!r:14} stack={s.stack} bet={s.bet} action={s.action}")
        else:
            print(f"  {sid:4} (empty)")
