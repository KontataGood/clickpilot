"""Pack reviewed Windows inputs, never download, install or extract them."""

import argparse
import hashlib
import io
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

REVISIONS = {
    "A": "76fde5f7e3715f174b3177f1a4899097de3ed7c9",
    "B": "88ccb781380990e6329cb1a082dfa4ce479b5d24",
}
PATHS = (
    "assets",
    "hooks",
    "src",
    "tests",
    "tools",
    "clickpilot.spec",
    "run_clickpilot.py",
    "requirements.txt",
    "requirements-dev.txt",
    "docs/windows-ci-9.txt",
)
PYTHON = "python-3.12.10-amd64.exe"


def sources(sha: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "archive", "--format=tar", sha, "--", *PATHS],
        cwd=Path(__file__).resolve().parents[1],
    )


def reviewed(folder: Path, lock: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for line in lock.read_text(encoding="ascii").splitlines():
        digest, _, name = line.partition("  ")
        if (
            not re.fullmatch("[0-9a-f]{64}", digest)
            or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+!\-]*", name)
            or Path(name).is_reserved()
            or name.lower() in {n.lower() for n in files}
        ):
            raise ValueError("Invalid or duplicate lock entry")
        if (
            name != PYTHON
            and not re.fullmatch(r"PowerShell-7\.\d+\.\d+-win-x64\.msi", name)
            and not re.fullmatch(
                r"[\w.]+-[\w.+!]+-(?:[\w.]+-){2,3}(?:any|win_amd64)\.whl", name
            )
        ):
            raise ValueError("Unexpected payload type")
        files[name] = digest
    names = {p.name for p in folder.iterdir()}
    if (
        folder.is_symlink()
        or folder.is_junction()
        or PYTHON not in names
        or sum(n.endswith(".msi") for n in names) != 1
        or not any(n.endswith(".whl") for n in names)
        or names != files.keys()
    ):
        raise ValueError("Incomplete or extra inputs")
    return files


def pack(folder: Path, lock: Path, output: Path) -> str:
    inputs = reviewed(folder, lock)
    hashes: dict[str, str] = {}
    with tempfile.TemporaryFile() as staging:
        with zipfile.ZipFile(staging, "w") as archive:

            def add(name: str, data: bytes, expected: str | None = None) -> None:
                digest = hashlib.sha256(data).hexdigest()
                if expected is not None and digest != expected:
                    raise ValueError("Unapproved digest")
                if (
                    not re.fullmatch(r"[A-Za-z0-9_./+!-]+", name)
                    or name.lower() in hashes
                ):
                    raise ValueError("Invalid archive entry")
                hashes[name.lower()] = digest
                archive.writestr(zipfile.ZipInfo(name), data)

            for label, sha in REVISIONS.items():
                with tarfile.open(fileobj=io.BytesIO(sources(sha))) as tree:
                    if (tree.pax_headers or {}).get("comment") != sha:
                        raise ValueError("Unexpected source revision")
                    for entry in tree:
                        if entry.isdir():
                            continue
                        if not entry.isfile() or any(
                            p in ("", ".", "..") for p in entry.name.split("/")
                        ):
                            raise ValueError("Unsafe source")
                        stream = tree.extractfile(entry)
                        if stream is None:
                            raise ValueError("Missing source")
                        add(f"{label}/{entry.name}", stream.read())
                if f"{label.lower()}/clickpilot.spec" not in hashes:
                    raise ValueError("Incomplete source")
            for name in sorted(inputs):
                path = folder / name
                if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
                    raise ValueError("Expected independent regular file")
                prefix = "wheels" if name.endswith(".whl") else "installers"
                add(f"{prefix}/{name}", path.read_bytes(), inputs[name])
            add(
                "REVISIONS.txt",
                "".join(f"{k} {v}\n" for k, v in REVISIONS.items()).encode(),
            )
            manifest = "".join(
                f"{hashes[n.lower()]}  {n}\n" for n in archive.namelist()
            )
            add("SHA256SUMS", manifest.encode("ascii"))
        staging.seek(0)
        with output.open("xb") as target:
            shutil.copyfileobj(staging, target)
    with output.open("rb") as raw:
        return hashlib.file_digest(raw, "sha256").hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("folder", "lock", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(pack(args.folder, args.lock, args.output))
