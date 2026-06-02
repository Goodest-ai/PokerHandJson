"""Run reconstruction on the cached states and print a per-hand summary."""
import sys

sys.path.insert(0, ".")
from poker_extractor.states_io import load_jsonl  # noqa: E402
from poker_extractor.reconstruct import reconstruct_session, segment_hands  # noqa: E402

path = sys.argv[1] if len(sys.argv) > 1 else "samples/states.jsonl"
states = load_jsonl(path)
print(f"loaded {len(states)} states; t={states[0].t:.1f}..{states[-1].t:.1f}s")

segs = segment_hands(states)
print(f"segments: {[(idx, len(fr)) for idx, fr in segs]}")

hands = reconstruct_session(states)
print(f"\n{len(hands)} hands\n" + "=" * 60)
for h in hands:
    occ = list(h.players.keys())
    print(f"\nhand idx={h.index} bomb={h.is_bomb} t={h.t_start:.1f}-{h.t_end:.1f}s "
          f"blinds={h.blinds} button={h.button_seat} pot={h.pot_total} hero_net={h.hero_net}")
    print(f"  board={h.board}")
    for sid in occ:
        p = h.players[sid]
        print(f"   {sid:4} {p.position or '?':4} stack={p.starting_stack} "
              f"hole={p.hole_cards} name={p.name!r}")
    for st in h.streets:
        if st.actions:
            acts = [f"{a.seat}:{a.action}" + (f"({a.amount:g}->{a.to:g})" if a.to else "")
                    for a in st.actions]
            print(f"   {st.name:8} pot={st.pot_after} {acts}")
    if h.showdown:
        print(f"   showdown={h.showdown}")
