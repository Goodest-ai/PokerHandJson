"""Run the reader over the whole clip and cache the FrameState stream as JSONL.

This is the expensive (OCR) pass; run it once, then iterate reconstruction on
the cache via poker_extractor.states_io.load_jsonl().

Usage: python scripts/extract_states.py [video] [out.jsonl] [sample_fps] [dedup]
"""
import json
import sys
import time

sys.path.insert(0, ".")
from poker_extractor.layout import Layout  # noqa: E402
from poker_extractor.reader import read_frame  # noqa: E402
from poker_extractor.states_io import frame_to_dict  # noqa: E402
from poker_extractor.video import FrameSampler  # noqa: E402

video = sys.argv[1] if len(sys.argv) > 1 else "samples/Sample.mp4"
out = sys.argv[2] if len(sys.argv) > 2 else "samples/states.jsonl"
sample_fps = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0
dedup = int(sys.argv[4]) if len(sys.argv) > 4 else 2

lay = Layout.from_json("layouts/pppoker_7max_1180x2556.json")
sampler = FrameSampler(video, sample_fps=sample_fps)
print(f"video={video} src_fps={sampler.src_fps:.1f} total={sampler.total} "
      f"sample_fps={sample_fps} dedup={dedup}", flush=True)

t0 = time.time()
n = 0
with open(out, "w", encoding="utf-8") as f:
    for sf in sampler.frames(dedup_dist=dedup):
        fs = read_frame(sf.image, lay, idx=sf.idx, t=sf.t)
        f.write(json.dumps(frame_to_dict(fs)) + "\n")
        f.flush()
        n += 1
        if n % 10 == 0:
            el = time.time() - t0
            print(f"  {n} frames  t={sf.t:6.1f}s  ({el:.0f}s elapsed, "
                  f"{el / n:.2f}s/frame)", flush=True)
sampler.release()
print(f"DONE: {n} states -> {out}  in {time.time() - t0:.0f}s", flush=True)
