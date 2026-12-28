"""Read only the six release archives' build metadata. Never import or unpack."""

import gzip
import hashlib
import io
import json
import re
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener

NAMES = ("pyautogui", "mouseinfo", "pygetwindow", "pyrect", "pyscreeze", "pytweening")
LIMIT = 8 * 1024 * 1024


def metadata(blob: bytes, digest: str) -> dict[str, str]:
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError("SHA256 mismatch")
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as compressed:
        data = compressed.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Oversized archive")
    result = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for entry in tar:
            if not re.fullmatch(
                r"[^/]+/(?:setup\.py|setup\.cfg|pyproject\.toml|[^/]+\.egg-info/requires\.txt)",
                entry.name,
            ):
                continue
            if not entry.isfile() or entry.size > 131072 or entry.name in result:
                raise ValueError("Unexpected metadata entry")
            stream = tar.extractfile(entry)
            if stream is None:
                raise ValueError("Missing metadata")
            result[entry.name] = stream.read().decode("utf-8")
    if not result:
        raise ValueError("No metadata")
    return result


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def fetch(url: str) -> bytes:
    with build_opener(NoRedirect()).open(url, timeout=25) as response:
        if response.url != url:
            raise ValueError("Redirect")
        data: bytes = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Oversized response")
    return data


def review(pin: str) -> tuple[str, dict[str, str]]:
    name, version = pin.split("==")
    if name not in NAMES or not re.fullmatch(r"[0-9.]+", version):
        raise ValueError("Unexpected pin")
    url = f"https://pypi.org/pypi/{name}/{version}/json"
    (item,) = [
        f
        for f in json.loads(fetch(url))["urls"]
        if f["packagetype"] == "sdist" and not f["yanked"]
    ]
    filename = item["filename"]
    if (
        filename.lower() != f"{name}-{version}.tar.gz"
        or not item["url"].startswith("https://files.pythonhosted.org/")
        or not item["url"].endswith("/" + filename)
    ):
        raise ValueError("Unexpected distribution")
    blob = fetch(item["url"])
    if len(blob) != item["size"]:
        raise ValueError("Unexpected size")
    digest = item["digests"]["sha256"]
    return f"{filename}\t{len(blob)}\t{digest}\t{url}", metadata(blob, digest)


if __name__ == "__main__":
    pins = (
        (Path(__file__).resolve().parents[1] / "docs/windows-ci-9.txt")
        .read_text()
        .lower()
        .splitlines()
    )
    expected = (
        (Path(__file__).resolve().parents[1] / "docs/sdist-review.tsv")
        .read_text()
        .splitlines()
    )
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(
                review,
                [next(p for p in pins if p.startswith(name + "==")) for name in NAMES],
            )
        )
    if [row for row, _ in results] != expected:
        raise ValueError("Release metadata changed")
    for row, files in results:
        print(row)
        for path, content in files.items():
            print(json.dumps([path, content]))
