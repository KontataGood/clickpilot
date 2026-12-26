"""Validate all 18 timer traces and summarize absolute drift from the plan."""

import csv
import sys
from collections import defaultdict
from math import ceil
from pathlib import Path
from statistics import median


def summarize(path: Path) -> list[str]:
    groups: dict[tuple[int, int], list[int]] = defaultdict(list)
    totals: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    last: dict[tuple[int, int, int], tuple[int, int]] = {}
    expected = {
        (ms, log, rep) for ms in (10, 50, 500) for log in (0, 1) for rep in range(1, 4)
    }
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            ms, log, rep = int(row["ms"]), int(row["log"]), int(row["rep"])
            run = (ms, log, rep)
            tick = int(row["tick"])
            plan, actual = int(row["plan_us"]), int(row["dispatch_us"])
            previous, stamp = last.get(run, (0, 0))
            stop = int(row["stop_us"])
            stopped = int(row["stopped_us"])
            cpu = int(row["cpu_us"])
            if run not in expected or tick != previous + 1 or plan != ms * tick * 1000:
                raise ValueError(f"Invalid tick {tick} in {run}")
            if not stamp <= actual <= stop <= stopped or cpu < 0:
                raise ValueError(f"Invalid times at tick {tick} in {run}")
            timing = (stop, stopped, cpu)
            if totals.setdefault(run, timing) != timing:
                raise ValueError(f"Inconsistent totals in {run}")
            last[run] = tick, actual
            groups[ms, log].append(abs(actual - plan))

    if totals.keys() != expected:
        raise ValueError(f"Missing runs: {sorted(expected - totals.keys())}")

    lines = ["ms log n median_us p95_us max_us max_stop_us median_cpu_us shortfall"]
    for (ms, log), samples in sorted(groups.items()):
        runs = [(ms, log, rep) for rep in range(1, 4)]
        stops = [totals[k][1] - totals[k][0] for k in runs]
        times = [totals[k][2] for k in runs]
        missing = sum(max(0, totals[k][0] // (ms * 1000) - last[k][0]) for k in runs)
        p95 = sorted(samples)[ceil(len(samples) * 0.95) - 1]
        lines.append(
            f"{ms} {log} {len(samples)} {median(samples)} {p95} {max(samples)} "
            f"{max(stops)} {median(times)} {missing}"
        )
    return lines


if __name__ == "__main__":
    print(*summarize(Path(sys.argv[1])), sep="\n")
