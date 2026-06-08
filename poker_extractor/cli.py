"""Command-line interface for the PPPoker hand extractor.

  extract   video -> hands.json  (optionally via a cached FrameState stream)
  recon     cached states.jsonl -> hands.json  (fast; no OCR)
"""
from __future__ import annotations

import json
import time

import typer

from .export import coverage_report, summary, write_hands_json, write_per_hand
from .handhistory import build_session
from .layout import Layout
from .reconstruct import reconstruct_session

app = typer.Typer(add_completion=False, help="PPPoker screen-recording -> hand JSON")

DEFAULT_LAYOUT = "layouts/pppoker_7max_1180x2556.json"


def _states_from_video(video, layout, fps, dedup, cache):
    from .reader import read_frame
    from .states_io import frame_to_dict
    from .video import FrameSampler
    lay = Layout.from_json(layout)
    sampler = FrameSampler(video, sample_fps=fps)
    states, t0 = [], time.time()
    cache_f = open(cache, "w", encoding="utf-8") if cache else None
    for sf in sampler.frames(dedup_dist=dedup):
        fs = read_frame(sf.image, lay, idx=sf.idx, t=sf.t)
        states.append(fs)
        if cache_f:
            cache_f.write(json.dumps(frame_to_dict(fs)) + "\n")
        if len(states) % 10 == 0:
            typer.echo(f"  read {len(states)} frames (t={sf.t:.0f}s, "
                       f"{(time.time()-t0)/len(states):.2f}s/frame)")
    sampler.release()
    if cache_f:
        cache_f.close()
    return states


@app.command()
def extract(
    video: str = typer.Option(..., help="path to the screen recording"),
    out: str = typer.Option("hands.json", help="output JSON path"),
    layout: str = typer.Option(DEFAULT_LAYOUT),
    fps: float = typer.Option(3.0, help="frames/sec to sample"),
    dedup: int = typer.Option(2, help="dHash distance below which frames are skipped"),
    cache: str = typer.Option("", help="also write the FrameState stream here (JSONL)"),
    per_hand_dir: str = typer.Option("", help="also write one JSON file per hand here"),
    debug_dir: str = typer.Option("", help="render annotated overlays for flagged hands here"),
):
    """Full pipeline: video -> JSON."""
    states = _states_from_video(video, layout, fps, dedup, cache or None)
    hands = build_session(reconstruct_session(states), video_name=video)
    write_hands_json(hands, out)
    if per_hand_dir:
        write_per_hand(hands, per_hand_dir)
    if debug_dir:
        from .debug_overlay import render_overlays
        n = render_overlays(video, layout, hands, debug_dir)
        typer.echo(f"rendered {n} debug overlays -> {debug_dir}")
    typer.echo(summary(hands))
    typer.echo(coverage_report(hands))
    typer.echo(f"\nwrote {out}")


@app.command()
def recon(
    states: str = typer.Option(..., help="cached states.jsonl from a prior extract"),
    out: str = typer.Option("hands.json"),
    video_name: str = typer.Option("Sample.mp4"),
    per_hand_dir: str = typer.Option(""),
    video: str = typer.Option("", help="video path (only needed for --debug-dir overlays)"),
    layout: str = typer.Option(DEFAULT_LAYOUT),
    debug_dir: str = typer.Option(""),
):
    """Reconstruct hands from a cached FrameState stream (fast, no OCR)."""
    from .states_io import load_jsonl
    st = load_jsonl(states)
    hands = build_session(reconstruct_session(st), video_name=video_name)
    write_hands_json(hands, out)
    if per_hand_dir:
        write_per_hand(hands, per_hand_dir)
    if debug_dir and video:
        from .debug_overlay import render_overlays
        n = render_overlays(video, layout, hands, debug_dir)
        typer.echo(f"rendered {n} debug overlays -> {debug_dir}")
    typer.echo(summary(hands))
    typer.echo(coverage_report(hands))
    typer.echo(f"\nwrote {out}")


if __name__ == "__main__":
    app()
