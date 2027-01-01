"""Teacher productivity observations are scoped to their actual readout regime."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bilqis_mlx.presentation.bamf_terminal.rows import teacher_row


def _event(regime, *, before=3, after=3, accepted=False, policy="old-success",
             capability="A.PARENT", phase="MAIN", curriculum="A-stage",
             release="a" * 64, rubric="b" * 64, ordinal=1, measured=True):
    how = {
        "decision": {"decision": "PROVISIONAL" if accepted else "REJECT"},
        "readout_regime": regime, "effective_policy_key": policy,
        "context": {"phase": phase, "grade": "A", "curriculum_scope": curriculum,
                    "factory_release_sha256": release, "rubric_sha256": rubric},
        "scores": [[capability, before, after, 6]] if measured else [],
    }
    envelope = {"capability": capability, "selected_policy_key": policy,
                "how_outcome": how, "visit_id": f"visit-{ordinal}",
                "rejection_attempt_ordinal": ordinal, "candidate_optimizer_step": ordinal}
    event = ({"event": "BAMF_C16_3_ACCEPTED", "event_id": f"receipt-{ordinal}", **envelope}
             if accepted else {"event": "BAMF_CANDIDATE_REJECTED", "event_id": f"receipt-{ordinal}",
                               "evidence": envelope})
    return event



def _durable(regime, **kwargs):
    from bilqis_mlx.presentation.bamf_terminal.source import _durable_visit
    return _durable_visit(_event(regime, **kwargs), "student")

class ReadoutRegimeEvidenceTests(unittest.TestCase):
    def test_historical_policy_evidence_is_not_current_regime_productivity(self):
        visit = {
            "capability_id": "A.PARENT", "outcome": "REJECTED", "visit_index": 1,
            "selected_policy_key": "old-success", "retention_decision": "REJECT",
            "retention_phase": "MAIN",
            "retention_target": {"state": "MEASURED", "before": 3, "after": 3, "total": 6},
            "teacher_policy_evidence_before": {"schema": "bilqis.bamf.teacher-policy-evidence/v1",
                                               "evidence_level": "EXACT_CONTEXT",
                                               "effective_policy_key": "old-success",
                                               "trials": 47, "retained": 10,
                                               "retention_probability": 10 / 47},
        }
        row = teacher_row(visit, {})
        assert row["p_ret"] == "21.3%"
        assert row["health"] == "HIST PROD"
        assert row["regime_outcomes"] == "N/M"

    def test_readout_regime_is_versioned_and_distinguishes_actual_head_mode(self):
        from bilqis_mlx.learning.readout_regime import current_readout_regime, readout_regime_id
        with patch.dict("os.environ", {"BILQIS_FROZEN_SEMANTIC_HEAD": "0"}):
            ordinary = current_readout_regime()
            assert ordinary == current_readout_regime()
        assert readout_regime_id(ordinary) == ordinary["regime_sha256"]
        with patch.dict("os.environ", {"BILQIS_FROZEN_SEMANTIC_HEAD": "1"}):
            frozen = current_readout_regime()
        assert frozen["semantic_head_frozen"] and not ordinary["semantic_head_frozen"]
        assert readout_regime_id(frozen) != readout_regime_id(ordinary)
        assert readout_regime_id({**ordinary, "semantic_head_frozen": True}) is None
        assert readout_regime_id(None) is None

    def test_readout_owner_source_change_partitions_regime_and_absence_is_unknown(self):
        from bilqis_mlx.learning import readout_regime
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in readout_regime._SOURCE_OWNERS:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"source")
            first = readout_regime._digest_sources(root)
            (root / readout_regime._SOURCE_OWNERS[0]).write_bytes(b"changed")
            second = readout_regime._digest_sources(root)
            assert first != second
        with patch.object(readout_regime, "_readout_source_digest", return_value=first):
            a = readout_regime.current_readout_regime()
        with patch.object(readout_regime, "_readout_source_digest", return_value=second):
            b = readout_regime.current_readout_regime()
        assert readout_regime.readout_regime_id(a) != readout_regime.readout_regime_id(b)
        with patch.object(readout_regime, "_readout_source_digest", return_value=None):
            assert readout_regime.current_readout_regime() is None

    def test_durable_readout_scope_counts_gain_and_retention_independently(self):
        from bilqis_mlx.learning.readout_regime import current_readout_regime
        from bilqis_mlx.presentation.bamf_terminal.live_observation import _overlay_visit
        with patch.dict("os.environ", {"BILQIS_FROZEN_SEMANTIC_HEAD": "0"}):
            regime = current_readout_regime()
        prefix = regime["regime_sha256"][:8]
        history, current = {}, {}

        def row(visit):
            return teacher_row(visit, history, current)["regime_outcomes"]

        # Untagged legacy evidence must not supply a current-regime count.
        assert row(_durable(None, before=1, after=6, accepted=True)) == "N/M"
        assert row(_durable(regime, ordinal=2)) == f"{prefix} G0/1 R0/1"
        # Positive learning signal can fail independent retention protection.
        assert row(_durable(regime, after=4, ordinal=3)) == f"{prefix} G1/2 R0/2"
        assert row(_durable(regime, after=4, accepted=True, ordinal=4)) == f"{prefix} G2/3 R1/3"
        assert row(_durable(regime, measured=False, ordinal=5)) == f"{prefix} G2/3 R1/4"
        for offset, variant in enumerate(({"policy": "distinct"}, {"capability": "B.AND"},
                                         {"phase": "RECOVERY"}, {"curriculum": "B-stage"},
                                         {"release": "c" * 64}, {"rubric": "d" * 64}), 6):
            assert row(_durable(regime, ordinal=offset, **variant)) == f"{prefix} G0/1 R0/1"
        with patch.dict("os.environ", {"BILQIS_FROZEN_SEMANTIC_HEAD": "1"}):
            frozen = current_readout_regime()
        assert row(_durable(frozen, ordinal=12)) == f"{frozen['regime_sha256'][:8]} G0/1 R0/1"
        assert row(_durable({**regime, "semantic_head_frozen": True}, ordinal=13)) == "N/M"
        # Live telemetry must not overwrite durable scope, measured target or outcome.
        durable = _durable(regime, ordinal=14)
        live = {"teacher_outcome_scope": {**durable["teacher_outcome_scope"],
                                          "regime": frozen["regime_sha256"],
                                          "target": {"before": 0, "after": 6, "total": 6}},
                "outcome": "ACCEPTED", "_durable_terminal_history": False}
        assert row(_overlay_visit(durable, live)) == f"{prefix} G2/4 R1/5"
        assert row({**durable, "_durable_terminal_history": False}) == "N/M"

    def test_dashboard_projection_deduplicates_terminal_observations_on_redraw(self):
        from bilqis_mlx.learning.readout_regime import current_readout_regime
        from bilqis_mlx.presentation.school_telemetry import LETTER_TABLES, SchoolTelemetry
        from bilqis_mlx.presentation.spiral_dashboard import Dashboard
        regime = current_readout_regime()
        prefix = regime["regime_sha256"][:8]
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "bamf-state.json").write_text(json.dumps({"run_id": "student", "generation": 0}))
            events = (_event(None, accepted=True, ordinal=1),
                      _event(regime, after=4, ordinal=2),
                      _event(regime, after=4, accepted=True, ordinal=3))
            (run / "events.jsonl").write_text("\n".join(json.dumps(event) for event in events) + "\n")
            board = Dashboard(stream=io.StringIO(), tables=LETTER_TABLES,
                              clock=lambda: 1000., compact_header=True, show_all_panels=True)
            board.school_telemetry = SchoolTelemetry(board, active_grades=("A",))
            board.grade_program = ("A",)
            board.log_hint = str(run / "events.jsonl")
            board.draw()
            expected = ["N/M", f"{prefix} G1/1 R0/1", f"{prefix} G2/2 R1/2"]
            assert [row["regime_outcomes"] for row in board.rows["SOUP & TEACHER"]] == expected
            board.draw()
            assert [row["regime_outcomes"] for row in board.rows["SOUP & TEACHER"]] == expected
            assert "REGIME G/R" in board.render(width=300, height=38)
