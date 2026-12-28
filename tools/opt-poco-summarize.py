"""Summarize opt-poco series (summary.json per window) into a compact table.

Usage: python tools/opt-poco-summarize.py <series> [<series> ...]
Prints per-window SF FPS, present/s, draw/s, cores, clocks, thermals plus clock-normalized
draw/(core*policy7GHz) and per-series means; flags windows whose policy7 median is below 2.0 GHz.
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "opt-poco"


def load(series):
    rows = []
    for w in sorted((ROOT / series).glob("w*/summary.json")):
        s = json.loads(w.read_text(encoding="utf-8"))
        p7 = float(s.get("performancePolicyMedianGHz") or 0)
        cores = float(s.get("averageUsedCores") or 0)
        draw = float(s.get("runtimeDrawCallsPerSecond") or 0)
        rows.append({
            "w": w.parent.name,
            "sf": float(s.get("sfFps") or 0),
            "present": float(s.get("runtimePresentCallsPerSecond") or 0),
            "draw": draw,
            "cores": cores,
            "p0": float(s.get("policy0MedianGHz") or 0),
            "p7": p7,
            "t0": s.get("thermalStartC"),
            "t1": s.get("thermalEndC"),
            "p95": s.get("sfP95UpperMs"),
            "p99": s.get("sfP99UpperMs"),
            "dpc": draw / cores if cores else 0,
            "dpcg": draw / (cores * p7) if cores and p7 else 0,
        })
    return rows


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    hdr = f"{'series':22s} {'w':3s} {'SF':>7s} {'pres':>7s} {'draw/s':>9s} {'cores':>6s} {'p0':>5s} {'p7':>5s} {'t0':>5s} {'t1':>5s} {'p95':>4s} {'p99':>4s} {'draw/core':>9s} {'draw/c/GHz':>10s}"
    print(hdr)
    for series in argv:
        rows = load(series)
        for r in rows:
            flag = "*" if r["p7"] and r["p7"] < 2.0 else " "
            print(f"{series:22s} {r['w']:3s} {r['sf']:7.3f} {r['present']:7.3f} {r['draw']:9.1f} {r['cores']:6.3f} {r['p0']:5.2f} {r['p7']:5.2f}{flag} {str(r['t0']):>5s} {str(r['t1']):>5s} {str(r['p95']):>4s} {str(r['p99']):>4s} {r['dpc']:9.1f} {r['dpcg']:10.1f}")
        if rows:
            matched = [r for r in rows if r["p7"] >= 2.0] or rows
            print(f"{series:22s} mean(all)      SF {statistics.mean(r['sf'] for r in rows):7.3f}  draw/core {statistics.mean(r['dpc'] for r in rows):9.1f}   | clock-matched(p7>=2.0, n={len(matched)}) SF {statistics.mean(r['sf'] for r in matched):7.3f} draw/c/GHz {statistics.mean(r['dpcg'] for r in matched):8.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
