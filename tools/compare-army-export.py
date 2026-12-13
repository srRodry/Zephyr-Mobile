#!/usr/bin/env python3
"""Compare Army TDC telemetry windows in xe.log or diagnostic ZIPs.
Usage: python3 tools/compare-army-export.py before.zip after.zip --first 8400 --last 10320
Frame numbers alone do not prove identical gameplay: match checkpoint, settings,
driver, thermal state and camera independently. No claim of causal FPS gain.
"""
import argparse
import re
import statistics
import zipfile
from pathlib import Path

def lines(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            return z.read("current/xe.log").decode("utf-8", errors="replace").splitlines()
    return Path(path).read_text(errors="replace").splitlines()

def parse(path):
    frames = {}
    for line in lines(path):
        m = re.search(r"\b(ArmyWindow|ArmyStages|ArmyPath|ArmyFirstExport) frame=(\d+)\s+(.*)", line)
        if not m:
            continue
        kind, frame, payload = m.groups()
        data = dict(re.findall(r"(\w+)=([^\s]+)", payload))
        frames.setdefault(int(frame), {})[kind] = data
    return frames

def summarize(frames, lo, hi):
    selected = []
    for frame, data in sorted(frames.items()):
        if not lo <= frame <= hi or frame <= 120:
            continue
        if not all(k in data for k in ("ArmyWindow", "ArmyStages", "ArmyPath")):
            continue
        if data["ArmyWindow"].get("timing") != "true":
            continue
        # Reject incomplete windows rather than extrapolate.
        if frame - 120 < lo - 1:
            continue
        selected.append((frame, data))
    if not selected:
        raise ValueError("No complete timed windows in requested range")
    out = {}
    def metric(name, get):
        vals = []
        for _, d in selected:
            try:
                vals.append(get(d))
            except (KeyError, ValueError, ZeroDivisionError):
                continue
        if vals:
            out[name] = statistics.median(vals)
    metric("export wait ms/frame", lambda d: int(d["ArmyWindow"]["export_wait_us"]) / 120000)
    metric("first wait ms/frame", lambda d: int(d["ArmyStages"]["export_us"].split(",")[0]) / 120000)
    metric("first wait share %", lambda d: 100 * int(d["ArmyStages"]["export_us"].split(",")[0]) / int(d["ArmyWindow"]["export_wait_us"]))
    metric("submissions/frame", lambda d: int(d["ArmyPath"]["submits"]) / 120)
    metric("early submits/frame", lambda d: int(d["ArmyPath"]["early"]) / 120)
    metric("publication ms/frame", lambda d: int(d["ArmyStages"]["delta_us"]) / 120000)
    metric("first wait draw index", lambda d: int(d["ArmyFirstExport"]["draw_sum"]) / int(d["ArmyFirstExport"]["count"]))
    metric("first wait submission lag", lambda d: int(d["ArmyFirstExport"]["lag_sum"]) / int(d["ArmyFirstExport"]["count"]))
    metric("changed bytes %", lambda d: 100 * int(d["ArmyWindow"]["changed_bytes"]) / int(d["ArmyWindow"]["read_bytes"]))
    return selected, out

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before")
    p.add_argument("after", nargs="?")
    p.add_argument("--first", type=int, default=121)
    p.add_argument("--last", type=int, default=2**31-1)
    a = p.parse_args()
    b, x = summarize(parse(a.before), a.first, a.last)
    print(f"Before: {len(b)} complete windows ({b[0][0]}–{b[-1][0]})")
    y = {}
    if a.after:
        c, y = summarize(parse(a.after), a.first, a.last)
        print(f"After:  {len(c)} complete windows ({c[0][0]}–{c[-1][0]})")
        if [i for i, _ in b] != [i for i, _ in c]:
            print("WARNING: frame windows differ; control the gameplay independently.")
    print(f"{'Metric':30} {'Before':>12} {'After':>12}")
    for k in dict.fromkeys([*x, *y]):
        def fmt(d):
            return f"{d[k]:.3f}" if k in d else "n/a"
        print(f"{k:30} {fmt(x):>12} {fmt(y):>12}")

if __name__ == "__main__":
    main()
