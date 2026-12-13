"""Cross-platform lock so two GUIs do not share one profile.

Two instances writing the same SQLite database and the same queue file can
duplicate downloads and lose history. The GUI takes an exclusive lock on a
file next to the configuration; a second launch stops with a clear message
instead of corrupting the profile.

The lock is advisory and process-scoped: the operating system releases it
when the process exits, even if it crashes.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any


def _windows_api() -> Any:  # pragma: no cover - msvcrt only exists on Windows
    """Import ``msvcrt`` lazily: it only exists on Windows."""
    import msvcrt

    return msvcrt


class InstanceBusy(RuntimeError):
    """Another YouMuDow process already holds the profile lock."""


def _lock_windows(fd: int) -> None:  # pragma: no cover - Windows only
    """Lock the first byte of ``fd``, creating it if the file is still empty.

    The byte must exist before ``msvcrt.locking`` covers it, but writing it
    again would touch the range a first instance already locked: on Windows
    that raises ``PermissionError`` instead of the expected ``InstanceBusy``.
    """
    api = _windows_api()
    if os.fstat(fd).st_size == 0:
        os.write(fd, b"y")
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        api.locking(fd, api.LK_NBLCK, 1)
    except OSError as exc:
        raise InstanceBusy("another YouMuDow instance is already running") from exc


class InstanceLock:
    """An exclusive, non-blocking lock on ``path``."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._fd: int | None = None
        self._guard = threading.Lock()

    def acquire(self) -> None:
        with self._guard:
            if self._fd is not None:
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                if os.name == "nt":
                    # msvcrt locks a byte range from the current position.
                    _lock_windows(fd)  # pragma: no cover - Windows only
                else:
                    import fcntl

                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except OSError as exc:
                        raise InstanceBusy("another YouMuDow instance is already running") from exc
            except BaseException:
                os.close(fd)
                raise
            self._fd = fd

    def release(self) -> None:
        with self._guard:
            fd, self._fd = self._fd, None
            if fd is None:
                return
            try:
                if os.name == "nt":  # pragma: no cover - Windows only
                    api = _windows_api()

                    os.lseek(fd, 0, os.SEEK_SET)
                    api.locking(fd, api.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            finally:
                os.close(fd)

    def __enter__(self) -> InstanceLock:  # noqa: PYI034 - Python 3.10 has no typing.Self
        self.acquire()
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()
