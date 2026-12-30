"""Missing legacy witnesses must not derail an ordinary cold cadence resume."""
import hashlib
import json
import zlib
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.data_plane import DataPlane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime import active_grade_cadence_replay as replay, checkpoint_outbox
from bilqis_mlx.runtime import priority_rejection_replay as rejection_replay
from bilqis_mlx.runtime.bamf_bundle.records import canonical
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode


def _legacy_event(plane, generation, manifest, *, missing_authority=False,
                  missing_receipt=False, digest_drift=False):
    evidence = {
        "schema": "bilqis.bamf.c16.3-rejection/v2", "capability": "cap",
        "cadence": {"authorized_capability_ids": ["cap"]},
        "visit_id": f"visit:{generation}", "retention_reason": "NO_MEASURABLE_TARGET_GAIN",
        "candidate_optimizer_step": 12, "retained_optimizer_step": 11,
    }
    identity = {"run_id": "run", "generation": generation,
                "student_manifest_sha256": manifest}
    raw = canonical({"schema": "bilqis.mlx.bamf-rejection-authority/v1",
                     **identity, "optimizer_step": 11, "evidence": evidence})
    digest = "0" * 64 if digest_drift else hashlib.sha256(raw).hexdigest()
    event = checkpoint_outbox.with_delivery_outbox(
        {"run_id": "run", "generation": generation}, ({
            "event": "BAMF_CANDIDATE_REJECTED", "generation": generation,
            "student_manifest_sha256": manifest, "optimizer_step": 11,
            "evidence": evidence, "rejection_authority_sha256": digest,
        },))["delivery_outbox"][0]
    receipt_raw = canonical({"schema": "bilqis.mlx.bamf-rejection-receipt/v1",
                             **identity, "event": event})
    if not missing_authority:
        plane.put_object(digest, raw)
    if not missing_receipt:
        plane.put_object(hashlib.sha256(receipt_raw).hexdigest(), receipt_raw)
    return event


@pytest.fixture
def cold_run(tmp_path, monkeypatch):
    (tmp_path / "bamf-state.json").write_text("{}", encoding="utf-8")
    plane = DataPlane(tmp_path / "plane.sqlite3")
    chain = {g: (SimpleNamespace(run_id="run", generation=g, optimizer_step=11,
                                correction_frontier={}, outbox=(),
                                parent_manifest_sha256="a" * 64 if g else None), m * 64)
             for g, m in ((0, "a"), (1, "b"))}
    student, manifest = chain[1]
    pointer = {"manifest_sha256": manifest, "acceptance_sha256": "f" * 64}
    monkeypatch.setattr(replay, "_accepted_chain", lambda root: chain)
    monkeypatch.setattr(replay, "_current_accepted", lambda root: (pointer, student))
    monkeypatch.setattr(rejection_replay, "data_plane", lambda: plane)
    with patch("bilqis_mlx.data_plane.data_plane", return_value=plane):
        yield tmp_path, plane
    plane.close()


def _journal(root, *events):
    (root / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))


@pytest.mark.parametrize("missing_authority", [True, False])
def test_cold_ordinary_replay_omits_missing_history_and_preserves_current(cold_run, caplog,
                                                                      missing_authority):
    root, plane = cold_run
    old = _legacy_event(plane, 0, "a" * 64, missing_authority=missing_authority,
                        missing_receipt=True)
    current = _legacy_event(plane, 1, "b" * 64)
    _journal(root, old, current)
    with evidence_mode(strict=False):
        expected = ((current["evidence"]["cadence"], "cap", "REJECTED"),)
        assert replay.rebuild_authenticated_cadence_attempts(root) == expected
        assert replay._authenticated_cadence_attempts(root, None) == expected
    state = plane.event_projection_state(root, replay._PROJECTION_KEY, replay._PROJECTION_SCHEMA)
    assert state["payload"]["missing_historical_attempts"] == 1
    assert "omitted 1 historical terminal attempt" in caplog.text
    with evidence_mode(strict=True), pytest.raises(BilqisError) as caught:
        replay._authenticated_cadence_attempts(root, None)
    assert caught.value.context["reason"] == replay._REBUILD_REQUIRED


@pytest.mark.parametrize("generation,strict,digest_drift,reason", [
    (1, False, False, "BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID"),
    (0, True, False, "BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID"),
    (0, False, True, "BAMF_PRIORITY_REJECTION_AUTHORITY_DRIFT"),
])
def test_current_strict_or_digest_drift_still_blocks(cold_run, generation, strict,
                                                    digest_drift, reason):
    root, plane = cold_run
    event = _legacy_event(plane, generation, ("b" if generation else "a") * 64,
                          missing_authority=True, missing_receipt=True, digest_drift=digest_drift)
    _journal(root, event)
    with evidence_mode(strict=strict), pytest.raises(BilqisError) as caught:
        replay.rebuild_authenticated_cadence_attempts(root)
    assert caught.value.context["reason"] == reason
    assert plane.event_projection_state(root, replay._PROJECTION_KEY, replay._PROJECTION_SCHEMA) is None


def test_corruption_is_not_missing_history(cold_run):
    root, plane = cold_run
    event = _legacy_event(plane, 0, "a" * 64)
    _journal(root, event)
    digest = event["rejection_authority_sha256"]
    with plane.transaction():
        plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (digest,))
        plane._db.execute(
            "INSERT INTO objects(sha256,payload,raw_bytes) VALUES(?,?,?)",
            (digest, zlib.compress(b"corrupted witness"), len(b"corrupted witness")))
    with evidence_mode(strict=False), pytest.raises(BilqisError) as caught:
        replay.rebuild_authenticated_cadence_attempts(root)
    assert caught.value.context["reason"] == "BAMF_PRIORITY_REJECTION_AUTHORITY_INVALID"
