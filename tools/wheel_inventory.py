"""Read PyPI release metadata only. No pip, wheel execution or source builds."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

TARGET = (3, 12)
TAGS = list(cpython_tags(TARGET, abis=["cp312"], platforms=["win_amd64"]))
TAGS.extend(compatible_tags(TARGET, interpreter="cp312", platforms=["win_amd64"]))


def release(pin: str) -> str:
    name, version = pin.split("==")
    key = canonicalize_name(name, validate=True)
    url = f"https://pypi.org/pypi/{key}/{Version(version)}/json"
    with urlopen(url, timeout=20) as response:
        if response.url != url:
            raise ValueError("Unexpected redirect")
        files = json.load(response)["urls"]
    choices = []
    for file in files:
        if file["packagetype"] != "bdist_wheel" or file["yanked"]:
            continue
        if not SpecifierSet(file["requires_python"] or "").contains("3.12.10"):
            continue
        filename = file["filename"]
        dist, ver, _, tags = parse_wheel_filename(filename)
        if dist != key or ver != Version(version):
            raise ValueError("Unexpected wheel identity")
        if tags.intersection(TAGS):
            digest = file["digests"]["sha256"]
            if len(digest) != 64 or len(bytes.fromhex(digest)) != 32:
                raise ValueError("Invalid SHA-256")
            choices.append(
                (
                    min(TAGS.index(t) for t in tags if t in TAGS),
                    filename,
                    digest,
                    file["size"],
                )
            )
    if not choices:
        reason = (
            "NO_WHEEL"
            if not any(f["packagetype"] == "bdist_wheel" for f in files)
            else "NO_MATCH"
        )
        return f"{pin}\t{reason}\t-\t-\t{url}"
    _, filename, digest, size = min(choices)
    return f"{pin}\t{filename}\t{digest}\t{size}\t{url}"


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    pins = [
        p
        for p in (root / "docs/windows-ci-9.txt").read_text().splitlines()
        if "==" in p
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(release, [*pins, "psutil==7.2.2"]))
    header = "pin\twheel_or_status\tsha256\tbytes\tpypi_release"
    sys.stdout.buffer.write(("\n".join([header, *rows, ""])).encode("utf-8"))
