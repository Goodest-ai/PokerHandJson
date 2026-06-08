# CLAUDE.md — project context for AI assistants

Read this first, then `tasks/todo.md` (plan + decisions + follow-ups) and
`tasks/lessons.md` (gotchas). This file lets a fresh session continue without
the project being re-explained.

## What this is
Converts **PPPoker mobile screen recordings** into structured **per-hand JSON**
for LLM play review. Free/local only — OpenCV + EasyOCR, **no paid API**.
Game: NLHE **7-max cash**, blinds 1/2, single-board **bomb pot every 20 hands**.

## Run it
```bash
# Python 3.14 is too new for OpenCV/torch wheels -> use 3.12 via uv
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt

# video -> hands.json (slow: OCR). --cache stores the FrameState stream.
.venv/Scripts/python.exe -m poker_extractor.cli extract --video samples/Sample.mp4 \
    --out hands.json --cache samples/states.jsonl --debug-dir debug

# fast: re-reconstruct from the cache without re-running OCR
.venv/Scripts/python.exe -m poker_extractor.cli recon --states samples/states.jsonl \
    --out hands.json --video samples/Sample.mp4 --debug-dir debug
```
The sample video and all caches/outputs are **gitignored** — bring your own clip.

## Architecture (pipeline order)
`video.py` (sample+dedup) -> `reader.py` (frame -> FrameState; one full-frame OCR
pass + targeted bet OCR + `cards.py`) -> `reconstruct.py` (segment hands by the
bomb counter, positions/button, per-street actions) -> `handhistory.py` + `schema.py`
(JSON + chip-conservation QA / needs_review) -> `export.py` / `debug_overlay.py`.
`states_io.py` caches FrameStates to JSONL; `cli.py` ties it together.

## Key facts (don't re-derive)
- PPPoker **4-color deck**: ♠ black, ♣ green, ♥ red, ♦ blue -> suit by color, rank by OCR.
- The on-table **"Bomb Pot: N/20" counter increments every hand** -> used as the hand
  index for segmentation; bomb pot fires at 20/20, then wraps to 1.
- Layout is calibrated for **1180×2556 portrait** (`layouts/pppoker_7max_1180x2556.json`).
  Different resolution -> recalibrate (see README + `scripts/`).
- Side-seat **bets sit on an inner ring toward the pot**, not beside the avatar.
- Hero hole cards overlap (fanned) -> split into 2 columns.
- Sample clip: hero = "Goodest", 4 seats occupied (Goodest, karanrai, Proj. Rolle, nsmm).

## Status / next steps
M0–M5 done, plus two data-integrity hardening passes: a position-ordered betting-round
reducer (`betting.py`) and a strict **validation gate** (`validation.py`, 10 checks ->
`gradeable`). Pot accounting is **live-aware** (all-fold-to-a-raise collects only the dead
blinds). On `Sample.mp4`: 3/4 hands gradeable & correct. **Feed only `validation.gradeable`
hands downstream.** See `HANDOFF.md` (pickup doc) and `SCHEMA.md` (output contract).

Open: **villain showdown hole cards are not read** by the CV layer (the one real gap;
`showdown.cards` for villains = null); performance (~6 s/frame — template-match ranks, OCR
cards only when board count changes); verify side-seat bet ROIs (MR/LL/LR) when occupied.

## Conventions
- Validate OCR ROIs from real detections (`scripts/ocr_dump.py`), not by eye.
- Cache the FrameState stream and iterate reconstruction via `recon` (OCR is ~6 s/frame).
