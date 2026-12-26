"""Paired 50 ms diagnostic. No changes to the application timer defaults."""

import argparse
import csv
import sys
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter_ns, process_time_ns
from types import ModuleType

from PySide6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer


def compare(output: Path, duration_ms: int) -> None:
    if "pyautogui" in sys.modules or "clickpilot.clicker" in sys.modules:
        raise RuntimeError("Fresh interpreter required")
    backend = ModuleType("pyautogui")
    sys.modules["pyautogui"] = backend
    from clickpilot.clicker import Clicker

    app = QCoreApplication([])
    app.setApplicationName("Timer mode comparison")
    with output.open("x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["rep", "mode", "tick", "dispatch_us", "end_us", "cpu_us"])
        for rep in range(4):
            for precise in (False, True) if rep % 2 == 0 else (True, False):
                ticks: list[int] = []

                def record(**kwargs: object) -> None:
                    ticks.append(perf_counter_ns())

                backend.click = record
                engine = Clicker()
                engine.configure(0, 0, 50, "left", "ms")
                if precise:
                    engine._timer.setTimerType(Qt.TimerType.PreciseTimer)
                mode = engine._timer.timerType().name
                errors: list[str] = []
                engine.error_occurred.connect(errors.append)
                loop = QEventLoop()
                guard = QTimer()
                guard.setSingleShot(True)
                guard.timeout.connect(loop.quit)
                guard.start(duration_ms)
                cpu = process_time_ns()
                start = perf_counter_ns()
                engine.start()
                loop.exec()
                end = (perf_counter_ns() - start) // 1000
                engine.stop()
                cpu_used = (process_time_ns() - cpu) // 1000
                if len(ticks) < 2 or engine.is_running or errors:
                    raise RuntimeError(f"Invalid trace: {errors}")
                for i, timestamp in enumerate(ticks, 1):
                    writer.writerow(
                        [rep, mode, i, (timestamp - start) // 1000, end, cpu_used]
                    )
                gaps = sorted((b - a) // 1000 for a, b in zip(ticks, ticks[1:]))
                print(
                    rep,
                    mode,
                    "n",
                    len(ticks),
                    "median_gap_us",
                    median(gaps),
                    "p95_gap_us",
                    gaps[ceil(0.95 * len(gaps)) - 1],
                    "end_us",
                    end,
                    "cpu_us",
                    cpu_used,
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--duration-ms", choices=[500, 15000], type=int, default=15000)
    args = parser.parse_args()
    compare(args.output, args.duration_ms)
