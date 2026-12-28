"""Per-thread CPU accounting for opt-poco windows.

Usage: python tools/opt-poco-threads.py <series> [<series> ...]
Reads artifacts/opt-poco/<series>/threads-before-wN.txt and threads-after-wN.txt (tid|comm|utime|stime, plus
'clock|CLK_TCK|uptime idle') and prints core fractions per thread group for each window.
"""
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "opt-poco"
GROUPS = [
    (re.compile(r"^Game:Main"), "Game:Main"),
    (re.compile(r"^shadPS4:GpuComm"), "GpuComm"),
    (re.compile(r"^shadPS4:GpuSche"), "GpuSched"),
    (re.compile(r"^shadPS4:Present"), "Present"),
    (re.compile(r"^Thread\d+$"), "FEX guest workers (Thread*)"),
    (re.compile(r"^HavokWorker"), "Havok workers"),
    (re.compile(r"^FMOD"), "FMOD"),
    (re.compile(r"^LSX4|^shadPS4|^lsx4"), "other LSX4 host threads"),
]


def parse(path):
    threads, clk, uptime = {}, 100.0, None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split("|")
        if len(parts) >= 3 and parts[0] == "clock":
            clk = float(parts[1] or 100)
            uptime = float(parts[2].split()[0])
        elif len(parts) == 4 and parts[2].isdigit():
            threads[parts[0]] = (parts[1], int(parts[2]) + int(parts[3]))
    return threads, clk, uptime


def group_of(comm):
    for rx, name in GROUPS:
        if rx.search(comm):
            return name
    return "other"


def main(argv):
    for series in argv:
        d = ROOT / series
        for before in sorted(d.glob("threads-before-w*.txt")):
            w = before.name[len("threads-before-"):-4]
            after = d / f"threads-after-{w}.txt"
            if not after.exists():
                continue
            b, clk, ub = parse(before)
            a, _, ua = parse(after)
            if ub is None or ua is None or ua <= ub:
                continue
            dt = ua - ub
            per_group, total = defaultdict(float), 0.0
            for tid, (comm, ticks) in a.items():
                if tid in b:
                    delta = (ticks - b[tid][1]) / clk / dt
                    per_group[group_of(comm)] += delta
                    total += delta
            print(f"{series} {w}: window {dt:.1f}s, total {total:.3f} cores")
            for name, cores in sorted(per_group.items(), key=lambda kv: -kv[1]):
                print(f"    {name:32s} {cores:6.3f} cores")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
