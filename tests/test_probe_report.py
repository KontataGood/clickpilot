"""Synthetic stdin only. No guest imports, no pytest plugins."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
A = ["config", "fake"]
B = ["config", "fake", "core"]
PASS = dict(probe=1, status="PASS", stage="done", A=A, B=B)


class Review(unittest.TestCase):
    def check(self, data, result, code, source="invalid", stage="none", completed=()):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(TOOLS / "review_probe.py")],
            input=raw, capture_output=True, timeout=5,
        )
        self.assertEqual(proc.returncode, code)
        self.assertEqual(proc.stderr, b"")
        self.assertEqual(len(proc.stdout.splitlines()), 1)
        self.assertEqual(json.loads(proc.stdout), {
            "review": result, "source_status": source, "stage": stage,
            "reported_complete": list(completed), "guest_execution": "UNVERIFIED",
        })

    def test_published_schema_reference(self):
        source = (TOOLS / "ab_probe.py").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(source).hexdigest(),
                         "9510b93c6de4ccddf09c697291b406215f90ebee1997b393ebd0730d23fbcb18")

    def test_fabricated_pass_still_unverified(self):
        self.check(json.dumps(PASS).encode() + b"\r\n", "PASS", 0, "PASS", "done", "AB")

    def test_stop_points(self):
        for stage in ("environment", "manifest", "versions", "A", "B"):
            for status in ("BLOCKED", "TIMEOUT"):
                obj = dict(probe=1, stage=stage, status=status)
                if stage == "B":
                    obj["A"] = A
                if status == "TIMEOUT" and stage not in ("A", "B"):
                    self.check(obj, "FAIL", 2)
                else:
                    self.check(obj, "BLOCKED", 1, status, stage, "A" if stage == "B" else "")

    def test_no_result(self):
        self.check(b"", "UNVERIFIED", 3, "missing")

    def test_invalid_and_private_input(self):
        raw = json.dumps(PASS).encode()
        for data in (
            b" " * 1025 + raw, raw[:-1], raw + b"\n" + raw, b"\xff", b"[" * 1025, [], None,
            b'{"probe":0,' + raw[1:], dict(PASS, probe=True), dict(PASS, probe=1.0),
            dict(PASS, probe=2), dict(PASS, status="FAIL"), dict(PASS, stage="B"),
            dict(PASS, B=A), dict(PASS, A=B), dict(PASS, A=A[::-1]),
            dict(PASS, sha256="0" * 64), dict(PASS, host="private"),
            dict(probe=1, stage="done", status="PASS", A=A),
            dict(probe=1, stage="B", status="BLOCKED"),
            dict(probe=1, stage="A", status="TIMEOUT", A=A),
        ):
            with self.subTest(kind=type(data)):
                self.check(data, "FAIL", 2)


if __name__ == "__main__":
    unittest.main()
