import hashlib
import io
import tarfile

import pytest

from tools import sdist_review as audit


def sample(link: bool = False) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for path in ("fake/setup.py", "fake/src/__init__.py"):
            entry = tarfile.TarInfo(path)
            data = b"raise AssertionError('never execute')"
            if link:
                entry.type = tarfile.SYMTYPE
                entry.linkname = "elsewhere"
            else:
                entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return buf.getvalue()


def test_only_build_text() -> None:
    blob = sample()
    assert audit.metadata(blob, hashlib.sha256(blob).hexdigest()) == {
        "fake/setup.py": "raise AssertionError('never execute')"
    }


def test_digest_before_parsing() -> None:
    with pytest.raises(ValueError, match="SHA256"):
        audit.metadata(b"not gzip", "0" * 64)


def test_link_rejected() -> None:
    blob = sample(True)
    with pytest.raises(ValueError, match="entry"):
        audit.metadata(blob, hashlib.sha256(blob).hexdigest())


def test_unexpected_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit, "fetch", lambda _: pytest.fail("unexpected request"))
    with pytest.raises(ValueError, match="pin"):
        audit.review("other==1.0")
