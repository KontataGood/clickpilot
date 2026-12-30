"""Developer check. Use a disposable extracted, authenticated Lab copy."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import ab_probe as runner


def check(root):
    hashes = runner.inventory(root)
    with tempfile.TemporaryDirectory() as temp:
        site = Path(temp)
        for wheel in (root / "wheels").glob("*.whl"):
            with zipfile.ZipFile(wheel) as z:
                name, = [n for n in z.namelist() if n.count("/") == 1 and n.endswith(".dist-info/METADATA")]
                assert len(name.split("/")) == 2 and ".." not in name and "\\" not in name
                path = site / name
                path.parent.mkdir()
                path.write_bytes(z.read(name))
        pip = site / "pip-25.0.1.dist-info"
        pip.mkdir()
        meta = pip / "METADATA"
        meta.write_text("Name: pip\nVersion: 25.0.1\n")
        with patch.object(runner, "LAB", root), patch.object(runner, "environment", return_value=site):
            def expect(stage, status):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    code = runner.main()
                report = json.loads(buf.getvalue())
                assert (report["stage"], report["status"], code) == (stage, status, int(status != "PASS"))
                assert str(root) not in buf.getvalue() and str(site) not in buf.getvalue()
                print(buf.getvalue().strip())

            expect("done", "PASS")
            with patch.object(runner, "MANIFEST", "0" * 64):
                expect("manifest", "BLOCKED")
            meta.write_text("Name: pip\nVersion: 0\n")
            expect("versions", "BLOCKED")
            with patch.object(runner, "inventory", return_value=hashes), patch.object(runner, "versions"):
                with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("private", 30)) as run:
                    expect("A", "TIMEOUT")
                    assert run.call_count == 1 and not Path(run.call_args.kwargs["cwd"]).exists()
                with patch.dict(hashes, {"A/src/clickpilot/config.py": "0" * 64}):
                    expect("A", "BLOCKED")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    check(Path(sys.argv[1]))
