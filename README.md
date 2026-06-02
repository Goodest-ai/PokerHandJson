# PPPoker Recording → Hand-History JSON

Turns a **PPPoker mobile screen recording** (NLHE 7-max cash, with bomb pots) into
structured **per-hand JSON** you can hand to any LLM to review your play. Fully local /
free — OpenCV + EasyOCR, no paid API.

## How it works

```
video.mp4 ──► sample+dedup frames ──► read each frame (OCR + card CV) ──► FrameState stream
          ──► segment into hands (bomb-pot counter) ──► reconstruct action timeline
          ──► build per-hand JSON (+ QA / needs_review) ──► hands.json
```

| Module | Role |
|---|---|
| `video.py` | Sample frames at N fps, skip near-duplicates (dHash). |
| `layout.py` + `layouts/*.json` | Normalized ROIs (seats, board, pot, info, action). |
| `cards.py` | Card detection: suit by color (4-color deck), rank by OCR. |
| `ocr.py` | EasyOCR wrapper + parsers (amounts, pot, blinds, bomb counter). |
| `reader.py` | One frame → `FrameState` (one full-frame OCR pass + targeted bet OCR + cards). |
| `reconstruct.py` | Segment hands, detect positions/button, rebuild per-street actions. |
| `schema.py` / `handhistory.py` | Validated JSON + chip-conservation QA / `needs_review` flags. |
| `export.py` / `debug_overlay.py` | Write JSON; annotate flagged hands for quick review. |
| `cli.py` | `extract` (video→JSON) and `recon` (cached states→JSON). |

## Setup (Windows, Python 3.12 via uv)

```powershell
uv python install 3.12
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt
```

## Usage

```powershell
# Full pipeline (slow: OCR). Caches the FrameState stream for fast re-runs.
.venv\Scripts\python.exe -m poker_extractor.cli extract `
    --video samples\Sample.mp4 --out hands.json `
    --cache samples\states.jsonl --debug-dir debug

# Fast: re-reconstruct from the cache without re-running OCR
.venv\Scripts\python.exe -m poker_extractor.cli recon `
    --states samples\states.jsonl --out hands.json `
    --video samples\Sample.mp4 --debug-dir debug
```

`hands.json` is an array of hands; low-confidence hands have `needs_review: true` with
reasons, and a matching annotated PNG in `debug/`.

## Calibrating a different resolution / layout

ROIs are normalized, but were tuned for **1180×2556 portrait**. To recalibrate:
1. `python scripts/probe.py <video>` — dump sample frames.
2. `python scripts/ocr_dump.py <frame.png>` — get text positions.
3. Edit `scripts/make_layout.py`, rebuild, verify with `scripts/annotate_layout.py`.

## Known limitations / next steps

- **Performance**: ~6–11 s/frame (per-card EasyOCR). Biggest win: template-match card
  ranks (suit is already color-based) and OCR cards only when the board count changes.
- **Villain showdown cards** are not yet read (winner is derived from stack deltas). Needs
  per-seat exposed-card regions in the layout.
- **Side-seat bet ROIs** (MR/LL/LR) are estimated by symmetry — verify when those seats
  are occupied (the sample is 4-handed).
- Action *order* within a street is by frame appearance, not strict clockwise order.
- Hands where recording starts mid-hand are flagged `needs_review`.
