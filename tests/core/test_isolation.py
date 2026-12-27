"""Keep the initial pure slice deliberately small. Review new imports explicitly."""

import ast
from pathlib import Path


def test_only_local_and_value_imports() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "clickpilot" / "core"
    allowed = {"collections.abc", "dataclasses", "enum"}
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(name.name in allowed for name in node.names), path
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    assert node.level == 1 and node.module in {
                        "actions",
                        "lifecycle",
                        "schedule",
                        "registry",
                    }, path
                else:
                    assert node.module in allowed, path
