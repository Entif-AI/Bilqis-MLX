"""A read-only, quiescent data-plane view for non-authoritative operator inspection."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import sqlite3
import stat
import threading

from ..accepted_authority import DataPlaneAcceptedAuthorityMixin
from ..archive import DataPlaneArchiveMixin, _METADATA_COMPRESSED_ALLOWANCE_BYTES
from ..contracts import SCHEMA_VERSION, DataPlaneError, _error
from ..store import DataPlaneStoreMixin


_MAX_METADATA_BYTES = 64 * 1024 ** 2


def _fail(reason):
    raise ValueError(_error(DataPlaneError.READ_ONLY_INSPECTION_INVALID, reason))


def _file_stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _regular_stamp(path: Path, *, device=None):
    try:
        info = path.lstat()
    except OSError:
        _fail('EXISTING_FILE_REQUIRED')
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or (device is not None and info.st_dev != device)):
        _fail('UNSAFE_FILE')
    return _file_stamp(info)


def _quiescent_stamp(path: Path):
    for suffix in ('-wal', '-shm', '-journal'):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() or sidecar.is_symlink():
            _fail('QUIESCENCE_REQUIRED')
    return _regular_stamp(path)


class QuiescentDataPlaneReader:
    """Narrow immutable inspection: no normal schema, archive, or cache writers."""

    def __init__(self, path: Path):
        self.path = path
        self._stamp = _quiescent_stamp(path)
        self._pinned_archive_files = {}
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True,
                                   isolation_level=None)
        try:
            self._db.execute('PRAGMA query_only=ON')
            version = self._db.execute(
                "SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if version != (str(SCHEMA_VERSION),):
                _fail('SCHEMA_REQUIRED')
            self.assert_current()
        except (sqlite3.Error, ValueError):
            self._db.close()
            raise

    def assert_current(self):
        if self.path.resolve() != self.path or _quiescent_stamp(self.path) != self._stamp:
            _fail('SNAPSHOT_CHANGED')
        for path, stamp in self._pinned_archive_files.items():
            if path.resolve() != path or _regular_stamp(path, device=self._stamp[0]) != stamp:
                _fail('ARCHIVE_CHANGED')

    def close(self):
        self._db.close()

    def _archive_directory(self, kind):
        if kind not in {'nodes', 'objects'}:
            _fail('ARCHIVE_KIND_INVALID')
        root = self.path.with_name(self.path.name + '.archive')
        directory = root / kind
        for path in (root, directory):
            if (path.is_symlink() or not path.is_dir() or path.resolve() != path
                    or path.is_mount() or path.stat().st_dev != self._stamp[0]):
                _fail('ARCHIVE_DIRECTORY_REQUIRED')
        return directory

    def _pin_archive_file(self, path):
        current = _regular_stamp(path, device=self._stamp[0])
        if self._pinned_archive_files.setdefault(path, current) != current:
            _fail('ARCHIVE_CHANGED')
        return current

    @contextmanager
    def _archive_lock(self, kind, *, exclusive):
        if exclusive:
            _fail('WRITER_FORBIDDEN')
        path = self._archive_directory(kind) / '.pack.lock'
        expected = self._pin_archive_file(path)
        try:
            descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        except OSError:
            _fail('ARCHIVE_LOCK_REQUIRED')
        try:
            info = os.fstat(descriptor)
            if (_file_stamp(info) != expected or info.st_nlink != 1
                    or not stat.S_ISREG(info.st_mode)):
                _fail('ARCHIVE_LOCK_CHANGED')
            try:
                fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                _fail('ARCHIVE_WRITER_ACTIVE')
            try:
                yield
                if (_file_stamp(os.fstat(descriptor)) != expected
                        or _regular_stamp(path, device=self._stamp[0]) != expected):
                    _fail('ARCHIVE_LOCK_CHANGED')
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)

    @contextmanager
    def _open_existing_pack(self, path, expected):
        try:
            descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        except OSError:
            _fail('ARCHIVE_PACK_REQUIRED')
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if (_file_stamp(info) != expected or info.st_nlink != 1
                    or not stat.S_ISREG(info.st_mode)):
                _fail('ARCHIVE_CHANGED')
            yield stream
            if (_file_stamp(os.fstat(stream.fileno())) != expected
                    or _regular_stamp(path, device=self._stamp[0]) != expected):
                _fail('ARCHIVE_CHANGED')

    def _archive_read(self, kind, pack_id, offset, digest, raw_bytes, compressed_bytes, *, max_raw_bytes=None):
        if (not isinstance(pack_id, str) or not pack_id or Path(pack_id).name != pack_id
                or pack_id in {'.', '..'} or type(offset) is not int or offset < 0
                or type(raw_bytes) is not int or not 0 <= raw_bytes <= _MAX_METADATA_BYTES
                or type(compressed_bytes) is not int or not 0 <= compressed_bytes <= _MAX_METADATA_BYTES):
            _fail('ARCHIVE_METADATA_OUT_OF_BOUNDS')
        path = self._archive_directory(kind) / (pack_id + '.pack')
        before = self._pin_archive_file(path)
        maximum = _MAX_METADATA_BYTES if max_raw_bytes is None else min(_MAX_METADATA_BYTES, max_raw_bytes)
        result = DataPlaneArchiveMixin._archive_read(
            self, kind, pack_id, offset, digest, raw_bytes, compressed_bytes, max_raw_bytes=maximum,
            open_pack=lambda candidate: self._open_existing_pack(candidate, before))
        if _regular_stamp(path, device=self._stamp[0]) != before:
            _fail('ARCHIVE_CHANGED')
        return result

    def _require_metadata_bound(self, table, digest, *, maximum=_MAX_METADATA_BYTES):
        # Table is owner-selected, never caller input. Check stored length before
        # the existing immutable node/object reader allocates its payload.
        queries = {
            'nodes': 'SELECT raw_bytes,compressed_bytes FROM archived_nodes WHERE sha256=?',
            'objects': 'SELECT raw_bytes,compressed_bytes FROM archived_objects WHERE sha256=?',
        }
        if table not in queries:
            _fail('METADATA_KIND_INVALID')
        archived = self._db.execute(queries[table], (digest,)).fetchone()
        if archived is not None:
            lengths = archived
        elif table == 'nodes':
            lengths = self._db.execute(
                'SELECT length(payload) FROM nodes WHERE sha256=?', (digest,)).fetchone()
        else:
            lengths = self._db.execute(
                'SELECT raw_bytes,length(payload) FROM objects WHERE sha256=?', (digest,)).fetchone()
        if lengths is None:
            return
        limits = ([maximum] if len(lengths) == 1 else
                  [maximum, min(_MAX_METADATA_BYTES, maximum + _METADATA_COMPRESSED_ALLOWANCE_BYTES)])
        if any(type(n) is not int or not 0 <= n <= limit for n, limit in zip(lengths, limits, strict=True)):
            _fail('METADATA_OUT_OF_BOUNDS')

    def get_node(self, digest):
        self._require_metadata_bound('nodes', digest)
        return DataPlaneStoreMixin.get_node(self, digest)

    def get_object(self, digest, *, max_raw_bytes=None):
        if max_raw_bytes is not None and (type(max_raw_bytes) is not int or max_raw_bytes <= 0):
            _fail('METADATA_OUT_OF_BOUNDS')
        maximum = _MAX_METADATA_BYTES if max_raw_bytes is None else min(_MAX_METADATA_BYTES, max_raw_bytes)
        self.assert_current()
        self._require_metadata_bound('objects', digest, maximum=maximum)
        result = DataPlaneStoreMixin.get_object(self, digest, max_raw_bytes=maximum)
        self.assert_current()
        return result

    _accepted_authority_tip = DataPlaneAcceptedAuthorityMixin._accepted_authority_tip

    def _accepted_authority_checkpoint(self, checkpoint_sha256):
        length = self._db.execute(
            'SELECT length(payload) FROM bamf_accepted_authority_checkpoints WHERE checkpoint_sha256=?',
            (checkpoint_sha256,)).fetchone()
        if length is not None and not 0 < length[0] <= _MAX_METADATA_BYTES:
            _fail('CHECKPOINT_METADATA_OUT_OF_BOUNDS')
        return DataPlaneAcceptedAuthorityMixin._accepted_authority_checkpoint(self, checkpoint_sha256)


@contextmanager
def open_quiescent_data_plane(path: Path):
    """Inspect a closed existing DB; never open a live WAL as immutable."""
    path = Path(path).absolute()
    if path.is_symlink() or not path.is_file() or path.resolve(strict=True) != path:
        _fail('EXISTING_FILE_REQUIRED')
    reader = QuiescentDataPlaneReader(path)
    try:
        yield reader
        reader.assert_current()
    finally:
        reader.close()
