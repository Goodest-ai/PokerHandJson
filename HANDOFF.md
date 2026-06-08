# Project Handoff — PPPoker Recording → Hand-History JSON

Pick-up doc for a new engineer or AI session. Read `CLAUDE.md` (auto-loaded context),
then this, then `SCHEMA.md` (the output contract) and `docs/STEP0_ORIENTATION.md` (pipeline tour).

## What this is
Converts a **PPPoker mobile screen recording** (NLHE 7-max cash, single-board bomb pots) into
**structured per-hand JSON** for an exploitative-play backtester / LLM review. Fully local &
free: OpenCV + EasyOCR, no paid API. **Data integrity is the product** — a wrong value is worse
than a missing one, so uncertain hands are flagged, never guessed.

## Status (current)
- Pipeline complete end to end: `video → frames → FrameState → hands → validated JSON`.
- Two hardening passes done on top of the working pipeline:
  1. Position-ordered **betting-round reducer** (recovers dropped/mis-ordered actions) +
     a **validation gate**.
  2. **Live-aware pot accounting** (all-fold-to-a-raise collects only the dead blinds) and a
     **tightened gate** (10 checks, external pot reconciliation, position & board consistency).
- On the bundled `Sample.mp4`: **3/4 hands gradeable & correct**, 1 (the partial last hand)
  cleanly flagged. Run `recon`/`extract` to reproduce the coverage report.

## Run it
```powershell
# one-time setup (Python 3.14 is too new for the CV wheels -> use 3.12 via uv)
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt

# new video -> JSON (slow: OCR). --cache stores the per-frame reads.
.venv\Scripts\python.exe -m poker_extractor.cli extract --video samples\YourClip.mp4 `
    --out hands.json --cache samples\states.jsonl --debug-dir debug

# fast: re-run reconstruction logic on the cache without re-OCRing
.venv\Scripts\python.exe -m poker_extractor.cli recon --states samples\states.jsonl `
    --out hands.json --video samples\Sample.mp4 --debug-dir debug
```
Feed only hands with `validation.gradeable == true` to the backtester. The video, caches
(`*.jsonl`), and output JSON are gitignored — regenerate them locally.

## File map
| File | Role |
|---|---|
| `poker_extractor/video.py` | sample + dedup frames |
| `poker_extractor/layout.py` + `layouts/*.json` | normalized ROIs (1180×2556 portrait) |
| `poker_extractor/cards.py` | 4-color-deck card recognition (suit=color, rank=OCR) |
| `poker_extractor/ocr.py` | EasyOCR wrapper + parsers |
| `poker_extractor/reader.py` | frame → `FrameState` (one full-frame OCR + targeted bet OCR + cards) |
| `poker_extractor/states_io.py` | cache FrameStates to JSONL |
| `poker_extractor/betting.py` | **betting-round simulator + live-aware chip accounting** |
| `poker_extractor/reconstruct.py` | segment hands, positions/button, drive the simulator |
| `poker_extractor/validation.py` | **the gradeable gate (10 checks)** |
| `poker_extractor/schema.py` + `handhistory.py` | pydantic models + JSON build |
| `poker_extractor/export.py` / `debug_overlay.py` | write JSON + coverage report; annotate flagged hands |
| `poker_extractor/cli.py` | `extract` / `recon` |
| `scripts/diag_stream.py` | dump the raw per-frame stream per hand (debugging) |

## Data-integrity contract (see SCHEMA.md for full detail)
- **Gate:** a hand is `gradeable` only if all 10 checks pass (actions complete/ordered, no
  double-act, position_consistent, board_concat_consistent, streets_well_formed,
  pot_reconciles, hero_net_reconciles, hero_cards_present, min_card_conf_ok).
- **`amount`** = incremental chips this action commits; **`to`** = bet level after.
  `Σ amount = pot + uncalled_returned`.
- **Pot accounting is live-aware:** chips matched only by players who then folded are dead
  money, but the aggressor's excess over the highest *live* call is returned uncalled
  (all fold to a raise ⇒ pot = the dead blinds).
- **Positions** are derived deterministically from `button_seat` (the single source of truth).
- **rake** is derived (`pot − Σ awards`), never hardcoded; `null` if it can't be determined.

## Known gaps / next steps (prioritized)
1. **Villain showdown hole cards** — NOT read by the CV layer (the one real gap). So
   `showdown.cards` for villains is `null` and a *villain* 72o bounty can't be confirmed.
   Needs per-seat exposed-card ROIs in the layout + a re-extraction.
2. **Performance** (~6–11 s/frame, dominated by per-card EasyOCR). Win: template-match card
   ranks (suit is already color-based) and OCR cards only when the board count changes.
3. **Side-seat bet ROIs** (MR/LL/LR) are estimated by symmetry — verify when those seats are
   occupied (the sample clip is only 4-handed).
4. **Boundary/partial hands** (e.g. the last hand in a clip) — starting-stack/board bleed-over
   is mitigated but such hands are flagged; could be improved.

## Where to look
`CLAUDE.md` (AI context) · `README.md` (usage) · `SCHEMA.md` (output contract) ·
`docs/STEP0_ORIENTATION.md` (how the reducer derives each field) · `tasks/todo.md` &
`tasks/lessons.md` (plan + gotchas).
