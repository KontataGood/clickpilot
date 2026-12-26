"""Keep the settings and shortcut modules importable without desktop libraries."""

import ast
from pathlib import Path

import pytest


def desktop_imports(source: str) -> set[str]:
    blocked = {"PySide6", "pyautogui", "pynput", "winreg", "win32api"}
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names & blocked


@pytest.mark.parametrize("module", ["config", "hotkeys"])
def test_no_direct_desktop_imports(module: str) -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "clickpilot"
    assert not desktop_imports((root / f"{module}.py").read_text(encoding="utf-8"))


def test_boundary_detects_nested_and_aliased_imports() -> None:
    source = "def load():\n    import pynput as p\n    from PySide6.QtCore import Qt"
    assert desktop_imports(source) == {"pynput", "PySide6"}
