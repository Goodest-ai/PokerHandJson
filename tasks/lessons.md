# Lessons

- **Calibrate ROIs from OCR detections, not by eye.** Running EasyOCR on a full frame and
  reading back the bounding boxes (scripts/ocr_dump.py) located pot/blinds/seats far more
  accurately than guessing pixel coordinates. Verify visually with annotate_layout.py.
- **Full-frame OCR misses small isolated digits** (e.g. a lone bet "1" next to a chip icon).
  Use a targeted, upscaled OCR pass on the specific ROI as a fallback for critical numbers.
- **Substring keyword bugs**: `"call"` contains `"all"`, so an `"all"`→all-in rule misfired
  on every call. Match `"allin"` (strip spaces first), not `"all"`.
- **Multi-line OCR regions get read left-to-right, interleaving lines** — anchor parsers on
  keywords ("Blinds:", "Bomb Pot:") instead of taking the first match.
- **Cache the expensive stage.** OCR is ~6 s/frame; serialize the FrameState stream to JSONL
  once, then iterate reconstruction logic instantly via `recon`.
- PPPoker specifics: 4-color deck (♠black ♣green ♥red ♦blue), the "Bomb Pot: N/20" counter
  increments per hand (use as hand index), hero hole cards overlap (split into 2 columns).
- Python 3.14 is too new for OpenCV/torch wheels — use a 3.12 venv via uv.
