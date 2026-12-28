"""Offline verification only. Read ZIP entries without installing or extracting."""

import argparse
import base64
import csv
import hashlib
import io
import json
import re
import zipfile
from email.parser import BytesParser
from pathlib import Path

from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

DOC = Path(__file__).resolve().parents[1] / "docs"
TAGS = set(cpython_tags((3, 12), abis=["cp312"], platforms=["win_amd64"]))
TAGS.update(compatible_tags((3, 12), interpreter="cp312", platforms=["win_amd64"]))


def require(ok, what):
    if not ok:
        raise ValueError(what)


def verify(path, row, size):
    require(
        path.name == row["filename"]
        and not path.is_symlink()
        and path.stat().st_size == size,
        "name/size",
    )
    name, version, _, tags = parse_wheel_filename(path.name)
    require(tags & TAGS, "target")
    with path.open("rb") as raw:
        require(
            hashlib.file_digest(raw, "sha256").hexdigest() == row["sha256"],
            "wheel hash",
        )
    with zipfile.ZipFile(path) as wheel:
        files = wheel.infolist()
        require(sum(i.file_size for i in files) < 2**31, "expanded size")
        require(len(files) == len({p.filename.casefold() for p in files}), "duplicates")
        for i in files:
            parts = i.filename.removesuffix("/").split("/")
            require(
                i.external_attr >> 28 != 10
                and not any(
                    s in ("", ".", "..") or re.search(r"[\\:\x00-\x1f]", s)
                    for s in parts
                ),
                "unsafe path",
            )
        names = {i.filename for i in files if not i.is_dir()}
        (record,) = [
            p for p in names if p.endswith(".dist-info/RECORD") and p.count("/") == 1
        ]
        prefix = record.removesuffix("RECORD")
        require(
            prefix.lower() == f"{path.name.split('-')[0]}-{version}.dist-info/".lower(),
            "dist-info",
        )
        raw_meta = wheel.read(prefix + "METADATA")
        require(
            hashlib.sha256(raw_meta).hexdigest() == row["metadata_sha256"],
            "METADATA hash",
        )
        meta = BytesParser().parsebytes(raw_meta)
        require(
            canonicalize_name(meta["Name"]) == name
            and Version(meta["Version"]) == version,
            "identity",
        )
        require(
            meta["Requires-Python"] == row["python"]
            and SpecifierSet(row["python"] or "").contains("3.12.10"),
            "Python",
        )
        require(meta.get_all("Requires-Dist", []) == row["deps"], "dependencies")
        info = BytesParser().parsebytes(wheel.read(prefix + "WHEEL"))
        require(
            set().union(*(parse_tag(t) for t in info.get_all("Tag", []))) == tags,
            "WHEEL tags",
        )
        rows = list(csv.reader(io.StringIO(wheel.read(record).decode("utf-8"))))
        require(sorted(r[0] for r in rows) == sorted(names), "RECORD coverage")
        for p, digest, length in rows:
            if p == record:
                require(not digest and not length, "RECORD self")
                continue
            require(str(wheel.getinfo(p).file_size) == length, "entry size")
            algorithm, expected = digest.split("=", 1)
            require(algorithm in {"sha256", "sha384", "sha512"}, "digest type")
            with wheel.open(p) as entry:
                actual = hashlib.file_digest(entry, algorithm).digest()
            require(
                base64.urlsafe_b64encode(actual).rstrip(b"=").decode() == expected,
                "entry digest",
            )
        return len(rows)


def main(folder):
    inventory = [
        json.loads(line)
        for line in (DOC / "windows-graph.jsonl").read_text().splitlines()
    ]
    selected = {r["filename"]: r for r in inventory if r["metadata_sha256"]}
    manifest = list(
        csv.DictReader(
            (DOC / "published-wheels.tsv").read_text().splitlines(), delimiter="\t"
        )
    )
    require(
        len(manifest) == len(selected) == 23
        and set(selected) == {r["filename"] for r in manifest},
        "inventory",
    )
    require({p.name for p in folder.iterdir()} == set(selected), "directory contents")
    for r in manifest:
        name = r["filename"]
        require(r["sha256"] == selected[name]["sha256"], "manifest hash")
        count = verify(folder / name, selected[name], int(r["bytes"]))
        require(count == int(r["entries"]), "entry count")
    print("Verified 23 published wheels. Six local builds excluded.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    main(parser.parse_args().folder)
