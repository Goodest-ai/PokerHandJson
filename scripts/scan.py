"""Integration smoke test: sample the clip and print compact per-frame state."""
import sys

sys.path.insert(0, ".")
from poker_extractor.layout import Layout  # noqa: E402
from poker_extractor.reader import read_frame  # noqa: E402
from poker_extractor.video import FrameSampler  # noqa: E402

video = sys.argv[1] if len(sys.argv) > 1 else "samples/Sample.mp4"
end_t = float(sys.argv[2]) if len(sys.argv) > 2 else 40.0
fps = float(sys.argv[3]) if len(sys.argv) > 3 else 0.4

lay = Layout.from_json("layouts/pppoker_7max_1180x2556.json")
sampler = FrameSampler(video, sample_fps=fps)
print(f"src_fps={sampler.src_fps:.1f} total={sampler.total} step={sampler.step}")
print(f"{'t':>6} {'pot':>7} {'bmb':>5} {'brd':>3}  hero        seats(bet/act)")
for sf in sampler.frames(end_t=end_t):
    fs = read_frame(sf.image, lay, idx=sf.idx, t=sf.t)
    occ = []
    for sid, s in fs.seats.items():
        if s.occupied:
            tag = sid
            if s.bet is not None:
                tag += f":{s.bet:g}"
            if s.action:
                tag += f"/{s.action}"
            occ.append(tag)
    hero = "".join(str(c) for c in fs.hero_cards)
    bmb = "BOMB" if fs.is_bomb_now else (f"{fs.bomb[0]}/{fs.bomb[1]}" if fs.bomb else "-")
    print(f"{sf.t:6.1f} {str(fs.pot):>7} {bmb:>5} {fs.n_board:>3}  {hero:10}  {' '.join(occ)}")
sampler.release()
