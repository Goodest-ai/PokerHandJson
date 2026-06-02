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

## Example output (one hand)

```json
{
  "hand_id": "Sample_0002_c19",
  "source": { "site": "PPPoker", "video": "Sample.mp4", "video_offset_sec": 28.0 },
  "game": { "variant": "NLHE", "format": "cash", "max_seats": 7,
            "stakes": { "sb": 1.0, "bb": 2.0, "ante": 0.0, "currency": "chips" } },
  "is_bomb_pot": false,
  "button_seat": "hero",
  "hero": { "seat": "hero", "position": "BTN", "hole_cards": ["2c", "Qh"] },
  "players": [
    { "seat": "hero", "name": "Goodest", "position": "BTN", "starting_stack": 227.85, "is_hero": true, "hole_cards": ["2c", "Qh"] },
    { "seat": "TR", "name": "Proj. Rolle", "position": "SB", "starting_stack": 29.95 },
    { "seat": "TL", "name": "karanrai", "position": "BB", "starting_stack": 199.94 },
    { "seat": "ML", "name": "nsmm", "position": "CO", "starting_stack": 66.46 }
  ],
  "board": ["3s", "Ac", "8c"],
  "streets": [
    { "name": "preflop", "board": [], "pot_after": 22.0, "actions": [
        { "seat": "TR", "position": "SB", "action": "post_sb", "amount": 1.0 },
        { "seat": "TL", "position": "BB", "action": "post_bb", "amount": 2.0 },
        { "seat": "ML", "position": "CO", "action": "call", "amount": 2.0, "to": 2.0 },
        { "seat": "hero", "position": "BTN", "action": "call", "amount": 2.0, "to": 2.0 },
        { "seat": "TR", "position": "SB", "action": "raise", "amount": 7.0, "to": 9.0 },
        { "seat": "hero", "position": "BTN", "action": "fold" } ] },
    { "name": "flop", "board": ["3s", "Ac", "8c"], "pot_after": 22.0, "actions": [] }
  ],
  "showdown": [ { "seat": "ML", "position": "CO", "result": "win", "amount": 12.9 } ],
  "result": { "pot": 22.0, "rake": 0.0, "hero_net": -2.0 },
  "confidence": 0.7,
  "needs_review": false,
  "review_reasons": []
}
```

Seats are referenced by a stable physical id (`hero`, `TL`/`TR` top, `ML`/`MR` middle,
`LL`/`LR` lower); `position` carries the poker label derived from the dealer button.

## Continuing on another machine

```bash
git clone https://github.com/Goodest-ai/PokerHandJson.git
cd PokerHandJson
uv python install 3.12
uv venv --python 3.12 .venv
uv pip install --python .venv -r requirements.txt
```
Then drop a recording into `samples/` (the sample video and all caches/outputs are
gitignored, so they don't come with the clone) and run `extract`. On first run EasyOCR
downloads its models automatically. `CLAUDE.md` + `tasks/` carry the full project context
so you (or an AI assistant) can continue without re-explaining anything. If your phone
records at a resolution other than 1180×2556 portrait, recalibrate the layout (below).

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
