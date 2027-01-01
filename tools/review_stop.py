"""Review F13 stop traces on stdin. No attestation or device access."""

import json
import re
import sys

HEADER = "load,trial,seq,ns,event"
ROW = re.compile(r"(idle|busy),([1-9][0-9]{0,2}),([1-9][0-9]{0,3}),(0|[1-9][0-9]{0,18}),"
                 r"(stop_requested|gate_closed|action|release|cleanup_done)")
LIMIT = 8 * 1024 * 1024
TARGET_NS = 100_000_000


def percentiles(samples: list[int]) -> dict[str, int]:
    # Exact nearest ranks for 100 observations.
    ordered = sorted(samples)
    return {"p50": ordered[49], "p95": ordered[94], "max": ordered[-1]}


def review(data: bytes) -> dict:
    if len(data) > LIMIT:
        raise ValueError
    lines = iter(data.decode("ascii").replace("\r\n", "\n").removesuffix("\n").split("\n"))
    if next(lines) != HEADER:
        raise ValueError
    result = {}
    for load in ("idle", "busy"):
        closing, cleanup = [], []
        for trial in range(1, 101):
            last = -1
            requested = closed = None
            for seq, line in enumerate(lines, 1):
                match = ROW.fullmatch(line)
                if not match:
                    raise ValueError
                mode, run, index, stamp, event = match.groups()
                now = int(stamp)
                if (mode, int(run), int(index)) != (load, trial, seq) or now < last:
                    raise ValueError
                last = now
                if event == "stop_requested" and requested is None:
                    requested = now
                elif event == "gate_closed" and requested is not None and closed is None:
                    closed = now
                elif event == "action" and closed is None:
                    continue
                elif event == "release" and closed is not None:
                    continue
                elif event == "cleanup_done" and closed is not None and requested is not None:
                    closing.append(closed - requested)
                    cleanup.append(now - closed)
                    break
                else:
                    raise ValueError
            else:
                raise ValueError
        gate = percentiles(closing)
        result[load] = {"close_ns": gate, "cleanup_ns": percentiles(cleanup),
                        "within_target": gate["p95"] <= TARGET_NS}
    if next(lines, None) is not None:
        raise ValueError
    return result


def main() -> int:
    try:
        summary = review(sys.stdin.buffer.read(LIMIT + 1))
    except (ValueError, OSError):
        print(json.dumps({"trace": "REJECTED", "F13": "UNVERIFIED"}))
        return 2
    print(json.dumps({"trace": "CONSISTENT", "F13": "UNVERIFIED", "series": summary}))
    return 0 if all(group["within_target"] for group in summary.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
