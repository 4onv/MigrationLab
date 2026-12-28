import errno
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from migproto import cli
from migproto.core import lock

HOLDER = """
import os, sys
from migproto.core import lock
lock.acquire("holder", run_id="r-holder")
print(os.getpid(), flush=True)
sys.stdin.read()
os._exit(0)
"""


@pytest.fixture(autouse=True)
def lock_file(tmp_path, monkeypatch):
    path = tmp_path / "exec.lock"
    monkeypatch.setenv("MIGPROTO_LOCK_PATH", str(path))
    yield path
    while lock.held():
        lock.release()


@pytest.fixture
def holder(lock_file):
    with subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as proc:
        try:
            yield proc, int(proc.stdout.readline())
        finally:
            if proc.poll() is None:
                proc.communicate(timeout=10)


def test_other_process_fails_fast_with_owner(holder):
    _, pid = holder
    t0 = time.monotonic()
    with pytest.raises(lock.ExecutionBusy) as err:
        lock.acquire("staged")
    assert time.monotonic() - t0 < 1
    assert str(err.value).startswith("Another MigrationLab execution is active.")
    assert err.value.owner["pid"] == pid
    assert err.value.owner["command"] == "holder" and err.value.owner["run_id"] == "r-holder"


def test_probe_does_not_create_a_lock_file(lock_file):
    assert not lock.is_locked(lock_file)
    assert list(lock_file.parent.iterdir()) == []


def test_probe_reports_busy_without_changing_owner(holder, lock_file):
    owner = lock_file.read_bytes()
    assert lock.is_locked(lock_file)
    assert lock_file.read_bytes() == owner


def test_lock_released_when_holder_dies(holder, lock_file):
    proc, pid = holder
    proc.communicate(timeout=10)
    assert proc.returncode == 0
    owner = lock_file.read_bytes()
    assert json.loads(owner)["pid"] == pid  # stale metadata left behind
    assert not lock.is_locked(lock_file)
    assert lock_file.read_bytes() == owner
    with lock.execution_lock("staged"):
        assert lock.read_owner()["pid"] == os.getpid()
    assert lock.read_owner() is None


def test_reentrant_in_same_thread_and_released_on_exception():
    with pytest.raises(RuntimeError):
        with lock.execution_lock("all"):
            with lock.execution_lock("staged"):
                assert lock.held()
                raise RuntimeError("boom")
    assert not lock.held()
    with lock.execution_lock("again"):
        pass


def test_other_thread_in_same_process_is_refused():
    errors = []
    with lock.execution_lock("ui"):
        t = threading.Thread(target=lambda: _try(errors))
        t.start()
        t.join()
    assert errors and isinstance(errors[0], lock.ExecutionBusy)


def _try(errors):
    try:
        lock.acquire("gym")
    except lock.ExecutionBusy as exc:
        errors.append(exc)


def test_update_owner_records_run_id():
    with lock.execution_lock("staged"):
        lock.update_owner(run_id="20261017-000000-staged")
        assert lock.read_owner()["run_id"] == "20261017-000000-staged"


def test_initial_metadata_failure_releases_kernel_lock(lock_file, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(lock, "_write_owner", Mock(side_effect=OSError("cannot write metadata")))
        with pytest.raises(OSError, match="cannot write metadata"):
            lock.acquire("staged")
        assert not lock.held()
        assert not lock.is_locked(lock_file)
    with lock.execution_lock("retry"):
        assert lock.read_owner()["command"] == "retry"


@pytest.fixture
def windows_lock(monkeypatch):
    def check_range(fd, mode, length):
        assert os.lseek(fd, 0, os.SEEK_CUR) == 0
        assert length == 1

    backend = SimpleNamespace(LK_NBLCK=2, LK_UNLCK=0, locking=Mock(side_effect=check_range))
    monkeypatch.setattr(lock, "msvcrt", backend)
    return backend


def test_windows_lock_keeps_metadata_outside_locked_range(windows_lock, lock_file):
    sidecar = lock_file.with_name(lock_file.name + ".winlock")
    sidecar.write_bytes(b"existing")
    with lock.execution_lock("staged"):
        lock.update_owner(run_id="review")
        assert json.loads(lock_file.read_text())["run_id"] == "review"
        windows_lock.locking.assert_called_once()
    assert sidecar.read_bytes() == b"existing"
    assert lock.read_owner() is None
    assert [call.args[1:] for call in windows_lock.locking.call_args_list] == [
        (windows_lock.LK_NBLCK, 1), (windows_lock.LK_UNLCK, 1),
    ]


def test_windows_lock_distinguishes_contention_from_io_error(windows_lock, lock_file):
    lock_file.write_text('{"command": "holder"}')
    windows_lock.locking.side_effect = OSError(errno.EACCES, "byte locked")
    with pytest.raises(lock.ExecutionBusy) as err:
        lock.acquire("staged")
    assert err.value.owner == {"command": "holder"}
    assert lock.is_locked(lock_file)
    windows_lock.locking.side_effect = OSError(errno.EIO, "I/O error")
    with pytest.raises(OSError, match="I/O error"):
        lock.acquire("staged")
    with pytest.raises(OSError, match="I/O error"):
        lock.is_locked(lock_file)
    assert not lock.held()
    assert lock.read_owner() == {"command": "holder"}


def test_cli_refuses_without_creating_run_dir(holder, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "RunLog", lambda *a, **k: pytest.fail("RunLog created"))
    assert cli._run("staged", lambda log: {"ok": True}) == 2
    assert "Another MigrationLab execution is active." in capsys.readouterr().err
