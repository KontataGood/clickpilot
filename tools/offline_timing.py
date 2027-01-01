"""Offline rehearsal, only from the pinned TIMING.PYZ under isolated Python."""
import hashlib
import json
import random
import runpy
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

REVS = ("76fde5f7e3715f174b3177f1a4899097de3ed7c9", "88ccb781380990e6329cb1a082dfa4ce479b5d24")
P2 = "4d857b27d7184763464c8a7e466eb6a13ee3945b"
PINS = {
    "clicker.py": "bdd4e53e3edb1e3e363504155886079c2a53291c7d449f5a5fa4abb911d94323",
    "input_guard.py": "0ed60d6243ef6e1812dc5254773586e5a901bf1e9b39e2f0a618e2a6b77f1e75",
    "review_stop.py": "aa0226266825c7990de6afa054e399dd5255a4343a418d84a20277303652fe66",
}
clock = time.perf_counter_ns


def require(ok):
    if not ok:
        raise ValueError


def verified(lab, tmp):
    require((lab / "REVISIONS.txt").read_bytes() == f"A {REVS[0]}\nB {REVS[1]}\n".encode())
    with zipfile.ZipFile(sys.argv[0]) as archive:
        blobs = {n: archive.read(n) for n in ("input_guard.py", "review_stop.py")}
    for label in "AB":
        path = lab / label / "src/clickpilot/clicker.py"
        with path.open("rb") as stream:
            blobs[label + "/clicker.py"] = stream.read(65537)
    for name, blob in blobs.items():
        require(hashlib.sha256(blob).hexdigest() == PINS[Path(name).name])
        target = tmp / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(blob)


def timers(tmp, label):
    for name in ("pyautogui", "PySide6", "PySide6.QtCore"):
        sys.modules[name] = ModuleType(name)
    mouse = sys.modules["pyautogui"]
    mouse.click = Mock()
    qt = sys.modules["PySide6.QtCore"]
    qt.QObject = object
    qt.Signal = lambda *args: Mock()
    qt.Slot = lambda: lambda f: f
    qt.QTimer = lambda parent: Mock()
    engine = runpy.run_path(str(tmp / label / "clicker.py"))["Clicker"]()
    engine.configure(0, 0, 10, "left", "ms")
    tick = engine._timer.timeout.connect.call_args.args[0]
    samples = []
    for _ in range(100):
        engine.start()
        start = clock()
        time.sleep(0.01)
        wake = clock()
        tick()
        request = clock()
        engine.stop()
        end = clock()
        tick()
        require(not engine.is_running and mouse.click.call_count == len(samples) + 1)
        samples.append([wake - start, end - request])
    return samples


def stops(tmp):
    module = runpy.run_path(str(tmp / "input_guard.py"))
    ready = module["Admission"](emergency_registered=True, permitted=True, unlocked=True,
                                focused=True, geometry_current=True, available=True)
    rows = ["load,trial,seq,ns,event"]
    for load in ("idle", "busy"):
        rng = random.Random(7301)
        for trial in range(1, 101):
            events = []
            signal = threading.Event()
            delay = rng.randint(1, 50) / 1000

            def mark(event):
                events.append((clock(), event))

            def request():
                time.sleep(delay)
                mark("stop_requested")
                signal.set()

            def change(name, down):
                if down:
                    mark("action")
                    worker = threading.Thread(target=request, daemon=True)
                    worker.start()
                    deadline = clock() + 2_000_000_000
                    if load == "idle":
                        require(signal.wait(2))
                    else:
                        while not signal.is_set():
                            require(clock() < deadline)
                    guard.stop()
                    mark("gate_closed")
                    worker.join(1)
                    require(not worker.is_alive())
                else:
                    mark("release")
                return 1

            guard = module["InputGuard"](lambda _: ready, change)
            try:
                guard.perform(("first", "second"))
            except module["GuardError"]:
                require(not guard.blocked)
            else:
                raise ValueError
            require([e for _, e in events] == ["action", "stop_requested", "gate_closed", "release"])
            mark("cleanup_done")
            for seq, (ns, event) in enumerate(events, 1):
                rows.append(f"{load},{trial},{seq},{ns},{event}")
    return ("\n".join(rows) + "\n").encode()


def summarize(tmp, raw, csv):
    review = runpy.run_path(str(tmp / "review_stop.py"))
    summary = review["review"](csv)
    samples = json.loads(raw)
    require(list(samples) == ["A", "B"])
    ab = {}
    for label, rows in samples.items():
        require(len(rows) == 100 and all(type(row) is list and len(row) == 2 and
                all(type(n) is int and 0 <= n < 2**63 for n in row) for row in rows))
        ab[label] = [review["percentiles"](list(col))["p95"] for col in zip(*rows)]
    return {"schema": 1, "mode": "host_ns_fake_only", "gates": "UNVERIFIED",
            "revs": [r[:8] for r in (*REVS, P2)], "p95_sleep10_stop_ns": ab,
            "p95_close_cleanup_ns": {k: [v["close_ns"]["p95"], v["cleanup_ns"]["p95"]]
                                     for k, v in summary.items()},
            "sha256": hashlib.sha256(raw + b"\0" + csv).hexdigest()}


def main():
    stage = "environment"
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
        require(sys.version_info[:2] == (3, 12) and len(sys.argv) in (1, 2, 4))
        lab = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"C:\Lab")
        start = clock()
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            stage = "integrity"
            verified(lab, tmp)
            if len(sys.argv) == 4:
                stage = "review"
                require(sys.argv[2] == "--review")
                out = Path(sys.argv[3])
                blobs = []
                for name in ("timer.json", "stop.csv", "summary.json"):
                    with (out / name).open("rb") as stream:
                        data = stream.read(131073)
                    require(len(data) <= 131072)
                    blobs.append(data)
                report = json.dumps(summarize(tmp, *blobs[:2]), separators=(",", ":"))
                require(report.encode() == blobs[2])
            else:
                stage = "timer"
                raw = json.dumps({label: timers(tmp, label) for label in "AB"}).encode()
                stage = "stop"
                csv = stops(tmp)
                stage = "summary"
                report = json.dumps(summarize(tmp, raw, csv), separators=(",", ":"))
                out = Path(tempfile.mkdtemp(prefix="ClickPilot-Timing-"))
                (out / "timer.json").write_bytes(raw)
                (out / "stop.csv").write_bytes(csv)
                (out / "summary.json").write_bytes(report.encode())
                print(out.name, "elapsed_ms", (clock() - start) // 1_000_000)
        print(report)
        return 0
    except Exception:
        print(json.dumps({"status": "BLOCKED", "stage": stage}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
