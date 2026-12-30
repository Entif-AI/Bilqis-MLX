"""Event cardinality is exact across the ledger lifecycle and bounded on refresh."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest

from bilqis_mlx.data_plane import DataPlane, event_payload_digest


def _event(i, **extra):
    return {"event": "FIXTURE", "event_id": f"{i:064x}", "value": i, **extra}


def _append(ledger, events):
    with ledger.open("a") as stream:
        for event in events:
            stream.write(json.dumps(event) + "\n")


def _vm_work(plane, operation):
    steps = 0
    statements = []

    def progress():
        nonlocal steps
        steps += 1
        return 0

    plane._db.set_progress_handler(progress, 1)
    plane._db.set_trace_callback(statements.append)
    try:
        result = operation()
    finally:
        plane._db.set_progress_handler(None, 0)
        plane._db.set_trace_callback(None)
    counts = sum("SELECT COUNT(*) FROM event_index WHERE run_dir=" in sql
                 for sql in statements)
    return result, steps, counts


@pytest.mark.parametrize("size", (128, 256, 512))
def test_event_index_refresh_work_is_independent_of_history(tmp_path, size):
    ledger = tmp_path / "events.jsonl"
    _append(ledger, (_event(i) for i in range(size)))
    plane = DataPlane(tmp_path / "plane.sqlite3")
    try:
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == size
        warm, warm_work, warm_counts = _vm_work(
            plane, lambda: plane.sync_event_ledger(tmp_path))
        _append(ledger, (_event(size),))
        append, append_work, append_counts = _vm_work(
            plane, lambda: plane.sync_event_ledger(tmp_path))
        assert warm["indexed_events"] == size and warm["scanned_bytes"] == 0
        assert append["indexed_events"] == size + 1
        assert append["scanned_bytes"] == ledger.stat().st_size - warm["indexed_bytes"]
        assert warm_counts == append_counts == 0
        # SQLite virtual machine operations, not wall time. Index seeks are
        # bounded statements; the fixture's growing history must not be scanned.
        assert warm_work <= 160, warm_work
        assert append_work <= 512, append_work
    finally:
        plane.close()


def test_cardinality_counts_only_distinct_valid_identifiers_and_rebuilds(tmp_path):
    ledger = tmp_path / "events.jsonl"
    first, second = _event(1), _event(2)
    plane = DataPlane(tmp_path / "plane.sqlite3")
    try:
        _append(ledger, (first, first, {**first, "value": 99}, {"event": "NO_ID"},
                         {"event_id": "short"}, second))
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == 2
        assert plane.event_observations(tmp_path, (first["event_id"], second["event_id"])) == {
            first["event_id"]: (event_payload_digest(first), 3, True),
            second["event_id"]: (event_payload_digest(second), 1, False),
        }
        _append(ledger, (second,))
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == 2
        other = tmp_path / "other"
        other.mkdir()
        _append(other / "events.jsonl", (first,))
        assert plane.sync_event_ledger(other)["indexed_events"] == 1
        ledger.write_text(json.dumps(second) + "\n")
        replaced = plane.sync_event_ledger(tmp_path)
        assert replaced["rebuilt"] and replaced["indexed_events"] == 1
        assert plane.event_observations(tmp_path, (first["event_id"],)) == {}
        ledger.unlink()
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == 0
        _append(ledger, (first,))
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == 1
        assert plane.sync_event_ledger(other)["indexed_events"] == 1
    finally:
        plane.close()


def test_pre_count_database_hydrates_once_without_invalidating_projection(tmp_path):
    ledger = tmp_path / "events.jsonl"
    database = tmp_path / "plane.sqlite3"
    _append(ledger, (_event(1), _event(1), _event(2)))
    plane = DataPlane(database)
    indexed = plane.indexed_event_tail(tmp_path)
    plane.remember_event_projection(tmp_path, "consumer", "v1", indexed["ledger_identity"],
                                    indexed["indexed_bytes"], {"seen": 3}, receipt_digests=(b"r" * 32,))
    plane.close()
    # Physical pre-change schema: the same six columns and pre-existing data.
    with closing(sqlite3.connect(database)) as connection:
        if "indexed_events" in {row[1] for row in connection.execute("PRAGMA table_info(event_ledgers)")}:
            connection.execute("ALTER TABLE event_ledgers DROP COLUMN indexed_events")
    plane = DataPlane(database)
    try:
        hydrated, _, counts = _vm_work(plane, lambda: plane.sync_event_ledger(tmp_path))
        assert not hydrated["rebuilt"] and hydrated["scanned_bytes"] == 0
        assert hydrated["indexed_events"] == 2 and counts == 1
        assert plane.event_projection_state(tmp_path, "consumer", "v1")["payload"] == {"seen": 3}
        assert plane.event_projection_has_receipt(tmp_path, "consumer", "v1", b"r" * 32)
        warm, _, counts = _vm_work(plane, lambda: plane.sync_event_ledger(tmp_path))
        assert warm == hydrated and counts == 0
        # The old writer's six-column frontier replacement intentionally has
        # no count; the next append can safely bootstrap the exact old index.
        with plane.transaction():
            plane._db.execute("INSERT OR REPLACE INTO event_ledgers("
                              "run_dir,st_dev,st_ino,indexed_bytes,mtime_ns,ctime_ns) "
                              "SELECT run_dir,st_dev,st_ino,indexed_bytes,mtime_ns,ctime_ns "
                              "FROM event_ledgers WHERE run_dir=?", (str(tmp_path.resolve()),))
        _append(ledger, (_event(3), _event(1)))
        suffix, _, counts = _vm_work(plane, lambda: plane.sync_event_ledger(tmp_path))
        assert not suffix["rebuilt"] and suffix["indexed_events"] == 3 and counts == 1
        assert _vm_work(plane, lambda: plane.sync_event_ledger(tmp_path))[2] == 0
    finally:
        plane.close()


def test_tail_transaction_rolls_back_cardinality_with_frontier_and_index(tmp_path):
    ledger = tmp_path / "events.jsonl"
    database = tmp_path / "plane.sqlite3"
    _append(ledger, (_event(1),))
    plane = DataPlane(database)
    initial = plane.sync_event_ledger(tmp_path)
    key = str(tmp_path.resolve())
    _append(ledger, (_event(2), _event(3)))
    try:
        with plane.transaction():
            plane._db.execute("CREATE TRIGGER reject_fixture_tail BEFORE INSERT ON event_stream "
                             f"WHEN NEW.event_id='{_event(3)['event_id']}' BEGIN "
                             "SELECT RAISE(ABORT, 'FIXTURE_TAIL_ABORT'); END")
        with pytest.raises(sqlite3.IntegrityError, match="FIXTURE_TAIL_ABORT"):
            plane.sync_event_ledger(tmp_path)
        assert plane._db.execute("SELECT indexed_bytes,indexed_events FROM event_ledgers "
                                 "WHERE run_dir=?", (key,)).fetchone() == (initial["indexed_bytes"], 1)
        assert plane._db.execute("SELECT COUNT(*) FROM event_index WHERE run_dir=?", (key,)).fetchone() == (1,)
        assert plane._db.execute("SELECT COUNT(*) FROM event_stream WHERE run_dir=?", (key,)).fetchone() == (1,)
    finally:
        plane.close()
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("DROP TRIGGER reject_fixture_tail")
    plane = DataPlane(database)
    try:
        resumed, _, counts = _vm_work(plane, lambda: plane.sync_event_ledger(tmp_path))
        assert resumed["indexed_events"] == 3 and counts == 0
        assert resumed["scanned_bytes"] == ledger.stat().st_size - initial["indexed_bytes"]
        assert not resumed["rebuilt"]
        assert plane.sync_event_ledger(tmp_path)["indexed_events"] == 3
    finally:
        plane.close()
