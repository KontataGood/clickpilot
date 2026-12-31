"""Review a single PROBE.PY v1 report from stdin. Never attest its origin."""
import json
import sys

LIMIT = 1024
A = ["config", "fake"]
B = ["config", "fake", "core"]
EXIT = {"PASS": 0, "BLOCKED": 1, "FAIL": 2, "UNVERIFIED": 3}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate")
    return obj


def review(raw):
    if len(raw) > LIMIT:
        raise ValueError("size")
    if not raw.strip():
        return "UNVERIFIED", "missing", "none", []
    line = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    if "\n" in line or "\r" in line:
        raise ValueError("multiline")
    obj = json.loads(line, object_pairs_hook=unique)
    if not isinstance(obj, dict) or type(obj.get("probe")) is not int:
        raise ValueError("schema")
    if obj == {"probe": 1, "status": "PASS", "stage": "done", "A": A, "B": B}:
        return "PASS", "PASS", "done", ["A", "B"]
    for stage in ("environment", "manifest", "versions", "A", "B"):
        expected = {"probe": 1, "stage": stage, "status": "BLOCKED"}
        if stage == "B":
            expected["A"] = A
        if obj == expected:
            return "BLOCKED", "BLOCKED", stage, ["A"] if stage == "B" else []
        if stage in ("A", "B") and obj == dict(expected, status="TIMEOUT"):
            return "BLOCKED", "TIMEOUT", stage, ["A"] if stage == "B" else []
    raise ValueError("inconsistent")


def main():
    try:
        result, source, stage, completed = review(sys.stdin.buffer.read(LIMIT + 1))
    except (ValueError, OSError, RecursionError):
        result, source, stage, completed = "FAIL", "invalid", "none", []
    print(json.dumps({
        "review": result, "source_status": source, "stage": stage,
        "reported_complete": completed, "guest_execution": "UNVERIFIED",
    }))
    return EXIT[result]


if __name__ == "__main__":
    sys.exit(main())
