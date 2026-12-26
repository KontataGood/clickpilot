"""Exercise the launcher without importing Qt, input libraries or user settings."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("external", [False, True], ids=["project", "other-cwd"])
def test_source_launcher_without_pythonpath(tmp_path: Path, external: bool) -> None:
    project = tmp_path / "ClickPilot source"
    package = project / "src" / "clickpilot"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "main.py").write_text(
        "def main():\n    print('isolated entry')\n", encoding="utf-8"
    )
    launcher = "run_clickpilot.py"
    shutil.copyfile(Path(__file__).resolve().parents[1] / launcher, project / launcher)
    # Ignore inherited PYTHONPATH and site packages, as in a clean checkout.
    result = subprocess.run(
        [sys.executable, "-E", "-S", str(project / launcher) if external else launcher],
        cwd=tmp_path if external else project,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["isolated entry"]


def test_frozen_launcher_leaves_import_path_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    import runpy
    from types import SimpleNamespace
    from unittest.mock import Mock

    start = Mock()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setitem(sys.modules, "clickpilot.main", SimpleNamespace(main=start))
    before = sys.path.copy()
    launcher = Path(__file__).resolve().parents[1] / "run_clickpilot.py"
    runpy.run_path(str(launcher), run_name="__main__")
    start.assert_called_once_with()
    assert sys.path == before
