"""Cadence v4 keeps only compact, exact dedupe fingerprints outside its hot payload."""
import hashlib
import json
from unittest.mock import patch

import pytest

from bilqis_mlx.data_plane import DataPlane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime import active_grade_cadence_replay as replay
from bilqis_mlx.runtime.tests.teacher.priority.cadence.test_active_grade_cadence_replay import (
    _cadence, _pointer, _student,
)


def _accepted(parent_generation, manifest, cadence):
    return {
        "event": "BAMF_C16_3_ACCEPTED", "parent_generation": parent_generation,
        "accepted_manifest_sha256": manifest, "capability": "cap", "cadence": cadence,
    }


def _append(ledger, event):
    with ledger.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")


@pytest.mark.parametrize("count", (16, 32, 64))
def test_v3_migration_indexes_history_once_and_ignores_exact_delayed_duplicates(tmp_path, count):
    (tmp_path / "bamf-state.json").write_text("{}")
    ledger = tmp_path / "events.jsonl"
    _append(ledger, {"event": "OTHER"})
    database = tmp_path / "plane.sqlite3"
    plane = DataPlane(database)
    cadence = _cadence()
    events = [_accepted(i, f"{i + 1:064x}", cadence) for i in range(count)]
    old_anchor = _pointer(count, "b" * 64, parent=f"{count:064x}")
    old_student = _student(count, manifest_parent=f"{count:064x}", outbox=(events[-1],))
    tail = plane.indexed_event_tail(tmp_path)
    # V3 sometimes removed the current outbox key on delivery. The accepted
    # anchor must still prevent double credit and seed its missing fingerprint.
    plane.remember_event_projection(
        tmp_path, replay._PROJECTION_KEY, replay._PREVIOUS_PROJECTION_SCHEMA,
        tail["ledger_identity"], tail["indexed_bytes"], {
            "schema": replay._PREVIOUS_PROJECTION_SCHEMA,
            "run_id": "run", "accepted_generation": count,
            "accepted_manifest_sha256": "b" * 64, "accepted_acceptance_sha256": "f" * 64,
            "attempts": [[cadence, "cap", "RETAINED"]],
            "seen_accepted_events": [replay._canonical(event) for event in events[:-1]],
        })
    with patch.object(replay, "_current_accepted", return_value=(old_anchor, old_student)), patch(
            "bilqis_mlx.data_plane.data_plane", return_value=plane), patch.object(
                replay, "_accepted_chain", side_effect=AssertionError("full replay")):
        assert replay.authenticated_cadence_attempts(tmp_path) == ((cadence, "cap", "RETAINED"),)
        state = plane.event_projection_state(tmp_path, replay._PROJECTION_KEY, replay._PROJECTION_SCHEMA)
        assert "seen_accepted_events" not in state["payload"]
        assert len(json.dumps(state["payload"], separators=(",", ":")).encode()) <= 4096
        for event in events:
            assert plane.event_projection_has_receipt(
                tmp_path, replay._PROJECTION_KEY, replay._PROJECTION_SCHEMA,
                hashlib.sha256(replay._canonical(event).encode()).digest())
        with patch.object(plane, "remember_event_projection", wraps=plane.remember_event_projection) as store, patch.object(
                replay, "_canonical", wraps=replay._canonical) as canonical, patch.object(
                plane, "event_projection_has_receipt", wraps=plane.event_projection_has_receipt) as lookup:
            for _ in range(8):
                assert replay.authenticated_cadence_attempts(tmp_path) == ((cadence, "cap", "RETAINED"),)
            store.assert_not_called()
            canonical.assert_not_called()
            lookup.assert_not_called()
    plane.close()

    _append(ledger, events[0])
    _append(ledger, events[-1])
    _append(ledger, events[-1])
    new_cadence = _cadence()
    accepted = _accepted(count, "b" * 64, new_cadence)
    _append(ledger, accepted)
    _append(ledger, accepted)
    next_pointer = _pointer(count + 1, "c" * 64, parent="b" * 64)
    next_student = _student(count + 1, manifest_parent="b" * 64, outbox=(accepted,))
    cold = DataPlane(database)
    try:
        with patch.object(replay, "_current_accepted", return_value=(next_pointer, next_student)), patch(
                "bilqis_mlx.data_plane.data_plane", return_value=cold), patch.object(
                    replay, "_accepted_chain", side_effect=AssertionError("full replay")):
            attempts = replay.authenticated_cadence_attempts(tmp_path)
            assert attempts == ((cadence, "cap", "RETAINED"), (new_cadence, "cap", "RETAINED"))
            assert replay.authenticated_cadence_attempts(tmp_path) == attempts

            _append(ledger, {**events[-1], "capability": "forged"})
            with pytest.raises(BilqisError) as failure:
                replay.authenticated_cadence_attempts(tmp_path)
            assert failure.value.context["reason"] == replay._REBUILD_REQUIRED
    finally:
        cold.close()
