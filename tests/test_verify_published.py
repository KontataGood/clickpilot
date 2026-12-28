import base64
import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools.verify_published import verify


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "unsafe path",
        "entry digest",
        "RECORD coverage",
        "WHEEL tags",
        "METADATA hash",
        "wheel hash",
    ],
)
def test_inert_wheel(tmp_path: Path, case: str) -> None:
    path = tmp_path / "fake-1.0-py3-none-any.whl"
    root = "fake-1.0.dist-info/"
    meta = b"Name: fake\nVersion: 1.0\n"
    payload = {
        "fake/__init__.py": b"raise AssertionError('never import')",
        root + "METADATA": meta,
        root + "WHEEL": b"Tag: py3-none-any\n"
        if case != "WHEEL tags"
        else b"Tag: cp311-cp311-win32\n",
    }
    if case == "unsafe path":
        payload["../escape"] = b"x"
    record = []
    for key, data in payload.items():
        digest = (
            base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        )
        record.append(f"{key},sha256={digest},{len(data)}")
    if case == "entry digest":
        record[0] = record[0].replace("sha256=", "sha256=x")
    if case == "RECORD coverage":
        record.pop()
    with ZipFile(path, "x") as archive:
        for key, data in payload.items():
            archive.writestr(key, data)
        archive.writestr(root + "RECORD", "\n".join(record + [root + "RECORD,,"]))
    row = dict(
        filename=path.name,
        python=None,
        deps=[],
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        metadata_sha256=hashlib.sha256(meta).hexdigest(),
    )
    if case == "METADATA hash":
        row["metadata_sha256"] = "0" * 64
    if case == "wheel hash":
        row["sha256"] = "0" * 64
    if case == "valid":
        assert verify(path, row, path.stat().st_size) == 4
    else:
        with pytest.raises(ValueError, match=case):
            verify(path, row, path.stat().st_size)
    assert not (tmp_path / "escape").exists()
