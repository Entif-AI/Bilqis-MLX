"""BAMF-native single-writer lock for persistent human operation."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import stat
import threading

from bilqis_mlx.errors import ErrorBus, SCHOOL


LOCKFILE = ".bamf-operator.lock"
_CUSTODY_ISSUER = object()


@dataclass(frozen=True)
class _BamfOperatorCustody:
    run_dir: str
    pid: int
    thread_id: int
    issuer: object
    active: list[bool]


def bamf_operator_lock_covers(custody, run_dir: Path) -> bool:
    """Recognize one live owner-issued lock custody token for this thread/run."""
    return (
        type(custody) is _BamfOperatorCustody
        and custody.issuer is _CUSTODY_ISSUER
        and custody.active == [True]
        and custody.pid == os.getpid()
        and custody.thread_id == threading.get_ident()
        and custody.run_dir == str(Path(run_dir).resolve())
    )


def bamf_operator_lock_held(run_dir: Path) -> bool | None:
    """Observe writer activity; return None when the lock cannot be inspected."""
    path = Path(run_dir) / LOCKFILE
    try:
        observed = path.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return None
    if not stat.S_ISREG(observed.st_mode):
        return None
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, os.O_RDONLY | nofollow)
    except OSError:
        return None
    try:
        opened = os.fstat(fd)
        if ((opened.st_dev, opened.st_ino)
                != (observed.st_dev, observed.st_ino)):
            return None
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
    finally:
        os.close(fd)


@contextmanager
def bamf_operator_read_lock(run_dir: Path):
    """Hold only the existing native operator lock, never mint writer custody."""
    root = Path(run_dir)
    path = root / LOCKFILE

    def stamp():
        try:
            info = path.lstat()
            if (root.resolve(strict=True) != root or not root.is_dir()
                    or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_dev != root.stat().st_dev):
                ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                               reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
            return (info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns)
        except OSError:
            ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                           reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")

    expected = stamp()
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                       reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
    try:
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_ctime_ns) != expected:
            ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                           reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                           reason="BAMF_OPERATOR_ANOTHER_WRITER_ACTIVE")
        if stamp() != expected:
            ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                           reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
        yield
        if stamp() != expected:
            ErrorBus.Raise(SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                           reason="BAMF_OPERATOR_EXISTING_READ_LOCK_REQUIRED")
    finally:
        os.close(fd)


@contextmanager
def bamf_operator_lock(run_dir: Path):
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(run_dir / LOCKFILE, os.O_RDWR | os.O_CREAT, 0o600)
    active = [False]
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            try:
                ErrorBus.raise_(
                    SCHOOL.BAMF_FIRST_STUDENT.INVALID,
                    reason="BAMF_OPERATOR_ANOTHER_WRITER_ACTIVE")
            except Exception as error:
                raise error from exc
        active[0] = True
        yield _BamfOperatorCustody(
            str(run_dir), os.getpid(), threading.get_ident(), _CUSTODY_ISSUER, active)
    finally:
        active[0] = False
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


__all__ = (
    "LOCKFILE", "bamf_operator_lock", "bamf_operator_lock_covers",
    "bamf_operator_lock_held", "bamf_operator_read_lock",
)
