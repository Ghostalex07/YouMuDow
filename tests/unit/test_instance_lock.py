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
