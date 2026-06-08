"""Dump the raw per-frame stream per hand, to see what the reducer has to work
with (bets/actions/stacks/board/pot for every sampled frame)."""
import sys

sys.path.insert(0, ".")
from poker_extractor.states_io import load_jsonl  # noqa: E402
from poker_extractor.reconstruct import segment_hands, _occupied_seats  # noqa: E402

states = load_jsonl(sys.argv[1] if len(sys.argv) > 1 else "samples/states.jsonl")
SEATS = ["hero", "TR", "TL", "ML", "MR", "LL", "LR"]

for idx, frames in segment_hands(states):
    occ = _occupied_seats(frames)
    print(f"\n===== hand c{idx}  ({len(frames)} frames, t={frames[0].t:.1f}-{frames[-1].t:.1f}s)"
          f"  occ={occ} =====")
    hdr = "  t     nb pot   " + " ".join(f"{s:>14}" for s in occ)
    print(hdr)
    for f in frames:
        cells = []
        for s in occ:
            ss = f.seats.get(s)
            if not ss:
                cells.append(f"{'-':>14}")
                continue
            bet = f"{ss.bet:g}" if ss.bet is not None else "."
            act = ss.action or ""
            stk = f"{ss.stack:g}" if ss.stack is not None else "?"
            cells.append(f"{stk}/{bet}/{act:>5}"[:14].rjust(14))
        pot = f"{f.pot:g}" if f.pot is not None else "?"
        print(f"  {f.t:5.1f} {f.n_board:>2} {pot:>5} " + " ".join(cells))
