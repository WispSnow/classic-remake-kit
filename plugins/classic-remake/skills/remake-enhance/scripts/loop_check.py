#!/usr/bin/env python3
"""Screen a looping clip for seam stalls, seam jumps, single-frame flashes and duplicates.

Needs ffmpeg on PATH; everything else is the standard library. The numbers are
reminders for a human reviewer, never an acceptance verdict: always also watch
the loop play twice in a row.

  python3 loop_check.py idle.mp4 [--wrap-window 12] [--ratio 0.35] [--size 64] [--json]

How it measures: frames are decoded at SIZE x SIZE grayscale; a "step" is the
mean absolute difference between consecutive frames, including the wrap step
from the last frame back to the first. The median is taken over moving steps
only, because some video models move only every other frame.
- stall: a step below RATIO x median within WRAP_WINDOW steps of the wrap
  (the loop visibly pauses at the seam);
- jump: the wrap step above JUMP x median (the loop visibly snaps);
- flash: a frame far from both neighbours while the neighbours agree;
- duplicate: a step of (near) zero.
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys


def decode_gray(path: str, size: int) -> list[bytes]:
    if not shutil.which("ffmpeg"):
        raise SystemExit("loop_check: ffmpeg is not on PATH")
    command = [
        "ffmpeg", "-v", "error", "-i", path,
        "-vf", f"scale={size}:{size}:flags=area,format=gray",
        "-f", "rawvideo", "-",
    ]
    raw = subprocess.run(command, check=True, capture_output=True).stdout
    frame = size * size
    if len(raw) < frame * 3:
        raise SystemExit(f"loop_check: {path} has fewer than 3 frames")
    return [raw[i : i + frame] for i in range(0, len(raw) - frame + 1, frame)]


def mad(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def analyse(
    frames: list[bytes],
    wrap_window: int = 12,
    ratio: float = 0.35,
    jump: float = 3.0,
    flash: float = 3.0,
    duplicate: float = 0.05,
) -> dict:
    n = len(frames)
    # steps[i] = frame i -> frame i+1 (mod n); steps[n-1] is the wrap step.
    steps = [mad(frames[i], frames[(i + 1) % n]) for i in range(n)]
    moving = [s for s in steps if s > duplicate]
    median = statistics.median(moving) if moving else 0.0
    report: dict = {
        "frames": n,
        "median_step": round(median, 3),
        "wrap_step": round(steps[-1], 3),
        "duplicates": [i + 1 for i, s in enumerate(steps[:-1]) if s <= duplicate],
        "stalls": [],
        "jump": None,
        "flashes": [],
    }
    if median == 0:
        report["note"] = "clip does not move"
        return report

    near_wrap = sorted({(n - 1 + offset) % n for offset in range(-wrap_window, wrap_window + 1)})
    for i in near_wrap:
        if steps[i] < ratio * median:
            report["stalls"].append({"step": f"{i}->{(i + 1) % n}", "value": round(steps[i], 3)})
    if steps[-1] > jump * median:
        report["jump"] = round(steps[-1] / median, 2)

    for i in range(n):
        prev_frame, next_frame = frames[(i - 1) % n], frames[(i + 1) % n]
        into, out_of = steps[(i - 1) % n], steps[i]
        across = mad(prev_frame, next_frame)
        if min(into, out_of) > flash * median and min(into, out_of) > flash * max(across, duplicate):
            report["flashes"].append({"frame": i, "value": round(min(into, out_of) / median, 2)})
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("video")
    parser.add_argument("--wrap-window", type=int, default=12)
    parser.add_argument("--ratio", type=float, default=0.35)
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    report = analyse(decode_gray(args.video, args.size), wrap_window=args.wrap_window, ratio=args.ratio)
    report["video"] = args.video
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{args.video}: {report['frames']} frames, median step {report['median_step']}, wrap step {report['wrap_step']}")
        if report.get("note"):
            print(f"  note: {report['note']}")
        for stall in report["stalls"]:
            print(f"  stall near seam at step {stall['step']} ({stall['value']})")
        if report["jump"]:
            print(f"  seam jump: wrap step is {report['jump']}x the median")
        for item in report["flashes"]:
            print(f"  single-frame flash at frame {item['frame']} ({item['value']}x median)")
        if report["duplicates"]:
            shown = ", ".join(map(str, report["duplicates"][:20]))
            more = " ..." if len(report["duplicates"]) > 20 else ""
            print(f"  duplicate frames: {len(report['duplicates'])} ({shown}{more})")
        if not (report["stalls"] or report["jump"] or report["flashes"]):
            print("  no seam or flash warnings — still watch it loop twice")
    flagged = bool(report["stalls"] or report["jump"] or report["flashes"])
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
