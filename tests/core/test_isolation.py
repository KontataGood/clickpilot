"""Static import direction for the reviewed pure slice."""

import ast
from pathlib import Path


def test_only_local_and_value_imports() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "clickpilot" / "core"
    domain = {"actions", "schedule", "lifecycle"}
    application = {"registry", "execution", "playback", "arbiter"}
    for path in root.rglob("*.py"):
        assert path.stem in domain | application | {"__init__"}
        allowed = {"dataclasses", "enum"}
        local = domain
        if path.stem in application:
            allowed |= {"collections", "collections.abc"}
            local = domain | application
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(name.name in allowed for name in node.names), path
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.level == 1 and node.module in local, path
                else:
                    assert node.module in allowed, path
