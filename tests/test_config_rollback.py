"""Rehearse rollback on synthetic copies without touching a real profile."""

import json
from hashlib import sha256
from pathlib import Path
from shutil import copyfile

import pytest

from clickpilot import config


@pytest.mark.parametrize("flat", [True, False], ids=["legacy", "profiles"])
def test_rollback_reopens_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flat: bool
) -> None:
    settings = {"x": -27, "y": 4, "interval": 7, "toggle_hotkey": "F9"}
    source = tmp_path / "old" / "config.json"
    source.parent.mkdir()
    data = (
        settings
        if flat
        else {
            "active_profile": "Два",
            "profiles": {"Один": {"interval": 2}, "Два": settings},
        }
    )
    source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    digest = sha256(source.read_bytes()).digest()
    staged = tmp_path / "candidate" / "config.json"
    staged.parent.mkdir()
    copyfile(source, staged)

    def select(path: Path) -> None:
        monkeypatch.setattr(config, "CONFIG_DIR", path.parent)
        monkeypatch.setattr(config, "CONFIG_FILE", path)

    select(source)
    before = config.load_config()
    assert settings.items() <= before.items()
    select(staged)
    candidate = config.load_config()
    candidate["interval"] = 42
    config.save_config(config.save_profile(candidate, candidate["active_profile"]))
    assert config.load_config()["interval"] == 42
    assert sha256(source.read_bytes()).digest() == digest

    # Simulate a failed write in the candidate directory, then switch back.
    staged.write_bytes(b'{"profiles":')
    assert config.load_config()["x"] is None
    select(source)
    restored = config.load_config()
    assert restored == before
    assert restored["autostart"] is False
    assert len(restored["profiles"]) == (1 if flat else 2)
    assert sha256(source.read_bytes()).digest() == digest
    assert list(source.parent.iterdir()) == [source]
