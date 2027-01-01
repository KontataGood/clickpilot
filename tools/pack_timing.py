"""Build from Git blobs, exercise the guest command, verify tamper rejection."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from offline_timing import P2, PINS, REVS

ROOT = Path(__file__).resolve().parents[1]


def blob(rev, path):
    return subprocess.check_output(["git", "--no-replace-objects", "show", rev + ":" + path], cwd=ROOT)


def build(target, corrupt=False):
    with zipfile.ZipFile(target, "x") as z:
        for name, data in (
            ("__main__.py", blob("HEAD", "tools/offline_timing.py")),
            ("input_guard.py", blob(P2, "src/clickpilot/adapters/input_guard.py")),
            ("review_stop.py", blob(P2, "tools/review_stop.py")),
        ):
            if name in PINS:
                assert hashlib.sha256(data).hexdigest() == PINS[name]
            if corrupt and name == "input_guard.py":
                data += b"# changed"
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100444 << 16
            z.writestr(info, data)


def check(target):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        lab = root / "Тест A B"
        for label, rev in zip("AB", REVS):
            path = lab / label / "src/clickpilot/clicker.py"
            path.parent.mkdir(parents=True)
            path.write_bytes(blob(rev, "src/clickpilot/clicker.py"))
        revisions = lab / "REVISIONS.txt"
        revisions.write_bytes(f"A {REVS[0]}\nB {REVS[1]}\n".encode())

        def run(package, *args, error=None):
            env = {k: os.environ[k] for k in ("WINDIR", "SystemRoot") if k in os.environ}
            env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP", "USERPROFILE", "HOME"), folder))
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", package, lab, *args],
                cwd=root, env=env, text=True, capture_output=True, timeout=60,
            )
            assert not result.stderr, result.stderr
            if error:
                assert result.returncode == 2 and json.loads(result.stdout) == {
                    "status": "BLOCKED", "stage": error}
                print("BLOCKED", error)
            else:
                assert result.returncode == 0, result.stdout
                return result.stdout.splitlines()

        elapsed, summary = run(target)
        print(elapsed, summary)
        report = root / elapsed.split()[0]
        assert run(target, "--review", report) == [summary]
        assert len((report / "stop.csv").read_bytes().splitlines()) == 1001
        trace = report / "stop.csv"
        trace.write_bytes(trace.read_bytes().replace(b",release", b",action", 1))
        run(target, "--review", report, error="review")
        bad = root / "changed.pyz"
        build(bad, corrupt=True)
        run(bad, error="integrity")
        path.write_bytes(path.read_bytes() + b"# changed")
        run(target, error="integrity")
        assert list(root.glob("ClickPilot-Timing-*")) == [report]


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions")
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / "TIMING.PYZ"
        build(package)
        check(package)
        data = package.read_bytes()
        print("TIMING.PYZ", len(data), hashlib.sha256(data).hexdigest())
        if sys.argv[1:] == ["--save"]:
            with Path("TIMING.PYZ").open("xb") as output:
                output.write(data)
