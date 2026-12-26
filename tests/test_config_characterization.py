"""F04. Pin current reads, including lossy cases, without touching user data."""

from hashlib import sha256

import pytest

from clickpilot import config


@pytest.mark.parametrize(
    "raw, expected",
    [
        pytest.param(
            b'{"x":-90,"y":0,"hotkey":"F7"}',
            {"x": -90, "y": 0, "hotkey": "F7", "toggle_hotkey": "F6"},
            id="flat-legacy-key",
        ),
        pytest.param(
            b'{"x":9,"profiles":{"a":{"x":1},"b":{"x":2}},"active_profile":"b"}',
            {"active_profile": "b", "x": 2},
            id="active-wins",
        ),
        pytest.param(
            b'{"profiles":{" ":{},"a":null,"b":{"interval":7}},"active_profile":"a"}',
            {"active_profile": "b", "interval": 7},
            id="first-valid",
        ),
        pytest.param(b'{"profiles":', config.DEFAULT_CONFIG, id="truncated"),
        pytest.param(b"[]", config.DEFAULT_CONFIG, id="wrong-root"),
        pytest.param(
            b'{"schema_version":999,"x":42,"extra":1}',
            {"x": 42},
            id="future-silently-read-as-legacy",
        ),
        pytest.param(b'{"autostart":"false"}', {"autostart": True}, id="truthy-string"),
        pytest.param(b'{"active_profile":[]}', None, id="unhashable-profile"),
    ],
)
def test_profile_read(tmp_path, monkeypatch, raw, expected):
    path = tmp_path / "sample.json"
    path.write_bytes(raw)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config, "CONFIG_FILE", path)
    if expected is None:
        with pytest.raises(TypeError):
            config.load_config()
    else:
        loaded = config.load_config()
        assert expected.items() <= loaded.items()
        assert "schema_version" not in loaded and "extra" not in loaded
        profile = loaded["profiles"][loaded["active_profile"]]
        assert profile == {k: loaded[k] for k in config.DEFAULT_CONFIG}
    assert sha256(path.read_bytes()).digest() == sha256(raw).digest()
    assert list(tmp_path.iterdir()) == [path]
