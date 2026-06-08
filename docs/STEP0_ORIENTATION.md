# Step 0 — Pipeline Orientation (read before editing)

How a recording becomes per-hand JSON, where every derived field comes from, and the
**root cause of each defect** (confirmed against the raw per-frame stream via
`scripts/diag_stream.py`). No code changed to produce this document.

## Data flow

```
video → reader.read_frame() → FrameState per sampled frame  (cached in states.jsonl)
      → reconstruct.segment_hands()      → groups frames into hands
      → reconstruct.reconstruct_hand()   → HandRecon (players/streets/actions/showdown)
      → handhistory.build_hand()         → schema.Hand JSON + QA flags
```

A `FrameState` (reader.py) holds, per frame: `pot`, `board[]` (cards w/ conf),
`hero_cards[]`, `blinds`, `bomb=(counter,period)`, `button_seat`, and `seats{id→SeatState}`
where `SeatState = {occupied, name, stack, bet, action(verb), stack_conf}`. **`bet` is the
chips-in-front for the current street** (monotonic within a street, swept to the pot when the
street ends). This is the single most important signal for reconstruction.

## 1. Frame → hand reducer  (`segment_hands`, reconstruct.py:119)

Hands are split by the on-table **"Bomb Pot: N/20" counter**, which increments once per hand.
Per frame the counter is forward-filled and mode-smoothed (kills OCR blips); a new value starts
a new hand; sub-2-frame fragments merge into the previous hand. **This works correctly** — the
4 sample hands segment cleanly as c18, c19, c20(bomb), c1 (counter wrapped 20→1).

## 2. Per-seat actions  (`_reconstruct_actions`, reconstruct.py:236)

Current algorithm walks frames in time order; for each frame iterates seats in `DEAL_ORDER`
and, per seat: records `fold` on a fold-bubble; records a wager when `bet > contrib[seat]`
(classified call/bet/raise vs running max); records `check` on a check-bubble. Blind seats are
pre-seeded so the post isn't re-counted.

**Ordering** is by *frame appearance then DEAL_ORDER index* — NOT betting order — and an action
is only emitted if its bet-change or bubble landed in a sampled frame. Folds with no captured
bubble are silently lost. This is the core of defect 1.

## 3. Derived fields

- **board** (reconstruct.py:319): the max-length `board[]` seen across the hand's frames.
  Per-street `new_cards` = `full[prev_count:]`. **No prefix check, no length-based split** →
  a street can carry 2 new cards (defect 3) and boundary frames can leak the previous hand's
  board (defect 3, c1).
- **pot_after** (reconstruct.py:297): `max(displayed pot)` within the street's frames. Taken
  straight from OCR, **not** derived from action amounts → can be non-monotonic when a transient
  uncalled bet inflates the display (defect 4, c20: flop 120 → river 81.78).
- **hero_net** (reconstruct.py:384): `hero_end_stack − hero_start_stack`, both from this hand's
  frames. The end stack is read from the LAST in-hand frame, which is often **before the pot-award
  animation settles** → wrong magnitude/sign (defect 2, c20: reads −20.89; true settled stack
  shows at the next hand's start, ~282).
- **showdown** (reconstruct.py:395): any seat whose end−start stack rose >0.5 is a "win". Amount
  is the **net** stack delta (ambiguous), villain `cards` always `null`, no side-pot structure,
  and contested all-in showdowns can be dropped (defect 6).

## FOUNDATIONAL BUG (not in the brief) — DEAL_ORDER is reversed

`DEAL_ORDER = [hero, LR, MR, TR, TL, ML, LL]` (reconstruct.py:23) is **backwards**. Blind/button
assignment derives SB→BB→button from this order, so it is wrong on every non-bomb hand. Ground
truth from the raw stream — who posts SB(1) vs BB(2):

| hand | posts 1 (SB) | posts 2 (BB) | ⇒ button (left-of-SB⁻¹) |
|------|------|------|--------|
| c18  | hero | ML   | TR |
| c19  | ML   | TL   | hero |
| c1   | TR   | hero | TL |

BB is always the seat **immediately clockwise after SB**, which only holds for
`DEAL_ORDER = [hero, LL, ML, TL, TR, MR, LR]`. That corrected order also makes the button
**rotate by one occupied seat each hand** (c18 TR → c19 hero → c20 ML → c1 TL) and matches every
observed blind post. The previous code produced a *self-consistent but wrong* labeling (e.g. it
called hero the BB in c19 when TL actually posted the BB). **This must be fixed first** — every
position label and the action order depend on it.

## Per-hand defect map (from raw stream)

- **c18 (H1)**: hero posts SB1, ML posts BB2; TR (button) raises to 10; hero folds (bubble seen).
  TL and ML fold to the raise but their fold-bubbles were never sampled → reducer emits no action
  for them (defect 1). All recoverable: the folds are *forced* (dealt in, committed nothing more,
  pot won uncontested) and belong preflop in position order.
- **c19 (H2)**: ML SB1, TL BB2. TR limp2, hero limp2, ML raise→9, TR call9, hero fold, TL fold;
  flop TR folds, ML wins. Reducer drops responders and emits TR "call then raise" back-to-back
  with nobody between → illegal consecutive same-seat (defect 1). Fully reconstructable.
- **c20 (H3, bomb)**: antes 20×4 = pot 80. Flop: TR checks, hero bets 40, TL/ML fold, TR calls
  all-in 0.89. **Uncalled 39.11 returned** ⇒ true pot 80 + 0.89 + 0.89 = **81.78**; the 120 is the
  transient pre-return display (defect 4). Board jumps 3→5 (turn frame unsampled) so river carried
  2 cards (defect 3). hero_net read −20.89 from the unsettled end stack though hero won (defect 2).
  Contested all-in showdown must be kept (defect 6).
- **c1 (H4)**: TR SB1, hero BB2, ML limp2; TR raises→8; hero folds, ML(CO) folds (no bubble).
  Reducer omits CO/BB responses (defect 1). Its flop briefly reads c20's board `[Jh,Td,Tc]`
  (boundary bleed-over) while the true final board is `[Td,2h,7c,4h,Ad]` (defect 3).

## Implication for the fix

Most missing actions are **not unreadable** — the per-player bet trajectories are present; the
reducer loses them through frame-appearance ordering and missed fold-bubbles. The fix is a
**position-ordered betting-round reconstruction** that consumes each player's observed bet
trajectory + bubbles, fills *forced* folds to keep the sequence complete, rejects illegal
sequences, derives pot/board strictly, cross-checks hero_net against the next hand's start stack,
and **flags (never fabricates)** whenever the observations are insufficient or contradictory.
