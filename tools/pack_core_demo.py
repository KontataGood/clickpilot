"""Build the pinned, source-only example and test its extracted entry point."""
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REV = "7beacf862f844f7979f779cbdf963fb403460079"
FILES = (
    "examples/core_demo.py",
    "src/clickpilot/__init__.py",
    *(f"src/clickpilot/core/{name}.py" for name in (
        "__init__", "actions", "arbiter", "execution", "lifecycle",
        "playback", "registry", "schedule",
    )),
)
NAME = f"ClickPilot-Core-Demo-{REV[:7]}.zip"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build() -> bytes:
    files = {
        path: subprocess.check_output(
            ["git", "--no-replace-objects", "cat-file", "blob", f"{REV}:{path}"],
            cwd=Path(__file__).resolve().parents[1],
        )
        for path in FILES
    }
    files["README.txt"] = (
        f"ClickPilot Automation Core | Demo only | {REV}\n\n"
        "Python 3.12. Распакуйте ZIP в пустую папку. Из неё выполните\n\n"
        "python -B -S -m examples.core_demo\n\n"
        "Сначала изменение интервала после оценки отклоняется без действий.\n"
        "Полный прогон записывает A B C. После отмены остаются A B.\n"
        "Время виртуальное. Метки хранятся в памяти. Устройства не используются.\n"
        "В архиве только пример ядра. Графического приложения и установщика нет.\n"
    ).encode("utf-8")
    files["SHA256SUMS"] = "".join(
        f"{sha(data)}  {name}\n" for name, data in files.items()
    ).encode("ascii")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def smoke(data: bytes) -> None:
    with tempfile.TemporaryDirectory(prefix="Core demo ") as folder:
        root = Path(folder)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.namelist() != [*FILES, "README.txt", "SHA256SUMS"]:
                raise ValueError("Unexpected archive inventory")
            archive.extractall(root)
        manifest = "".join(
            f"{sha((root / name).read_bytes())}  {name}\n"
            for name in (*FILES, "README.txt")
        )
        if (root / "SHA256SUMS").read_bytes() != manifest.encode("ascii"):
            raise ValueError("Manifest mismatch")
        result = subprocess.run(
            [sys.executable, "-B", "-S", "-m", "examples.core_demo"],
            cwd=root, env={**os.environ, "PYTHONPATH": ""},
            timeout=15, capture_output=True, check=True, text=True,
        )
        summaries = [s for s in result.stdout.splitlines() if s.startswith(("REFUSED", "recorded="))]
        if result.stderr or summaries != [
            "REFUSED | interval_ms=10 | bindings=0 actions=0",
            "recorded=3/3 errors=0 skipped_ticks=1 budget_left=0 duration_ms=200",
            "recorded=2/3 errors=0 skipped_ticks=1 budget_left=1 duration_ms=175",
        ]:
            raise ValueError("Unexpected demo output")
        print(*summaries, sep="\n")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12")
    payload = build()
    smoke(payload)
    with Path(NAME).open("xb") as output:
        output.write(payload)
    print(NAME, len(payload), sha(payload))
