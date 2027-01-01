"""SQLite connection and immutable object/node metadata owner."""
from __future__ import annotations
import hashlib
import sqlite3
import threading
import zlib
from contextlib import contextmanager
from pathlib import Path
from .contracts import (
    SCHEMA_VERSION, SQLITE_BUSY_TIMEOUT_MS, SQLITE_MMAP_BYTES, SQLITE_CACHE_KIB,
    UPGRADABLE_SCHEMA_VERSIONS, DataPlaneError, _error,
    REBUILDABLE_OBJECT_REFERENCE_PREFIX,
)
from .schema import (
    ACCEPTED_AUTHORITY_SQL, CORE_SCHEMA_SQL, C05_FIXED_SCHOOL_TRUST_SQL,
    PLANNER_FRONTIER_TRUST_SQL,
)

_PROTECTED_OBJECT_REFERENCE_PREFIXES = (
    "bamf-accepted-authority-tip-v1:",
)

class DataPlaneStoreMixin:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._archive_dirty_paths: set[Path] = set()
        before_open = self.database_file_identity()
        self._db = sqlite3.connect(
            self.path, timeout=30.0, isolation_level=None, check_same_thread=False)
        after_open = self.database_file_identity()
        self._opened_database_identity = (after_open if before_open is None
                                          or before_open == after_open else None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
        self._db.execute("PRAGMA temp_store=MEMORY")
        self._db.execute(f"PRAGMA mmap_size={SQLITE_MMAP_BYTES}")
        self._db.execute(f"PRAGMA cache_size=-{SQLITE_CACHE_KIB}")
        self._db.executescript(CORE_SCHEMA_SQL)
        self._db.executescript(C05_FIXED_SCHOOL_TRUST_SQL)
        self._db.executescript(PLANNER_FRONTIER_TRUST_SQL)
        self._db.executescript(ACCEPTED_AUTHORITY_SQL)
        row = self._db.execute(
            "SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            self._db.execute(
                "INSERT INTO meta(key,value) VALUES('schema_version',?)",
                (str(SCHEMA_VERSION),))
        elif int(row[0]) in UPGRADABLE_SCHEMA_VERSIONS:
            self._db.execute(
                "UPDATE meta SET value=? WHERE key='schema_version'",
                (str(SCHEMA_VERSION),))
        elif int(row[0]) != SCHEMA_VERSION:
            raise ValueError(DataPlaneError.SCHEMA_UNSUPPORTED.value)
        self._ensure_event_count_column()

    def _ensure_event_count_column(self):
        # Additive nullable state keeps an old writer compatible: its six-field
        # frontier replacement resets the count for one-time rehydration.
        def missing():
            return "indexed_events" not in {row[1] for row in
                    self._db.execute("PRAGMA table_info(event_ledgers)")}
        if missing():
            with self.transaction():
                # A concurrent opener may have migrated before our write lock.
                if missing():
                    self._db.execute("ALTER TABLE event_ledgers ADD COLUMN "
                                     "indexed_events INTEGER CHECK(indexed_events >= 0)")

    def database_file_identity(self) -> tuple[int, int] | None:
        """File identity, not a substitute for database/authority validation."""
        try:
            detail = self.path.stat()
        except OSError:
            return None
        return detail.st_dev, detail.st_ino

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def transaction(self):
        """One durable multi-object commit; nested callers share this connection."""
        with self._lock:
            if self._db.in_transaction:
                yield self
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self
            except BaseException:
                self._db.execute("ROLLBACK")
                self._archive_dirty_paths.clear()
                raise
            else:
                self._archive_flush()
                self._db.execute("COMMIT")

    def put_object(self, digest: str, raw: bytes) -> None:
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(DataPlaneError.OBJECT_DIGEST_INVALID.value)
        with self._lock:
            with self.transaction():
                exists = self._db.execute(
                    "SELECT 1 FROM archived_objects WHERE sha256=? UNION ALL "
                    "SELECT 1 FROM objects WHERE sha256=? LIMIT 1",
                    (digest, digest)).fetchone()
                if exists is not None:
                    return
                payload = zlib.compress(raw, level=6)
                pack_id, offset = self._archive_append(
                    "objects", digest, len(raw), payload)
                self._db.execute(
                    "INSERT INTO archived_objects("
                    "sha256,pack_id,pack_offset,raw_bytes,compressed_bytes) VALUES(?,?,?,?,?)",
                    (digest, pack_id, offset, len(raw), len(payload)))

    def get_object(self, digest: str, *, max_raw_bytes: int | None = None) -> bytes:
        with self._lock:
            archived = self._db.execute(
                "SELECT pack_id,pack_offset,raw_bytes,compressed_bytes "
                "FROM archived_objects WHERE sha256=?", (digest,)).fetchone()
            if archived is not None:
                limits = {} if max_raw_bytes is None else {"max_raw_bytes": max_raw_bytes}
                return self._archive_read("objects", *archived[:2], digest,
                                          archived[2], archived[3], **limits)
            row = self._db.execute(
                "SELECT payload,raw_bytes FROM objects WHERE sha256=?", (digest,)
            ).fetchone()
        if row is None:
            raise ValueError(_error(DataPlaneError.OBJECT_MISSING, digest))
        if max_raw_bytes is None:
            raw = zlib.decompress(row[0])
        else:
            from .archive import _bounded_decompress
            raw = _bounded_decompress(row[0], row[1], max_raw_bytes)
        if len(raw) != row[1] or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(_error(DataPlaneError.OBJECT_CORRUPTED, digest))
        return raw

    def put_object_reference(self, reference: str, raw: bytes) -> str:
        """Atomically point one stable data-plane name at immutable content."""
        if (not isinstance(reference, str) or not reference
                or "\n" in reference or "\r" in reference):
            raise ValueError(DataPlaneError.OBJECT_DIGEST_INVALID.value)
        if reference.startswith(_PROTECTED_OBJECT_REFERENCE_PREFIXES):
            raise ValueError(DataPlaneError.PROTECTED_REFERENCE_FORBIDDEN.value)
        digest = hashlib.sha256(raw).hexdigest()
        self.put_object(digest, raw)
        with self.transaction():
            self._db.execute(
                "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                ("object_reference_v1:" + reference, digest),
            )
        return digest

    def get_object_reference(self, reference: str) -> tuple[str, bytes] | None:
        """Resolve a stable data-plane name without weakening content integrity."""
        if (not isinstance(reference, str) or not reference
                or "\n" in reference or "\r" in reference):
            raise ValueError(DataPlaneError.OBJECT_DIGEST_INVALID.value)
        with self._lock:
            row = self._db.execute(
                "SELECT value FROM meta WHERE key=?",
                ("object_reference_v1:" + reference,),
            ).fetchone()
        if row is None:
            return None
        digest = row[0]
        return digest, self.get_object(digest)

    def discard_rebuildable_object_reference(self, reference: str) -> None:
        """Release only a derived cache root, never its immutable content."""
        if (not isinstance(reference, str)
                or not reference.startswith(REBUILDABLE_OBJECT_REFERENCE_PREFIX)):
            raise ValueError(DataPlaneError.PROTECTED_REFERENCE_FORBIDDEN.value)
        with self.transaction():
            self._db.execute("DELETE FROM meta WHERE key=?",
                             ("object_reference_v1:" + reference,))

    def put_node(self, digest: str, raw: bytes, generation: int,
                 parent_sha256: str | None) -> None:
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(DataPlaneError.NODE_DIGEST_INVALID.value)
        with self._lock:
            with self.transaction():
                exists = self._db.execute(
                    "SELECT 1 FROM archived_nodes WHERE sha256=? UNION ALL "
                    "SELECT 1 FROM nodes WHERE sha256=? LIMIT 1",
                    (digest, digest)).fetchone()
                if exists is not None:
                    return
                payload = zlib.compress(raw, level=6)
                pack_id, offset = self._archive_append(
                    "nodes", digest, len(raw), payload)
                self._db.execute(
                    "INSERT INTO archived_nodes("
                    "sha256,pack_id,pack_offset,raw_bytes,compressed_bytes,generation,parent_sha256) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (digest, pack_id, offset, len(raw), len(payload), generation, parent_sha256))

    def require_node_lineage(self, digest: str, generation: int,
                             parent_sha256: str | None) -> None:
        """Verify every existing node index against authenticated node lineage."""
        with self._lock:
            rows = self._db.execute(
                "SELECT generation,parent_sha256 FROM archived_nodes WHERE sha256=? UNION ALL "
                "SELECT generation,parent_sha256 FROM nodes WHERE sha256=?", (digest, digest)
            ).fetchall()
        if not rows:
            raise ValueError(_error(DataPlaneError.NODE_MISSING, digest))
        if any(row != (generation, parent_sha256) for row in rows):
            raise ValueError(_error(DataPlaneError.NODE_CORRUPTED, digest))

    def _numerical_study_payload_matches(self, *, manifest, objects) -> bool:
        """A fresh numerical study plane has only canonical selected B12 packs."""
        with self._lock:
            node_rows = self._db.execute(
                "SELECT sha256,pack_id,pack_offset,raw_bytes,compressed_bytes FROM archived_nodes LIMIT 2").fetchall()
            object_rows = self._db.execute(
                "SELECT sha256,pack_id,pack_offset,raw_bytes,compressed_bytes FROM archived_objects LIMIT ?",
                (len(objects) + 1,)).fetchall()
            extra_authority = self._db.execute(
                "SELECT EXISTS(SELECT 1 FROM nodes),EXISTS(SELECT 1 FROM objects),"
                "EXISTS(SELECT 1 FROM meta WHERE key LIKE 'object_reference_v1:%'),"
                "EXISTS(SELECT 1 FROM retention_pins),"
                "EXISTS(SELECT 1 FROM event_ledgers),"
                "EXISTS(SELECT 1 FROM event_index),"
                "EXISTS(SELECT 1 FROM event_stream),"
                "EXISTS(SELECT 1 FROM event_projections),"
                "EXISTS(SELECT 1 FROM event_projection_receipts),"
                "EXISTS(SELECT 1 FROM bamf_c05_fixed_school_trust),"
                "EXISTS(SELECT 1 FROM bamf_planner_frontier_trust)").fetchone()
            pack_ids = self._db.execute(
                "SELECT key,value FROM meta WHERE key LIKE 'archive_pack_v1:%'").fetchall()
            return (not any(extra_authority) and self._accepted_authority_empty()
                    and sorted(pack_ids) == [("archive_pack_v1:nodes", "0"), ("archive_pack_v1:objects", "0")]
                    and self._numerical_study_pack_matches("nodes", node_rows, manifest)
                    and self._numerical_study_pack_matches("objects", object_rows, objects))

    def get_node(self, digest: str) -> bytes:
        with self._lock:
            archived = self._db.execute(
                "SELECT pack_id,pack_offset,raw_bytes,compressed_bytes "
                "FROM archived_nodes WHERE sha256=?", (digest,)).fetchone()
            if archived is not None:
                return self._archive_read("nodes", *archived[:2], digest,
                                          archived[2], archived[3])
            row = self._db.execute(
                "SELECT payload FROM nodes WHERE sha256=?", (digest,)).fetchone()
        if row is None:
            raise ValueError(_error(DataPlaneError.NODE_MISSING, digest))
        raw = row[0]
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(_error(DataPlaneError.NODE_CORRUPTED, digest))
        return raw
