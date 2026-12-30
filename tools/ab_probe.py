"""ClickPilot-Ready only. Run with the lab venv's python -I -B -S."""
import ctypes
import hashlib
import inspect
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from importlib.metadata import distributions
from pathlib import Path

LAB = Path(r"C:\Lab")
MANIFEST = "c434d0d62a14b2b98dcfc76b8f47f93ea71304d5a52ba2026a88c716206e4d26"
REVISIONS = "A 76fde5f7e3715f174b3177f1a4899097de3ed7c9\nB 88ccb781380990e6329cb1a082dfa4ce479b5d24\n"
COMMON = ("src/clickpilot/__init__.py", "src/clickpilot/config.py",
          "src/clickpilot/clicker.py", "tests/test_config.py")
CORE = ("src/clickpilot/core/__init__.py", "src/clickpilot/core/schedule.py",
        "src/clickpilot/core/lifecycle.py", "tests/core/test_lifecycle.py")


def require(condition):
    if not condition:
        raise ValueError()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inventory(root):
    require(not root.is_symlink() and not root.is_junction())
    files = set()
    for parent, dirs, names in root.walk(on_error=raise_error):
        for name in dirs + names:
            p = parent / name
            info = p.lstat()
            require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            require(not p.is_symlink())
            if name in names:
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                files.add(p.relative_to(root).as_posix())
    raw = (root / "SHA256SUMS").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == MANIFEST)
    hashes = {line[66:]: line[:64] for line in raw.decode("ascii").splitlines()}
    require(len(hashes) == 111 and files == set(hashes) | {"SHA256SUMS"})
    for name, expected in hashes.items():
        require(digest(root / name) == expected)
    require((root / "REVISIONS.txt").read_bytes() == REVISIONS.encode())
    return hashes


def raise_error(error):
    raise error


def environment():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    require(__debug__ and sys.platform == "win32" and sys.version_info[:3] == (3, 12, 10))
    require(sys.maxsize == 2**63 - 1 and sys.getwindowsversion().build == 26300)
    require(not ctypes.windll.shell32.IsUserAnAdmin())
    venv = Path(os.environ["LOCALAPPDATA"]) / "ClickPilot-Venv"
    require(Path(sys.executable) == venv / "Scripts/python.exe")
    require((venv / "pyvenv.cfg").is_file())
    return venv / "Lib/site-packages"


def versions(site, hashes):
    def norm(name):
        return re.sub("[-_.]+", "-", name.lower())

    expected = {"pip": "25.0.1"}
    for name in hashes:
        if name.startswith("wheels/"):
            package, version, *_ = Path(name).name.split("-")
            expected[norm(package)] = version
    actual = [(norm(d.name), d.version) for d in distributions(path=[str(site)])]
    require(len(expected) == len(actual) == 30 and dict(actual) == expected)


def worker(label):
    import runpy
    import sys
    from pathlib import Path
    from types import ModuleType
    from unittest.mock import Mock, call

    root = Path.cwd()
    sys.path.insert(0, str(root / "src"))
    for name in ("pyautogui", "PySide6", "PySide6.QtCore"):
        sys.modules[name] = ModuleType(name)
    mouse = sys.modules["pyautogui"]
    mouse.click = Mock()
    mouse.doubleClick = Mock()
    qt = sys.modules["PySide6.QtCore"]
    qt.QObject = object
    qt.QTimer = lambda parent: Mock()
    qt.Signal = lambda *args: Mock()
    qt.Slot = lambda: lambda f: f

    from clickpilot import config
    from clickpilot.clicker import Clicker

    cases = runpy.run_path("tests/test_config.py")
    class Patch:
        setattr = staticmethod(setattr)

    for name in ("load_config_returns_defaults_when_file_missing", "load_config_handles_invalid_json",
                 "save_config_writes_json", "load_config_migrates_legacy_settings"):
        folder = root / name
        folder.mkdir()
        config.CONFIG_DIR = folder
        config.CONFIG_FILE = folder / "config.json"
        cases["test_" + name](folder, Patch())
    for name in ("save_profile_creates_profile", "activate_profile_restores_settings",
                 "delete_profile_preserves_another_profile"):
        cases["test_" + name]()
    print("config", flush=True)
    engine = Clicker()
    engine.start()
    assert not engine.is_running
    for kind in ("left", "right", "double"):
        engine.configure(-12, 31, 5, kind, "ms")
        engine.start()
        engine.start()
        tick = engine._timer.timeout.connect.call_args.args[0]
        tick()
        engine.stop()
        engine.stop()
        tick()
    assert mouse.click.call_args_list == [call(x=-12, y=31, button=k) for k in ("left", "right")]
    mouse.doubleClick.assert_called_once_with(x=-12, y=31)
    assert engine._timer.start.call_count == engine._timer.stop.call_count == 3
    mouse.doubleClick.side_effect = OSError()
    engine.start()
    tick()
    assert not engine.is_running and engine.error_occurred.emit.call_count == 2
    print("fake", flush=True)
    if label == "B":
        from clickpilot.core.schedule import PeriodicSchedule, Tick
        schedule = PeriodicSchedule(start_ns=0, interval_ms=5)
        assert schedule.poll(1) is None
        assert schedule.poll(16_000_000) == Tick(15_000_000, 2)
        assert schedule.poll(16_000_000) is None
        runpy.run_path("tests/core/test_lifecycle.py")["test_exact_transition_graph"]()
        print("core", flush=True)


def probe(root, hashes, label):
    with tempfile.TemporaryDirectory() as tmp:
        for name in COMMON + (CORE if label == "B" else ()):
            key = label + "/" + name
            data = (root / key).read_bytes()
            require(hashlib.sha256(data).hexdigest() == hashes[key])
            target = Path(tmp) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        env.update(dict.fromkeys(("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP"), tmp))
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-"], cwd=tmp, env=env,
            input=inspect.getsource(worker) + f"\nworker({label!r})\n",
            capture_output=True, timeout=30, text=True, errors="replace",
        )
        expected = ["config", "fake"] + (["core"] if label == "B" else [])
        require(result.returncode == 0 and result.stdout.splitlines() == expected)
        return expected


def main():
    report = {"probe": 1, "status": "BLOCKED"}
    try:
        report["stage"] = "environment"
        site = environment()
        report["stage"] = "manifest"
        hashes = inventory(LAB)
        report["stage"] = "versions"
        versions(site, hashes)
        for label in "AB":
            report["stage"] = label
            report[label] = probe(LAB, hashes, label)
        report.update(status="PASS", stage="done")
    except subprocess.TimeoutExpired:
        report["status"] = "TIMEOUT"
    except Exception:
        pass
    print(json.dumps(report))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
