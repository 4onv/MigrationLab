"""Repository-wide execution lock for anything that uses the fixed ports, Saleor servers,
or disposable migration databases. CLI, runner API, UI and Gym adapter all use this one.

POSIX uses flock(2) on a file under runs/. Windows locks one byte in a sibling
.winlock file so other processes can still read the owner JSON. The OS releases
either lock when the holder exits or crashes. Local filesystems only.
"""

import errno
import json
import os
import socket
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

    msvcrt = None

from .config import RUNS

BUSY_MESSAGE = "Another MigrationLab execution is active."


class ExecutionBusy(RuntimeError):
    def __init__(self, owner: dict | None, detail: str = ""):
        self.owner = owner
        who = ""
        if owner:
            who = (f" Owner: pid {owner.get('pid')} on {owner.get('host')}, "
                   f"command {owner.get('command')!r}, run {owner.get('run_id')}, "
                   f"since {owner.get('started_at')}.")
        super().__init__(BUSY_MESSAGE + who + (f" {detail}" if detail else ""))


def lock_path() -> Path:
    return Path(os.environ.get("MIGPROTO_LOCK_PATH") or RUNS / ".migproto-execution.lock")


_guard = threading.Lock()
_fh = None
_path: Path | None = None
_holder: int | None = None
_depth = 0
_owner: dict = {}


def read_owner(path: Path | None = None) -> dict | None:
    try:
        text = (path or lock_path()).read_text()
        owner = json.loads(text)
        return owner if isinstance(owner, dict) else None
    except (OSError, ValueError):
        return None


def held() -> bool:
    return _depth > 0


def _try_lock(fh) -> bool:
    if msvcrt is None:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    else:
        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno == errno.EACCES:
                return False
            raise
    return True


def _unlock(fh) -> None:
    if msvcrt is None:
        fcntl.flock(fh, fcntl.LOCK_UN)
    else:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def _kernel_lock_path(path: Path) -> Path:
    return path.with_name(path.name + ".winlock") if msvcrt is not None else path


def is_locked(path: Path) -> bool:
    """Probe the existing OS lock without creating files or changing owner metadata."""
    try:
        fh = _kernel_lock_path(path).open("r+b")
    except FileNotFoundError:
        return False
    with fh:
        if not _try_lock(fh):
            return True
        _unlock(fh)
    return False


def _write_owner(path: Path, fh, owner: dict | None) -> None:
    data = "" if owner is None else json.dumps(owner)
    if msvcrt is not None:
        path.write_text(data)
    else:
        fh.seek(0)
        fh.truncate()
        fh.write(data)
        fh.flush()


def acquire(command: str, run_id: str | None = None) -> None:
    """Take the lock or raise ExecutionBusy immediately. Re-entrant within one thread."""
    global _fh, _path, _holder, _depth, _owner
    me = threading.get_ident()
    with _guard:
        if _depth:
            if _holder == me:
                _depth += 1
                return
            raise ExecutionBusy(dict(_owner), "(held by another thread in this process)")
        path = lock_path().absolute()
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = _kernel_lock_path(path).open("a+b" if msvcrt is not None else "a+")
        try:
            if not _try_lock(fh):
                raise ExecutionBusy(read_owner(path))
            owner = {"pid": os.getpid(), "host": socket.gethostname(), "command": command,
                     "run_id": run_id, "argv": sys.argv[1:],
                     "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            _write_owner(path, fh, owner)
        except BaseException:
            fh.close()
            raise
        _fh, _path, _holder, _depth, _owner = fh, path, me, 1, owner


def update_owner(**fields) -> None:
    global _owner
    with _guard:
        if _depth and _holder == threading.get_ident():
            owner = _owner | fields
            _write_owner(_path, _fh, owner)
            _owner = owner


def release() -> None:
    global _fh, _path, _holder, _depth
    with _guard:
        if not _depth or _holder != threading.get_ident():
            return
        _depth -= 1
        if _depth:
            return
        try:
            _write_owner(_path, _fh, None)
            _unlock(_fh)
        finally:
            fh, _fh, _path, _holder = _fh, None, None, None
            _owner.clear()
            fh.close()


@contextmanager
def execution_lock(command: str, run_id: str | None = None):
    acquire(command, run_id)
    try:
        yield
    finally:
        release()
