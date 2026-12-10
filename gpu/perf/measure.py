#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rootless active-gesture measurement against a host with --trace-frames.

Select the requested iOS scene before running. Frame delivery precedes its acquire
fence and is not an on-glass presentation timestamp. All intervals are retained.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("scene", choices=["home", "settings", "library"])
parser.add_argument("output", type=Path)
parser.add_argument("--cycles", type=int, default=8)
args = parser.parse_args()
args.output.mkdir(parents=True, exist_ok=True)
repo = Path(__file__).resolve().parents[2]


def adb(*words):
    return subprocess.check_output(["adb", *words])


def app(command):
    return subprocess.check_output(
        ["adb", "shell", "run-as", "dev.idroid.panel", "sh"], input=command.encode()
    )


def quantile(values, q):
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


activity = adb("shell", "dumpsys", "activity", "activities").decode()
if not re.search(r"topResumedActivity=.*dev\.idroid\.panel/", activity):
    parser.error("bring the iDroid panel to the foreground first")
log = "files/gpu-host.log"
size = int(app(f"stat -c %s {log}\n"))
(args.output / "thermal-before.txt").write_bytes(adb("shell", "dumpsys", "thermalservice"))
adb("shell", "dumpsys", "SurfaceFlinger", "--timestats", "-enable", "-clear")
commands = []
for _ in range(args.cycles):
    if args.scene == "home":
        commands += ["swipe", ".85", ".5", ".15", ".5", "1",
                     "swipe", ".15", ".5", ".85", ".5", "1"]
    else:
        commands += ["swipe", ".5", ".8", ".5", ".3", "1",
                     "swipe", ".5", ".3", ".5", ".8", "1"]
started = time.monotonic()
subprocess.run(["bash", str(repo / "scripts/panel.sh"), *commands], check=True)
seconds = time.monotonic() - started
raw = app(f"tail -c +{size + 1} {log}\n")
(args.output / "host.log").write_bytes(raw)
(args.output / "thermal-after.txt").write_bytes(adb("shell", "dumpsys", "thermalservice"))
(args.output / "surfaceflinger.txt").write_bytes(
    adb("shell", "dumpsys", "SurfaceFlinger", "--timestats", "-dump")
)
(args.output / "screen.png").write_bytes(adb("exec-out", "screencap", "-p"))
times = [int(t) for t in re.findall(rb"frame sent: seq \d+ mono_ns (\d+)", raw)]
if len(times) < 2:
    parser.error("fewer than two traced Vulkan images, enable gpu-host --trace-frames")
gaps = [(b - a) / 1e6 for a, b in zip(times, times[1:])]
result = dict(scene=args.scene, cycles=args.cycles, seconds=seconds,
              new_images=len(times), delivery_fps=len(times) / seconds,
              median_ms=quantile(gaps, .5), p95_ms=quantile(gaps, .95),
              p99_ms=quantile(gaps, .99), max_ms=max(gaps),
              measurement="new Vulkan image delivery before acquire fence signals")
(args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result, indent=2))
