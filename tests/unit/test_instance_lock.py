"""The GUI refuses to run twice against the same profile."""

import pytest

from youmudow.app.instance_lock import InstanceBusy, InstanceLock


def test_only_one_lock_can_hold_a_profile(tmp_path):
    lock_path = tmp_path / "youmudow.lock"
    first = InstanceLock(lock_path)
    first.acquire()
    try:
        second = InstanceLock(lock_path)
        with pytest.raises(InstanceBusy):
            second.acquire()
    finally:
        first.release()


def test_the_lock_can_be_taken_again_after_release(tmp_path):
    lock_path = tmp_path / "youmudow.lock"
    first = InstanceLock(lock_path)
    first.acquire()
    first.release()

    second = InstanceLock(lock_path)
    second.acquire()
    second.release()


def test_the_windows_lock_does_not_rewrite_a_taken_file(tmp_path, monkeypatch):
    """A second Windows instance must fail cleanly, not hit PermissionError.

    ``msvcrt`` blocks writes to a byte range another process locked, so the
    byte may only be written when the file is still empty.
    """
    import os
    from unittest.mock import Mock

    from youmudow.app import instance_lock as module

    path = tmp_path / "youmudow.lock"
    path.write_bytes(b"y")
    fd = os.open(path, os.O_RDWR)
    written: list[bytes] = []
    api = Mock()
    api.LK_NBLCK = 1
    monkeypatch.setattr(module, "_windows_api", lambda: api)
    monkeypatch.setattr(module.os, "write", lambda _fd, data: written.append(data))
    try:
        module._lock_windows(fd)
    finally:
        os.close(fd)

    assert written == []
    api.locking.assert_called_once_with(fd, 1, 1)


def test_the_windows_lock_creates_the_byte_when_missing(tmp_path, monkeypatch):
    import os
    from unittest.mock import Mock

    from youmudow.app import instance_lock as module

    path = tmp_path / "youmudow.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    written: list[bytes] = []
    api = Mock()
    api.LK_NBLCK = 1
    monkeypatch.setattr(module, "_windows_api", lambda: api)
    monkeypatch.setattr(module.os, "write", lambda _fd, data: written.append(data))
    try:
        module._lock_windows(fd)
    finally:
        os.close(fd)

    assert written == [b"y"]
