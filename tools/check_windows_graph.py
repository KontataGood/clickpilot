"""Offline metadata check for the fixed Windows lab profile. Never load wheels."""

import json
import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parents[1]
ENV = {
    "implementation_name": "cpython",
    "implementation_version": "3.12.10",
    "os_name": "nt",
    "platform_machine": "AMD64",
    "platform_python_implementation": "CPython",
    "platform_system": "Windows",
    "sys_platform": "win32",
    "python_full_version": "3.12.10",
    "python_version": "3.12",
    "extra": "",
}
TAGS = set(cpython_tags((3, 12), abis=["cp312"], platforms=["win_amd64"]))
TAGS.update(compatible_tags((3, 12), interpreter="cp312", platforms=["win_amd64"]))


def check(rows, pins, roots):
    graph = {}
    for row in rows:
        key, version, _, tags = parse_wheel_filename(row["filename"])
        if key in graph or str(version) != pins.get(key):
            raise ValueError(f"Duplicate or unpinned: {key}")
        if not tags & TAGS or not SpecifierSet(row["python"] or "").contains(
            ENV["python_full_version"]
        ):
            raise ValueError(f"Target mismatch: {key}")
        for digest in [row["sha256"]] + (
            [] if row["metadata_sha256"] is None else [row["metadata_sha256"]]
        ):
            if not re.fullmatch("[a-f0-9]{64}", digest):
                raise ValueError(f"Bad digest: {key}")
        graph[key] = set()
        for spec in row["deps"]:
            dep = Requirement(spec)
            if dep.marker:
                if re.search(r"platform_(version|release)", str(dep.marker)):
                    raise ValueError("Guest build unresolved")
                if not dep.marker.evaluate(ENV):
                    continue
            target = canonicalize_name(dep.name)
            if (
                dep.url
                or dep.extras
                or target not in pins
                or not dep.specifier.contains(pins[target])
            ):
                raise ValueError(f"{key} requires {spec}")
            graph[key].add(target)
    if set(graph) != set(pins):
        raise ValueError("Missing inventory entries")
    seen = set()
    pending = list(roots)
    while pending:
        key = pending.pop()
        if key not in seen:
            seen.add(key)
            pending.extend(graph[key])
    return {key: graph[key] for key in sorted(seen)}


def main():
    docs = ROOT / "docs"
    rows = [
        json.loads(line)
        for line in (docs / "windows-graph.jsonl").read_text().splitlines()
    ]
    baseline = (docs / "windows-ci-9.txt").read_text().splitlines()
    pins = {
        canonicalize_name(k): v
        for k, v in (p.split("==") for p in baseline if "==" in p)
    }
    pins.update(psutil="7.2.2", colorama="0.4.6", packaging="25.0")
    report = (docs / "wheel-results.md").read_text(encoding="utf-8")
    built = {
        line.split("-", 1)[0].lower()
        for line in (docs / "sdist-review.tsv").read_text().splitlines()
    }
    for row in rows:
        key = parse_wheel_filename(row["filename"])[0]
        if key in built:
            if row["metadata_sha256"] is not None or not any(
                row["filename"] in line and row["sha256"] in line
                for line in report.splitlines()
            ):
                raise ValueError("Build report mismatch")
        elif row["metadata_sha256"] is None:
            raise ValueError("Missing PyPI metadata hash")
    runtime = {
        canonicalize_name(p)
        for p in (ROOT / "requirements.txt").read_text().splitlines()
        if p
    }
    dev = (ROOT / "requirements-dev.txt").read_text().strip().splitlines()
    if dev[0] != "-r requirements.txt":
        raise ValueError("Unexpected lab roots")
    lab = runtime | {canonicalize_name(p) for p in dev[1:]} | {"psutil"}
    graph = check(rows, pins, lab)
    if set(graph) != set(pins):
        raise ValueError("Unreachable wheel")
    print(
        "runtime",
        len(check(rows, pins, runtime)),
        "lab",
        len(graph),
        "edges",
        sum(map(len, graph.values())),
    )
    for key, targets in graph.items():
        if targets:
            print(key, "->", *sorted(targets))


if __name__ == "__main__":
    main()
