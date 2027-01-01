"""Synthetic traces only. No measurement of real stop latency."""

import json
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "review_stop.py"


def fixture():
    rows = ["load,trial,seq,ns,event"]
    for mode, offset in (("idle", 0), ("busy", 5)):
        for trial in range(1, 101):
            t = (trial + offset) * 1_000_000
            for seq, (ns, event) in enumerate((
                (0, "stop_requested"), (t, "action"), (t, "gate_closed"),
                (t, "release"), (t + 23, "cleanup_done"),
            ), 1):
                rows.append(f"{mode},{trial},{seq},{ns},{event}")
    return rows


def run(rows):
    result = subprocess.run([sys.executable, "-I", "-B", "-S", str(SCRIPT)],
                            input="\r\n".join(rows).encode(), capture_output=True, timeout=10)
    assert not result.stderr
    return result.returncode, json.loads(result.stdout)


class TraceTests(TestCase):
    def test_exact_ranks_and_threshold(self):
        code, output = run(fixture())
        self.assertEqual(code, 0)
        self.assertEqual(output["F13"], "UNVERIFIED")
        idle = output["series"]["idle"]
        self.assertEqual(idle["close_ns"], {"p50": 50000000, "p95": 95000000, "max": 100000000})
        self.assertEqual(idle["cleanup_ns"]["max"], 23)
        self.assertEqual(output["series"]["busy"]["close_ns"]["p95"], 100000000)

    def test_over_target_by_one_ns(self):
        rows = fixture()
        rows = [r.replace("100000000,gate_closed", "100000001,gate_closed")
                .replace("100000000,release", "100000001,release") for r in rows]
        code, output = run(rows)
        self.assertEqual(code, 1)
        self.assertFalse(output["series"]["busy"]["within_target"])
        self.assertTrue(output["series"]["idle"]["within_target"])

    def test_reject_invalid_or_incomplete_without_echo(self):
        rows = fixture()
        for changed in (rows[:-1], rows + rows[-1:], rows[1:], rows[:501],
                        rows[:1] + rows[2:], rows[:6] + rows[1:6] + rows[11:]):
            self.assertRejected(changed)
        for i, value in ((4, "idle,1,4,1000000,action"), (3, "idle,1,3,999999,gate_closed"),
                         (4, "idle,1,4,1000000,gate_closed"), (1, "private"),
                         (2, "idle,1,2,1000000,release"), (5, "idle,1,5,1000023,cleanup_failed")):
            self.assertRejected(rows[:i] + [value] + rows[i + 1:])

    def assertRejected(self, rows):
        self.assertEqual(run(rows), (2, {"trace": "REJECTED", "F13": "UNVERIFIED"}))
