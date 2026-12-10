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


def cpu_times():
    raw = app('for p in $(ps -o pid= -u $(id -u)); do cat /proc/$p/stat 2>/dev/null; done; true\n')
    values = {}
    for row in raw.decode().splitlines():
        match = re.match(r"(\d+) \((.*)\) (.*)", row)
        if match:
            fields = match[3].split()
            values[match[1]] = (match[2], int(fields[11]), int(fields[12]))
    return values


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
(args.output / "thermal-before.txt").write_bytes(adb("shell", "dumpsys", "thermalservice"))
commands = []
for _ in range(args.cycles):
    if args.scene == "home":
        commands += ["swipe", ".85", ".5", ".15", ".5", "1",
                     "swipe", ".15", ".5", ".85", ".5", "1"]
    else:
        commands += ["swipe", ".5", ".8", ".5", ".3", "1",
                     "swipe", ".5", ".3", ".5", ".8", "1"]
(args.output / "screen-before.png").write_bytes(adb("exec-out", "screencap", "-p"))
cpu_before = cpu_times()
adb("shell", "dumpsys", "SurfaceFlinger", "--timestats", "-enable", "-clear")
size = int(app(f"stat -c %s {log}\n"))
kernel_size = int(app("stat -c %s files/ikernel.log\n"))
started = time.monotonic()
subprocess.run(["bash", str(repo / "scripts/panel.sh"), *commands], check=True)
gesture_seconds = time.monotonic() - started
raw = app(f"tail -c +{size + 1} {log}\n")
seconds = time.monotonic() - started
(args.output / "surfaceflinger.txt").write_bytes(
    adb("shell", "dumpsys", "SurfaceFlinger", "--timestats", "-dump")
)
cpu_after = cpu_times()
(args.output / "host.log").write_bytes(raw)
(args.output / "kernel.log").write_bytes(app(f"tail -c +{kernel_size + 1} files/ikernel.log\n"))
(args.output / "thermal-after.txt").write_bytes(adb("shell", "dumpsys", "thermalservice"))

(args.output / "screen.png").write_bytes(adb("exec-out", "screencap", "-p"))
times = [int(t) for t in re.findall(rb"frame sent: seq \d+ mono_ns (\d+)", raw)]
if len(times) < 2:
    parser.error("fewer than two traced Vulkan images, enable gpu-host --trace-frames")
gaps = [(b - a) / 1e6 for a, b in zip(times, times[1:])]
result = dict(scene=args.scene, cycles=args.cycles, seconds=seconds, gesture_seconds=gesture_seconds,
              new_images=len(times), delivery_fps=len(times) / seconds,
              median_ms=quantile(gaps, .5), p95_ms=quantile(gaps, .95),
              p99_ms=quantile(gaps, .99), max_ms=max(gaps),
              measurement="new Vulkan image delivery before acquire fence signals")
cpu = {}
for pid, (name, user, system) in cpu_after.items():
    before = cpu_before.get(pid)
    if before and before[0] == name:
        total = cpu.setdefault(name, dict(user_seconds=0, system_seconds=0))
        total["user_seconds"] += (user - before[1]) / 100
        total["system_seconds"] += (system - before[2]) / 100
result["cpu"] = cpu
# Linux USER_HZ is 100 on Android. Only processes present at both samples contribute.
metrics = re.findall(rb"rt metrics at ([0-9.]+): Metrics \{ ([^\n]+)", raw)
if len(metrics) >= 2:
    first, last = metrics[0], metrics[-1]
    result["runtime_counter_seconds"] = float(last[0]) - float(first[0])
    counters = {}
    for key in ["submissions", "submit_call_nanos", "queue_lock_wait_nanos",
                "commit_to_scheduled_nanos", "gpu_run_nanos", "passes", "barriers",
                "attachment_read_copies", "attachment_read_copy_bytes", "bytes_copied",
                "pipelines_created", "pipeline_creation_nanos", "first_use_wait_nanos"]:
        pattern = rb"\b" + key.encode() + rb": (\d+)"
        begin, end = re.search(pattern, first[1]), re.search(pattern, last[1])
        if begin and end:
            counters[key] = int(end[1]) - int(begin[1])
    result["runtime_counters"] = counters
# SurfaceFlinger reports actual presentation intervals for this application's layer.
# Retain its histogram buckets rather than claim precision finer than Android records.
sf = (args.output / "surfaceflinger.txt").read_text()
layers = sf.split("layerName = ")
for layer in layers[1:]:
    if not layer.startswith("iDroid panel#"):
        continue
    fps = re.search(r"averageFPS = ([0-9.]+)", layer)
    histogram = re.search(r"present2present histogram is as below:\n([^\n]+)", layer)
    if fps and histogram:
        bins = [(int(ms), int(count)) for ms, count in
                re.findall(r"(\d+)ms=(\d+)", histogram[1])]
        count = sum(n for _, n in bins)
        def bucket(q):
            cumulative = 0
            for ms, n in bins:
                cumulative += n
                if cumulative >= count * q:
                    return ms
        result["presentation"] = dict(fps=float(fps[1]), intervals=count,
                                      median_bucket_ms=bucket(.5),
                                      p95_bucket_ms=bucket(.95), p99_bucket_ms=bucket(.99))
    break
(args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps({k: v for k, v in result.items() if k != "cpu"}, indent=2))
