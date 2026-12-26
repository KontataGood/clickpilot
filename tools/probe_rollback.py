"""CI only. Exercise two packaged builds against disposable profile copies."""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns, sleep

ROOT = Path(__file__).resolve().parents[1]
DIST = Path("dist/ClickPilot")
EXE = DIST / "ClickPilot.exe"
CONFIG = Path("AppData/Local/ClickPilot/config.json")
MARKER = b"SMOKE_READY"


def launch(command: list[str], home: Path, cwd: Path) -> int:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["USERPROFILE"] = str(home)
    env["PYTHONNOUSERSITE"] = "1"
    log = (home / CONFIG).with_name("activity.log")
    if log.exists():
        raise ValueError("Profile is not fresh")
    started = perf_counter_ns()
    with subprocess.Popen([*command, "--smoke-test"], cwd=cwd, env=env) as child:
        try:
            while not (log.is_file() and MARKER in log.read_bytes()):
                if child.poll() is not None:
                    if log.is_file() and MARKER in log.read_bytes():
                        break
                    raise RuntimeError("Exited without readiness marker")
                if perf_counter_ns() - started > 30_000_000_000:
                    raise TimeoutError("Readiness timeout")
                sleep(0.01)
            elapsed = perf_counter_ns() - started
            if child.wait(timeout=5) != 0:
                raise RuntimeError("Non-zero exit")
        finally:
            if child.poll() is None:
                child.kill()
    return elapsed


def seed(home: Path, flat: bool) -> Path:
    path = home / CONFIG
    path.parent.mkdir(parents=True)
    point = {"x": -20, "y": 1, "interval": 7, "toggle_hotkey": "F9"}
    settings = (
        point
        if flat
        else {
            "profiles": {"One": {"interval": 2}, "Два": point},
            "active_profile": "Два",
            "autostart": False,
        }
    )
    path.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
    return path


def rollback(
    folder: Path, previous: Path, candidate: Path, flat: bool
) -> dict[str, str]:
    original = seed(folder / "original", flat)
    raw = original.read_bytes()
    records = {"sha256": sha256(raw).hexdigest()}
    for stage, exe in (
        ("before", previous),
        ("copy", candidate),
        ("broken", candidate),
        ("restored", previous),
    ):
        home = folder / ("original" if stage == "restored" else stage)
        path = home / CONFIG
        if stage != "restored":
            path.parent.mkdir(parents=True)
            shutil.copyfile(original, path)
        if stage == "broken":
            path.write_bytes(b'{"profiles":')
        expected = path.read_bytes()
        launch([str(exe)], home, folder)
        if path.read_bytes() != expected or original.read_bytes() != raw:
            raise RuntimeError(f"Unexpected settings mutation in {stage}")
        records[stage] = sha256(path.read_bytes()).hexdigest()
    return records


def main() -> None:
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Only run on the dedicated Windows CI worker")
    previous = ROOT / "previous" / EXE
    candidate = ROOT / EXE
    reports = ROOT / "rollback-reports"
    reports.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        results = {}
        print(
            "EXE hashes",
            sha256(previous.read_bytes()).hexdigest(),
            sha256(candidate.read_bytes()).hexdigest(),
            flush=True,
        )
        for flat in (True, False):
            label = "flat" if flat else "profiles"
            results[label] = rollback(folder / label, previous, candidate, flat)
        print("Rollback:", results, flush=True)
        (reports / "profiles.json").write_text(
            json.dumps(results, indent=2), encoding="utf-8"
        )
        for label, cwd in (("project", ROOT), ("external", folder)):
            home = folder / label
            home.mkdir()
            elapsed = launch(
                [sys.executable, str(ROOT / "run_clickpilot.py")], home, cwd
            )
            print("Source launcher", label, "ready_ns", elapsed, flush=True)

        builds = [("previous", previous), ("candidate", candidate)]
        timings: dict[str, list[int]] = {name: [] for name, _ in builds}
        with (reports / "startup.csv").open("x", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["trial", "build", "ready_ns"])
            for trial in range(10):
                for name, exe in builds[:: 1 if trial % 2 == 0 else -1]:
                    home = folder / f"{trial}-{name}"
                    home.mkdir()
                    elapsed = launch([str(exe)], home, folder)
                    writer.writerow([trial, name, elapsed])
                    timings[name].append(elapsed)
        for name, exe in builds:
            size = sum(p.stat().st_size for p in exe.parent.rglob("*") if p.is_file())
            print(name, "median_ready_ns", median(timings[name]), "dist_bytes", size)
        ratio = median(timings["candidate"]) / median(timings["previous"])
        print("Startup ratio", ratio)
        if ratio > 1.10:
            print("::warning::Repeat and investigate startup before promotion")


if __name__ == "__main__":
    main()
