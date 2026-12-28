"""Entrypoint for the isolated, disposable Hyper-V container only."""

import base64
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    if (
        sys.executable.lower() != r"c:\runtime\python.exe"
        or Path.cwd().drive.lower() != "c:"
    ):
        raise SystemExit(10)
    if any(k.startswith(("GITHUB_", "ACTIONS_")) or "TOKEN" in k for k in os.environ):
        raise SystemExit(11)
    os.environ.update(
        SOURCE_DATE_EPOCH="1704067200",
        PYTHONHASHSEED="0",
        PYTHONUTF8="1",
        PIP_CONFIG_FILE=os.devnull,
    )
    (source,) = Path(__file__).parent.glob("*.tar.gz")
    with tempfile.TemporaryDirectory() as work:
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "wheel",
                "--no-index",
                "--no-deps",
                "--no-build-isolation",
                "--no-cache-dir",
                "--wheel-dir",
                work,
                str(source),
            ],
            cwd=work,
            capture_output=True,
            timeout=100,
        )
        if run.returncode:
            markers = [
                b"No module named",
                b"BackendUnavailable",
                b"PermissionError",
                b"UnicodeDecodeError",
                b"FileNotFoundError",
                b"cannot import name",
                b"ModuleNotFoundError",
            ]
            raise SystemExit(
                next((20 + i for i, m in enumerate(markers) if m in run.stderr), 29)
            )
        (wheel,) = Path(work).glob("*.whl")
        if wheel.stat().st_size > 1_000_000:
            raise SystemExit(30)
        sys.stdout.buffer.write(
            wheel.name.encode() + b" " + base64.b64encode(wheel.read_bytes())
        )


if __name__ == "__main__":
    main()
