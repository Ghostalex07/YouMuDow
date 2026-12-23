"""The GUI entry point wires the services without leaking the profile lock."""

from pathlib import Path
from typing import ClassVar
from unittest.mock import Mock

import pytest

from youmudow import main as main_module
from youmudow.app.instance_lock import InstanceBusy


class _FakeLock:
    instances: ClassVar[list["_FakeLock"]] = []

    def __init__(self, path: Path) -> None:
        self.path = path
        self.acquired = False
        self.released = False
        _FakeLock.instances.append(self)

    def acquire(self) -> None:
        self.acquired = True

    def release(self) -> None:
        self.released = True


def _config(**values):
    config = Mock()
    config.get_str.side_effect = lambda key, default=None: values.get(key, default)
    config.get.side_effect = lambda key, default=None: values.get(key, default)
    config.output_path = Path("/tmp/youmudow-main-test")
    return config


@pytest.fixture
def wired(monkeypatch):
    _FakeLock.instances = []
    monkeypatch.setattr(main_module, "InstanceLock", _FakeLock)
    monkeypatch.setattr(main_module, "setup_logging", Mock())
    window = Mock()
    monkeypatch.setattr(main_module, "MainWindow", Mock(return_value=window))
    monkeypatch.setattr("pathlib.Path.mkdir", Mock())
    return window


def test_main_builds_the_services_and_runs_the_window(monkeypatch, wired):
    config = _config(language="es", debug_mode=True)
    monkeypatch.setattr(main_module, "AppConfig", Mock(return_value=config))
    controller = Mock()
    controller.restore_queue.return_value = 4
    monkeypatch.setattr(
        main_module, "build_services", Mock(return_value=Mock(controller=controller))
    )

    assert main_module.main() == 0

    controller.set_output_path.assert_called_once_with(config.output_path)
    wired.run.assert_called_once()
    lock = _FakeLock.instances[0]
    assert lock.acquired and lock.released


def test_a_second_instance_exits_without_building_the_services(monkeypatch, wired):
    monkeypatch.setattr(main_module, "AppConfig", Mock(return_value=_config()))
    build = Mock()
    monkeypatch.setattr(main_module, "build_services", build)

    class BusyLock(_FakeLock):
        def acquire(self) -> None:
            raise InstanceBusy("busy")

    monkeypatch.setattr(main_module, "InstanceLock", BusyLock)

    assert main_module.main() == 1

    build.assert_not_called()
    wired.run.assert_not_called()


def test_running_the_package_with_dash_m_calls_main(monkeypatch):
    """``python -m youmudow`` must reach the same entry point as the script."""
    import runpy

    called = []

    def fake_main() -> int:
        called.append(1)
        return 0

    monkeypatch.setattr(main_module, "main", fake_main)

    with pytest.raises(SystemExit) as info:
        runpy.run_module("youmudow", run_name="__main__", alter_sys=True)

    assert called == [1]
    assert info.value.code == 0


def test_the_gui_script_propagates_main_exit_code():
    source = Path(main_module.__file__).read_text(encoding="utf-8")
    assert 'if __name__ == "__main__":' in source
    assert "sys.exit(main())" in source
