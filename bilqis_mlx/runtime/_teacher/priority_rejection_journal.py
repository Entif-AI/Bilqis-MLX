"""Process-local fencing for trusted append-only event-journal growth."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
from pathlib import Path
from threading import Lock


_UNTRACKED = "UNTRACKED"
_TRUSTED = "TRUSTED"
_DIVERGED = "DIVERGED"
_TAINTED = "TAINTED"


@dataclass
class _JournalAppendState:
    initialized: bool = False
    tainted: bool = False
    device: int | None = None
    inode: int | None = None
    size: int = 0
    mtime_ns: int | None = None
    ctime_ns: int | None = None
    lock: Lock = field(default_factory=Lock, repr=False)
    content_hash: object = field(default_factory=hashlib.sha256, repr=False)

    def status(self, path, stat_result) -> str:
        with self.lock:
            if self.tainted:
                return _TAINTED
            if not self.initialized:
                return _UNTRACKED
            if self._matches(stat_result):
                return _TRUSTED
            # Metadata can drift without changing any journal bytes. Verify only
            # on unexpected drift, never on the ordinary visit/append path.
            if (self._same_extent(stat_result)
                    and self._verified_content(path, stat_result)):
                self._remember(stat_result)
                return _TRUSTED
            return _DIVERGED

    def baseline(self, path, stat_result) -> bool:
        with self.lock:
            if self.tainted:
                return False
            if self.initialized:
                return self._matches(stat_result)
            observed_hash = self._read_hash(path, stat_result, stat_result.st_size)
            if observed_hash is None:
                return False
            self.content_hash = observed_hash
            self.initialized = True
            self._remember(stat_result)
            return True

    def note_append(self, path, before, after, appended: bytes) -> None:
        with self.lock:
            if not self.initialized or self.tainted:
                return
            if (not self._same_extent(before)
                    or not appended
                    or after.st_dev != before.st_dev
                    or after.st_ino != before.st_ino
                    or after.st_size != before.st_size + len(appended)):
                self.tainted = True
                return
            expected = self.content_hash.copy()
            expected.update(appended)
            if not self._matches(before):
                observed = self._read_hash(path, after, after.st_size)
                if observed is None or observed.digest() != expected.digest():
                    self.tainted = True
                    return
            self.content_hash = expected
            self._remember(after)

    @staticmethod
    def _stat_identity(stat_result):
        return (stat_result.st_dev, stat_result.st_ino, stat_result.st_size,
                stat_result.st_mtime_ns, stat_result.st_ctime_ns)

    @classmethod
    def _read_hash(cls, path, expected, size):
        """Bound memory and reject concurrent changes while verifying bytes."""
        import os
        digest = hashlib.sha256()
        try:
            with path.open("rb") as stream:
                if cls._stat_identity(os.fstat(stream.fileno())) != cls._stat_identity(expected):
                    return None
                remaining = size
                while remaining:
                    block = stream.read(min(remaining, 1024 * 1024))
                    if not block:
                        return None
                    digest.update(block)
                    remaining -= len(block)
                if cls._stat_identity(os.fstat(stream.fileno())) != cls._stat_identity(expected):
                    return None
        except OSError:
            return None
        return digest

    def _verified_content(self, path, observed):
        digest = self._read_hash(path, observed, observed.st_size)
        return digest is not None and digest.digest() == self.content_hash.digest()

    def _same_extent(self, stat_result):
        return (stat_result.st_dev == self.device and stat_result.st_ino == self.inode
                and stat_result.st_size == self.size)

    def _matches(self, stat_result) -> bool:
        return (
            self._same_extent(stat_result)
            and stat_result.st_mtime_ns == self.mtime_ns
            and stat_result.st_ctime_ns == self.ctime_ns
        )

    def _remember(self, stat_result) -> None:
        self.device = stat_result.st_dev
        self.inode = stat_result.st_ino
        self.size = stat_result.st_size
        self.mtime_ns = stat_result.st_mtime_ns
        self.ctime_ns = stat_result.st_ctime_ns


def _path_key(path: Path) -> str:
    return str(Path(path).resolve(strict=False))


@lru_cache(maxsize=32)
def _state(_key: str) -> _JournalAppendState:
    return _JournalAppendState()


def journal_state_status(path: Path, stat_result) -> str:
    return _state(_path_key(path)).status(path, stat_result)


def baseline_journal_state(path: Path, stat_result) -> bool:
    return _state(_path_key(path)).baseline(path, stat_result)


def note_journal_append(path: Path, before, after, appended: bytes) -> None:
    """Advance a hydrated cursor fence only across the repository's trusted writer."""
    _state(_path_key(path)).note_append(path, before, after, appended)


__all__ = (
    "_DIVERGED", "_TAINTED", "_TRUSTED", "_UNTRACKED",
    "baseline_journal_state", "journal_state_status", "note_journal_append",
)
