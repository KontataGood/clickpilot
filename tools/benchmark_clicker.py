"""Headless QTimer baseline. Run in a fresh process with PYTHONPATH=src."""

import argparse
import csv
import logging
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from types import ModuleType

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer


def run(output: Path, duration_ms: int) -> None:
    if "pyautogui" in sys.modules or "clickpilot.clicker" in sys.modules:
        raise RuntimeError("Run this probe in a fresh Python process")
    backend = ModuleType("pyautogui")
    sys.modules["pyautogui"] = backend
    from clickpilot import activity_log
    from clickpilot.clicker import Clicker

    app = QCoreApplication([])
    app.setApplicationName("ClickPilot timer probe")
    with (
        output.open("x", newline="", encoding="utf-8") as stream,
        TemporaryDirectory() as tmp,
    ):
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "ms",
                "log",
                "rep",
                "tick",
                "plan_us",
                "dispatch_us",
                "stop_us",
                "stopped_us",
                "cpu_us",
            ]
        )
        activity_log.CONFIG_DIR = Path(tmp)
        activity_log.LOG_FILE = Path(tmp) / "probe.log"
        log = activity_log.ActivityLogger()
        try:
            for repeat in range(1, 4):
                for interval in (10, 50, 500):
                    for logging_on in (0, 1):
                        timestamps: list[int] = []

                        def record(*, x: int, y: int, button: str) -> None:
                            timestamps.append(perf_counter_ns())

                        backend.click = record
                        engine = Clicker()
                        engine.configure(0, 0, interval, "left", "ms")
                        errors: list[str] = []
                        engine.error_occurred.connect(errors.append)
                        if logging_on:
                            engine.click_performed.connect(
                                lambda: log.log("synthetic click")
                            )
                        loop = QEventLoop()
                        guard = QTimer()
                        guard.setSingleShot(True)
                        guard.timeout.connect(loop.quit)
                        guard.start(duration_ms)
                        cpu = process_time_ns()
                        start = perf_counter_ns()
                        engine.start()
                        loop.exec()
                        request = perf_counter_ns()
                        engine.stop()
                        stopped = perf_counter_ns()
                        cpu_used = (process_time_ns() - cpu) // 1000
                        if errors or not timestamps or engine.is_running:
                            raise RuntimeError(f"Invalid trace: {errors}")
                        count = len(timestamps)
                        engine._click()
                        if count != len(timestamps):
                            raise RuntimeError("Dispatch after stop")
                        for i, stamp in enumerate(timestamps, 1):
                            writer.writerow(
                                [
                                    interval,
                                    logging_on,
                                    repeat,
                                    i,
                                    i * interval * 1000,
                                    (stamp - start) // 1000,
                                    (request - start) // 1000,
                                    (stopped - start) // 1000,
                                    cpu_used,
                                ]
                            )
        finally:
            logging.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--duration-ms", type=int, choices=(2000, 60000), default=2000)
    options = parser.parse_args()
    run(options.output, options.duration_ms)
