"""Pure conversion of monitor-local physical pixels. No device or OS access."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Monitor:
    name: str
    left: int
    top: int
    width: int
    height: int
    dpi: int

    def __post_init__(self) -> None:
        if type(self.name) is not str or not self.name.strip():
            raise ValueError("Missing display identifier")
        if any(type(n) is not int for n in (self.left, self.top, self.width, self.height, self.dpi)):
            raise ValueError("Expected integer display data")
        if min(self.width, self.height, self.dpi) < 1:
            raise ValueError("Invalid display dimensions or DPI")


def _axis(pixel: int, start: int, end: int) -> int:
    span = end - start - 1
    if span <= 0:
        raise ValueError("Degenerate desktop")
    return round((pixel - start) * 65535 / span)


def project(
    snapshot: tuple[Monitor, ...],
    current: Callable[[], tuple[Monitor, ...]],
    name: str,
    x: int,
    y: int,
) -> tuple[int, int]:
    """Return a preview only. Any layout drift requires a new selection."""
    if type(snapshot) is not tuple or not snapshot or any(type(m) is not Monitor for m in snapshot):
        raise ValueError("Missing display snapshot")
    monitors = {m.name: m for m in snapshot}
    if len(monitors) != len(snapshot) or type(name) is not str or name not in monitors:
        raise ValueError("Ambiguous or missing display")
    m = monitors[name]
    if type(x) is not int or type(y) is not int or not (0 <= x < m.width and 0 <= y < m.height):
        raise ValueError("Point outside selected display")
    live = current()
    if type(live) is not tuple or any(type(d) is not Monitor for d in live) or live != snapshot:
        raise ValueError("Display layout changed")
    return (
        _axis(m.left + x, min(d.left for d in snapshot), max(d.left + d.width for d in snapshot)),
        _axis(m.top + y, min(d.top for d in snapshot), max(d.top + d.height for d in snapshot)),
    )
