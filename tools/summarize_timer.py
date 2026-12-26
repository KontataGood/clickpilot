"""Summarize a benchmark_clicker CSV. One stop and CPU sample per repetition."""

import csv
import sys
from collections import defaultdict
from math import ceil
from statistics import median

groups: dict[tuple[int, int], list[int]] = defaultdict(list)
runs: dict[tuple[int, int], dict[int, tuple[int, int]]] = defaultdict(dict)
with open(sys.argv[1], encoding="utf-8", newline="") as stream:
    for row in csv.DictReader(stream):
        key = int(row["ms"]), int(row["log"])
        groups[key].append(abs(int(row["dispatch_us"]) - int(row["plan_us"])))
        runs[key][int(row["rep"])] = (
            int(row["stopped_us"]) - int(row["stop_us"]),
            int(row["cpu_us"]),
        )
print("ms log n median_us p95_us max_us max_stop_us median_cpu_us")
for key, samples in sorted(groups.items()):
    if set(runs[key]) != {1, 2, 3}:
        raise ValueError(f"Incomplete runs for {key}")
    stops, cpu = zip(*runs[key].values(), strict=True)
    p95 = sorted(samples)[ceil(len(samples) * 0.95) - 1]
    print(*key, len(samples), median(samples), p95, max(samples), max(stops), median(cpu))
