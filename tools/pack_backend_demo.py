"""Build and check only the Phase 2 memory example from pinned Git blobs."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo

from pack_core_demo import FILES, sha

REV = "0435e3c9487b727822ac3ea46aa5e53cf3754ba4"
NAME = f"ClickPilot-Phase2-{REV[:7]}.zip"
MODULES = (
    "examples/backend_demo.py",
    *(name for name in FILES if name.startswith("src/")),
    *(f"src/clickpilot/adapters/{stem}.py" for stem in (
        "windows_display", "input_guard", "command_preview", "input_layout",
    )),
)


def package(root: Path) -> bytes:
    files = {
        name: subprocess.check_output(
            ["git", "--no-replace-objects", "cat-file", "blob", f"{REV}:{name}"],
            cwd=Path(__file__).resolve().parents[1],
        )
        for name in MODULES
    }
    files["README.txt"] = (
        f"ClickPilot Phase 2 | {REV}\n"
        "Распакуйте в новую пустую папку. В ней выполните с Python 3.12\n\n"
        "python -B -S -m examples.backend_demo\n\n"
        "Симуляция в памяти. Устройства не используются. Знак ! означает отказ.\n"
        "success — два полных шага. denied — нет аварийной регистрации.\n"
        "cancel — отмена после первого нажатия, освобождение и пропуск второго шага.\n"
        "partial — кнопка не принята, Ctrl освобождён. cleanup error — сбой отпускания,\n"
        "одна виртуальная кнопка осталась зажатой, повторный старт заблокирован.\n"
        "Строки failed ожидаемы. Успех проверки — итоговая строка PASS.\n"
    ).encode()
    files["SHA256SUMS"] = "".join(f"{sha(v)}  {k}\n" for k, v in files.items()).encode()
    path = root / NAME
    with ZipFile(path, "x") as archive:
        for name, data in files.items():
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    target = root / "Демо 2"
    with ZipFile(path) as archive:
        if archive.namelist() != list(files):
            raise ValueError("Unexpected inventory")
        archive.extractall(target)
    result = subprocess.run(
        [sys.executable, "-B", "-S", "-m", "examples.backend_demo"],
        cwd=target, capture_output=True, check=True, timeout=15, text=True,
        env={**os.environ, "PYTHONPATH": ""},
    )
    if result.stderr or not result.stdout.endswith("PASS | 5 expected outcomes | F08/F12/F13 unverified\n"):
        raise ValueError("Unexpected smoke result")
    if {p.relative_to(target).as_posix(): p.read_bytes()
            for p in target.rglob("*") if p.is_file()} != files:
        raise ValueError("Extracted files changed")
    print(result.stdout)
    return path.read_bytes()


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12")
    with TemporaryDirectory() as folder:
        data = package(Path(folder))
    with Path(NAME).open("xb") as stream:
        stream.write(data)
    print(NAME, len(data), sha(data))
