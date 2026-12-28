import hashlib
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from tools import offline_kit as kit


def fake_tree(sha: str, name: str = "clickpilot.spec") -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", pax_headers={"comment": sha}) as tar:
        tar.addfile(tarfile.TarInfo(name))
    return data.getvalue()


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.setattr(kit, "sources", fake_tree)
    folder = tmp_path / "files"
    folder.mkdir()
    lock = tmp_path / "approved.txt"
    lines = []
    for name in [kit.PYTHON, "PowerShell-7.5.0-win-x64.msi", "fake-1-py3-none-any.whl"]:
        payload = b"synthetic"
        (folder / name).write_bytes(payload)
        lines.append(f"{hashlib.sha256(payload).hexdigest()}  {name}")
    lock.write_text("\n".join(lines), encoding="ascii")
    return folder, lock


def test_repeatable(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    out = tmp_path / "one.zip"
    digest = kit.pack(*inputs, out)
    assert digest == hashlib.sha256(out.read_bytes()).hexdigest()
    assert digest == kit.pack(*inputs, tmp_path / "two.zip")
    with pytest.raises(FileExistsError):
        kit.pack(*inputs, out)
    with zipfile.ZipFile(out) as archive:
        names = archive.namelist()
        assert len(names) == 7
        assert all(str(tmp_path) not in n for n in names)
        assert archive.read("SHA256SUMS").decode().splitlines() == [
            f"{hashlib.sha256(archive.read(n)).hexdigest()}  {n}" for n in names[:-1]
        ]
        for label, sha in kit.REVISIONS.items():
            assert f"{label} {sha}" in archive.read("REVISIONS.txt").decode()


@pytest.mark.parametrize(
    "problem",
    ["extra", "tamper", "missing", "duplicate", "path", "revision", "traversal"],
)
def test_refuse(
    inputs: tuple[Path, Path],
    tmp_path: Path,
    problem: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder, lock = inputs
    if problem == "extra":
        (folder / ".env").write_text("fake")
    elif problem == "tamper":
        (folder / kit.PYTHON).write_bytes(b"changed")
    elif problem == "missing":
        (folder / kit.PYTHON).unlink()
    elif problem == "duplicate":
        lock.write_text(lock.read_text() + "\n" + lock.read_text())
    elif problem == "path":
        lock.write_text(lock.read_text().replace(kit.PYTHON, "../" + kit.PYTHON))
    elif problem == "revision":
        monkeypatch.setattr(kit, "sources", lambda _: fake_tree("wrong"))
    else:
        monkeypatch.setattr(kit, "sources", lambda sha: fake_tree(sha, "../outside"))
    out = tmp_path / "no.zip"
    with pytest.raises(ValueError):
        kit.pack(folder, lock, out)
    assert not out.exists()
