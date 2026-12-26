from pathlib import Path

import pytest

from tools import probe_rollback as probe


@pytest.mark.parametrize("mutate", [False, True])
def test_rollback_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutate: bool
) -> None:
    calls: list[str] = []

    def fake(command: list[str], home: Path, cwd: Path) -> int:
        calls.extend(command)
        if mutate and home.name == "copy":
            (home / probe.CONFIG).write_bytes(b"{}")
        return 1

    monkeypatch.setattr(probe, "launch", fake)
    args = (tmp_path, Path("old"), Path("new"), False)
    if mutate:
        with pytest.raises(RuntimeError, match="mutation"):
            probe.rollback(*args)
        return
    result = probe.rollback(*args)
    assert calls == ["old", "new", "new", "old"]
    assert result["before"] == result["restored"] == result["sha256"] == result["copy"]
    assert result["broken"] != result["sha256"]
