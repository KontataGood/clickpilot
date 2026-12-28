"""Trusted Windows host. No imports from the package sources or output wheels."""

import base64
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import zipfile
from email.parser import BytesParser
from pathlib import Path
from urllib.request import urlopen

IMAGE = "mcr.microsoft.com/windows/servercore@sha256:cc15688f7b59064f06dbeeb79b065a5901bd995842606fd12c9ddf0a029f80ee"
PYTHON = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
PY_HASH = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
DOC = Path(__file__).resolve().parents[1] / "docs"


def checked(url, digest, size=None):
    assert url.startswith(("https://files.pythonhosted.org/", PYTHON))
    with urlopen(url, timeout=60) as response:
        assert response.url == url
        data = response.read(16_000_000)
    assert hashlib.sha256(data).hexdigest() == digest
    assert size is None or len(data) == size
    return data


def release(url, name, digest):
    assert url.startswith("https://pypi.org/pypi/")
    with urlopen(url, timeout=40) as r:
        (item,) = [
            x for x in json.load(r)["urls"] if x["filename"] == name and not x["yanked"]
        ]
    assert item["digests"]["sha256"] == digest
    return checked(item["url"], digest, item["size"])


def prepare(folder):
    with zipfile.ZipFile(io.BytesIO(checked(PYTHON, PY_HASH))) as z:
        z.extractall(folder)
    libs = folder / "Lib/site-packages"
    (folder / "python312._pth").write_text(
        "python312.zip\n.\nLib/site-packages\nimport site\n"
    )
    for line in (DOC / "wheel-build-tools.txt").read_text().splitlines():
        if line.startswith("#"):
            continue
        pin, digest = line.split(" --hash=sha256:")
        name, version = pin.split("==")
        filename = f"{name}-{version}-py3-none-any.whl"
        data = release(f"https://pypi.org/pypi/{name}/{version}/json", filename, digest)
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            wheel.extractall(libs)
        print("verified tool", pin, digest, flush=True)


def verify(source, data, filename, name, version):
    # Compare every package module to the reviewed sdist, never import it.
    with tarfile.open(fileobj=io.BytesIO(source), mode="r:gz") as tar:
        notices = {}
        modules = {}
        for item in tar:
            path = item.name.partition("/")[2].removeprefix("src/")
            if item.isfile() and path in {"AUTHORS.txt", "LICENSE.txt"}:
                notices[path] = tar.extractfile(item).read()
            if item.isfile() and path.startswith(name + "/") and path.endswith(".py"):
                modules[path] = tar.extractfile(item).read()
    assert name + "/__init__.py" in modules
    prefix = f"{name}-{version}.dist-info/"
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        paths = wheel.namelist()
        assert len(paths) == len({p.lower() for p in paths})
        assert sum(i.file_size for i in wheel.infolist()) < 5_000_000
        for i in wheel.infolist():
            assert i.external_attr >> 28 != 10
            p = i.filename
            assert all(
                re.fullmatch(r"[a-zA-Z0-9_.-]+", s) and s not in (".", "..")
                for s in p.split("/")
            )
            if p in modules:
                continue
            assert p.lower().startswith(prefix)
            leaf = p[len(prefix) :]
            if leaf.startswith("licenses/"):
                assert wheel.read(p) == notices[leaf.removeprefix("licenses/")]
            elif leaf not in {"RECORD", "METADATA", "WHEEL", "top_level.txt"}:
                raise ValueError("Unexpected wheel path: " + p[:120])
        assert all(wheel.read(p) == b for p, b in modules.items())

        def read(leaf):
            (path,) = [p for p in paths if p.lower() == prefix + leaf.lower()]
            return wheel.read(path)

        meta = BytesParser().parsebytes(read("METADATA"))
        assert meta["Name"].lower() == name and meta["Version"] == version
        tags = BytesParser().parsebytes(read("WHEEL"))
        assert tags["Root-Is-Purelib"] == "true"
        assert set(tags.get_all("Tag")) in (
            {"py3-none-any"},
            {"py2-none-any", "py3-none-any"},
        )
        assert filename.lower() in [
            f"{name}-{version}-{t}-none-any.whl" for t in ("py3", "py2.py3")
        ]
        rows = list(csv.reader(io.StringIO(read("RECORD").decode())))
        assert sorted(row[0] for row in rows) == sorted(paths)
        for p, digest, size in rows:
            if p.endswith("/RECORD"):
                assert not digest and not size
                continue
            raw = wheel.read(p)
            expected = (
                base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
                .rstrip(b"=")
                .decode()
            )
            assert digest == "sha256=" + expected and size == str(len(raw))
        return (
            len(paths),
            meta.get_all("Requires-Dist", []),
            meta.get("Requires-Python"),
        )


def build(runtime, folder):
    # Only these two read-only directories cross the Hyper-V boundary.
    cid = "wheel-" + os.urandom(8).hex()
    cmd = [
        "docker",
        "run",
        "--name",
        cid,
        "--isolation=hyperv",
        "--network",
        "none",
        "--user",
        "ContainerUser",
        "--memory",
        "2g",
        "--cpu-count",
        "1",
        "--log-driver",
        "none",
        "-v",
        str(runtime) + r":C:\runtime:ro",
        "-v",
        str(folder) + r":C:\input:ro",
        IMAGE,
        r"C:\runtime\python.exe",
        "-I",
        r"C:\input\inside.py",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=180)
        if result.returncode:
            # Suppress untrusted build output, including workflow commands.
            if result.returncode == 125:
                print(repr(result.stderr[:450]))
            print("container status", result.returncode)
            raise RuntimeError("isolated build failed")
        filename, payload = result.stdout.strip().split(b" ", 1)
        return filename.decode("ascii"), base64.b64decode(payload, validate=True)
    finally:
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=True)


def main():
    if not __debug__ or os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Requires Windows CI with assertions")
    subprocess.run(["docker", "pull", IMAGE], check=True)
    with tempfile.TemporaryDirectory() as root:
        runtime = Path(root) / "runtime"
        prepare(runtime)
        for line in (DOC / "sdist-review.tsv").read_text().splitlines():
            filename, size, digest, url = line.split("\t")
            name, version = filename.lower().removesuffix(".tar.gz").split("-")
            source = release(url, filename, digest)
            assert len(source) == int(size)
            print("verified input", filename, digest, flush=True)
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder / filename).write_bytes(source)
                (folder / "inside.py").write_bytes(
                    Path(__file__).with_name("wheel_inside.py").read_bytes()
                )
                result = build(runtime, folder)
                assert result == build(runtime, folder)
                label, data = result
                count, deps, requires = verify(source, data, label, name, version)
                print(
                    "identical pair",
                    label,
                    len(data),
                    hashlib.sha256(data).hexdigest(),
                    count,
                    flush=True,
                )
                print("metadata", json.dumps([deps, requires]), flush=True)


if __name__ == "__main__":
    main()
