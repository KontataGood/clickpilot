"""Immutable Windows x64 INPUT images for offline comparisons only."""

from collections.abc import Callable
from struct import Struct

from .command_preview import Button, Command, Edge, Modifier, Move
from .input_guard import GuardSession

# Fixed-width LLP64 fields, explicit padding, little endian.
_HEADER = Struct("<I4x")
_MOUSE = Struct("<iiIII4xQ")
_KEY = Struct("<HHII4xQ")
INPUT_SIZE = _HEADER.size + _MOUSE.size


def encode_x64(command: Command) -> bytes:
    if type(command) is Move:
        return _HEADER.pack(0) + _MOUSE.pack(command.dx, command.dy, 0, command.flags, 0, 0)
    if type(command) is Edge:
        if type(command.control) is Button:
            return _HEADER.pack(0) + _MOUSE.pack(0, 0, 0, command.flags, 0, 0)
        if type(command.control) is Modifier:
            key = _KEY.pack(command.control.value, 0, command.flags, 0, 0)
            return _HEADER.pack(1) + key.ljust(_MOUSE.size, b"\0")
    raise TypeError("Expected a supported preview command")


class LayoutRecorder(GuardSession):
    """One image per acknowledgement. InputGuard owns stop and unwind policy."""

    def __init__(self, sink: Callable[[bytes], int]):
        super().__init__()
        self._sink = sink
        self._confirmed = 0

    @property
    def confirmed(self) -> int:
        return self._confirmed

    def __call__(self, command: Command) -> int:
        image = encode_x64(command)
        release = type(command) is Edge and not command.down
        # The last locked read admits one record. A later stop cannot revoke
        # that reservation. Never hold the lock across the injected callback.
        if not release and self._stopped:
            return 0
        count = self._sink(image)
        if type(count) is int and count == 1:
            self._confirmed += 1
        return count
