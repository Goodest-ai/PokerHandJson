# PPPoker Recording → Hand JSON — Build Plan

Goal: PPPoker mobile screen recording → structured per-hand JSON for LLM play review.
Free/local (OpenCV + EasyOCR). NLHE 7-max cash + single-board bomb pots.

## Milestones

- [x] **M0 Scaffold & decode** — Python 3.12 venv (uv), deps, HEVC decode confirmed (1180×2556).
- [x] **M1 Calibration & cards** — `layouts/pppoker_7max_1180x2556.json`; card recognition
  (4-color deck → suit by color, rank by OCR), hero 2-card split.
- [x] **M2 Per-frame reader** — `reader.py` → `FrameState` via one full-frame OCR pass +
  targeted bet OCR + cards; pot/blinds/bomb-counter/board/hero/seats validated.
- [x] **M3 Reconstruction** — segment hands via bomb counter; positions/button (disc + blinds);
  per-street action timeline; bomb-pot ante handling.
- [x] **M4 JSON + QA** — `schema.py` (pydantic), `handhistory.py` (build + chip-conservation
  checks + needs_review), `export.py`, `debug_overlay.py`.
- [x] **M5 CLI** — `cli.py` `extract` / `recon` (+ `--cache`, `--debug-dir`, `--per-hand-dir`).

## Decisions (from user)
- Villain hole cards: showdown-only (still TODO — winner derived from stack deltas for now).
- JSON detail: rich (per-street pot, positions, stacks, bet-to, video_offset, confidence).
- Low confidence: flag (`needs_review` + reasons) and keep, with debug overlay image.

## Follow-ups / refinements
- [ ] Villain showdown card regions per seat (rare; flag low-confidence).
- [ ] Performance: template-match card ranks; OCR cards only when board count changes.
- [ ] Verify side-seat (MR/LL/LR) bet ROIs when those seats are occupied.
- [ ] Strict clockwise action ordering within a street.

## Review
- Validated end-to-end on `samples/Sample.mp4`: 4 hands segmented correctly (incl. the
  bomb pot at counter 20/20 and the 20→1 wrap). Bomb pot reconstructs at confidence 1.0.
  Hero cards, board, pot, blinds, positions, and the action skeleton are correct; remaining
  flags were driven by missed small bet digits (addressed by targeted bet OCR re-extraction).
