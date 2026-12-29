"""Compare a private replay ZIP to the Windows results without extraction."""

import csv
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

DOC = Path(__file__).resolve().parents[1] / "docs"


def verify(path: Path) -> None:
    manifest = (DOC / "replayed-wheels.tsv").read_bytes()
    records = list(csv.DictReader(manifest.decode().splitlines(), delimiter="\t"))
    references = {}
    for line in (DOC / "windows-graph.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["metadata_sha256"] is None:
            references[row["filename"]] = row["sha256"]
    if len(records) != 6 or len(references) != 6:
        raise ValueError("Expected six builds")
    with ZipFile(path) as archive:
        expected = ["manifest.tsv", *("wheels/" + name for name in references)]
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("Unexpected archive contents")
        if (
            archive.getinfo("manifest.tsv").file_size != len(manifest)
            or archive.read("manifest.tsv") != manifest
        ):
            raise ValueError("Unexpected manifest")
        for entry in records:
            name = entry["filename"]
            member = archive.getinfo("wheels/" + name)
            if member.file_size != int(entry["bytes"]) or member.external_attr >> 28 == 10:
                raise ValueError("Invalid wheel entry")
            with archive.open(member) as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != references.pop(name) or digest != entry["sha256"]:
                raise ValueError(f"Windows digest mismatch for {name}")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
    print("6/6 Windows SHA-256 matches")
