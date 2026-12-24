"""Ordinary durable rejection checkpoints scale with the journal, not its prefixes."""
from bilqis_mlx.runtime.priority_rejection_projection import RejectionProjection
from bilqis_mlx.runtime.priority_rejection_projection_state import SCHEMA, encode
from bilqis_mlx.runtime.tests.teacher.priority.rejection_projection.rejection_projection_support import (
    CountingPlane, _record,
)


class CheckpointPlane(CountingPlane):
    def __init__(self, root):
        super().__init__(root)
        self.writes = []

    def remember_event_projection(self, run_dir, key, schema, identity, offset, payload):
        self.writes.append(len(payload["rows"]))
        super().remember_event_projection(run_dir, key, schema, identity, offset, payload)


def _validate(event):
    if event["event"] != "BAMF_CANDIDATE_REJECTED":
        return None
    ordinal = event["ordinal"]
    receipt = f"{ordinal:064x}"
    return (
        receipt, ("B.OR", str(ordinal), "REJECT", receipt), ordinal, ordinal, (),
        {"_portable_teacher_authority_verified": event["portable"]},
    )


def _invalid(reason):
    raise AssertionError(reason)


def _append(root, ordinal, *, portable=True):
    _record(root, {
        "event": "BAMF_CANDIDATE_REJECTED", "generation": 2,
        "ordinal": ordinal, "portable": portable,
    })


def _refresh(projection, root, plane, *, strict=False):
    return projection.refresh(
        root, "test", plane, _validate, _invalid,
        rejection_generation=None if strict else 2)


def test_portable_checkpoint_writes_are_amortized_and_cold_tail_is_recovered(tmp_path):
    plane = CheckpointPlane(tmp_path)
    hot = RejectionProjection()

    for ordinal in range(1, 64):
        _append(tmp_path, ordinal)
        assert len(_refresh(hot, tmp_path, plane)) == ordinal

    assert plane.writes == [1, 2, 4, 8, 16, 32]
    assert sum(plane.writes) < 2 * len(hot.rows)
    saved = plane.event_projection_state(tmp_path, "test", SCHEMA)
    assert len(saved["payload"]["rows"]) == 32
    # A non-rejection append must not serialize a growing projection.
    _record(tmp_path, {"event": "BAMF_RUN_STOPPED", "generation": 2})
    assert len(_refresh(hot, tmp_path, plane)) == 63
    assert plane.writes[-1] == 32

    plane.restart_events()
    cold = RejectionProjection()
    assert len(_refresh(cold, tmp_path, plane)) == 63
    assert plane.tails[-1]["event_count"] == 31
    assert encode(cold) == encode(hot)
    assert plane.writes[-1] == 32

    _append(tmp_path, 64)
    assert len(_refresh(cold, tmp_path, plane)) == 64
    assert plane.writes == [1, 2, 4, 8, 16, 32, 64]
    assert sum(plane.writes) < 2 * len(cold.rows)
    assert cold.pressure("B.OR") == ({"REJECT": 64}, 64)
    assert cold.recency() == (64, {"B.OR": 64})
    plane.events.close()


def test_legacy_and_strict_checkpoint_persistence_stay_eager(tmp_path):
    plane = CheckpointPlane(tmp_path)
    hot = RejectionProjection()
    for ordinal in range(1, 5):
        _append(tmp_path, ordinal)
        _refresh(hot, tmp_path, plane)
    assert plane.writes == [1, 2, 4]

    _append(tmp_path, 5, portable=False)
    _refresh(hot, tmp_path, plane)
    assert plane.writes[-1] == 5

    _append(tmp_path, 6)
    _refresh(hot, tmp_path, plane, strict=True)
    assert plane.writes[-1] == 6
    plane.events.close()
