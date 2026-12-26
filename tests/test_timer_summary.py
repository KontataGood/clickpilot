from pathlib import Path

import pytest

from tools.summarize_timer import summarize


def traces() -> list[str]:
    return ["ms,log,rep,tick,plan_us,dispatch_us,stop_us,stopped_us,cpu_us"] + [
        f"{ms},{log},{rep},1,{ms * 1000},{ms * 1000 + 5},{ms * 2000},{ms * 2000 + 8},4"
        for ms in (10, 50, 500)
        for log in (0, 1)
        for rep in range(1, 4)
    ]


def test_shortfall_is_counted_per_run(tmp_path: Path) -> None:
    path = tmp_path / "runs.csv"
    path.write_text("\n".join(traces()), encoding="utf-8")
    lines = summarize(path)
    assert len(lines) == 7
    assert lines[1] == "10 0 3 5 5 5 8 4 3"


@pytest.mark.parametrize(
    "extra",
    [
        "10,0,1,1,10000,10005,20000,20008,4",
        "10,0,1,2,20000,20001,20000,20008,4",
        "10,0,1,2,20000,20000,20000,20008,5",
        "10,0,1,3,30000,19000,20000,20008,4",
        "",
    ],
)
def test_reject_incomplete_or_invalid_runs(tmp_path: Path, extra: str) -> None:
    path = tmp_path / "runs.csv"
    rows = traces()
    if extra:
        rows.append(extra)
    else:
        del rows[-3:]  # A whole interval/log pair is missing.
    path.write_text("\n".join(rows), encoding="utf-8")
    with pytest.raises(ValueError):
        summarize(path)
