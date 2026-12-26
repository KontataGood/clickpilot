"""Probe Clicker stop, idle and sustained load without any desktop library."""

import argparse
import csv
import random
import sys
from math import ceil
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from types import ModuleType

import psutil
from PySide6.QtCore import QCoreApplication, QEventLoop, Qt, QTimer


def wait_ms(delay: int) -> None:
    loop = QEventLoop()
    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(delay)
    loop.exec()


def run(folder: Path, full: bool) -> None:
    if "clickpilot.clicker" in sys.modules or "pyautogui" in sys.modules:
        raise RuntimeError("Start in a fresh interpreter")
    backend = ModuleType("pyautogui")
    sys.modules["pyautogui"] = backend
    from clickpilot.clicker import Clicker

    app = QCoreApplication([])
    app.setApplicationName("Foundation session")
    count = 0

    def record(**kwargs: object) -> None:
        nonlocal count
        count += 1

    backend.click = record
    engine = Clicker()
    errors: list[str] = []
    engine.error_occurred.connect(errors.append)
    rng = random.Random(7301)
    delays = []
    with (folder / "cancel.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "trial",
                "interval_ms",
                "delay_ms",
                "dispatches",
                "request_ns",
                "stopped_ns",
                "late",
            ]
        )
        for trial in range(100):
            interval = 86400000 if trial == 0 else 10
            delay = rng.randint(1, 50)
            engine.configure(0, 0, interval, "left", "ms")
            before = count
            engine.start()
            wait_ms(delay)
            request = perf_counter_ns()
            engine.stop()
            stopped = perf_counter_ns()
            delays.append(stopped - request)
            dispatched = count
            engine._click()
            wait_ms(15)
            writer.writerow(
                [
                    trial,
                    interval,
                    delay,
                    dispatched - before,
                    request,
                    stopped,
                    count - dispatched,
                ]
            )
            if (
                errors
                or engine.is_running
                or count != dispatched
                or (trial == 0 and count)
            ):
                raise RuntimeError(f"Invalid cancellation {trial}: {errors}")
    print(
        "cancel_trials=100 late=0 p95_stop_ns=",
        sorted(delays)[94],
        "max_ns=",
        max(delays),
        flush=True,
    )

    process = psutil.Process()
    with (folder / "session.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["phase", "elapsed_ns", "cpu_ns", "rss_bytes", "dispatches"])
        for phase, seconds in (("idle", 300), ("load", 1800)):
            start_count = count
            if phase == "load":
                engine.configure(0, 0, 10, "left", "ms")
                engine.start()
            start = perf_counter_ns()
            cpu_start = process_time_ns()
            initial = process.memory_info().rss
            peak = initial
            duration = seconds if full else 1
            writer.writerow([phase, 0, 0, initial, 0])
            while True:
                remaining = duration * 1_000_000_000 - (perf_counter_ns() - start)
                if remaining <= 0:
                    break
                wait_ms(min(1000, ceil(remaining / 1_000_000)))
                elapsed = perf_counter_ns() - start
                cpu = process_time_ns() - cpu_start
                rss = process.memory_info().rss
                peak = max(peak, rss)
                writer.writerow([phase, elapsed, cpu, rss, count - start_count])
                f.flush()
            engine.stop()
            print(
                phase,
                "seconds=",
                elapsed / 1e9,
                "dispatches=",
                count - start_count,
                "cpu_pct_one_core=",
                round(100 * cpu / elapsed, 4),
                "rss_start_end_peak=",
                initial,
                rss,
                peak,
                flush=True,
            )
            if errors or (phase == "idle") != (count == start_count):
                raise RuntimeError(f"Unexpected dispatch count or errors: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.full)
