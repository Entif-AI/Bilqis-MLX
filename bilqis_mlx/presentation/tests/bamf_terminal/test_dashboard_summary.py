from types import SimpleNamespace

from bilqis_mlx.presentation.bamf_terminal.curriculum_history import CurriculumHistory
from bilqis_mlx.presentation.bamf_terminal.dashboard_summary import publish_curriculum_summary
from bilqis_mlx.presentation.bamf_terminal.rows import candidate_row


def _visit(before, after, *, outcome="ACCEPTED"):
    return {
        "visit_id": "visit", "capability_id": "A.EDGE", "outcome": outcome,
        "paired_scores": [["A.EDGE", before, after, 6]],
        "reference_context": {"factory_release_sha256": "a" * 64,
                              "rubric_sha256": "b" * 64, "total_capabilities": 2},
    }


def test_top_and_uniform_terminal_ordinal():
    history = CurriculumHistory()
    accepted = _visit(4, 6)
    history.observe(accepted)
    rejected = _visit(6, 3, outcome="REJECTED")
    history.observe(rejected)
    history.observe(_visit(6, 5))
    assert candidate_row(accepted)["attempt"] == 1
    assert candidate_row(rejected)["attempt"] == 2
    board = SimpleNamespace(state={})
    rows = [{"family": "A.EDGE", "after": "5/6", "outcome": "RETAINED PAIR"}]
    publish_curriculum_summary(board, history.view(()), rows)
    assert rows[0]["best"] == "6/6"
    assert board.state["_bamf_caps"] == 2
    assert board.state["_bamf_student_latest"] == "5/6 OBS~ 1/2"
    assert board.state["_bamf_student_best"] == "5/6 OBS~ 1/2"
    rows[0]["after"] = "4/6"
    publish_curriculum_summary(board, history.view(()), rows)
    assert board.state["_bamf_student_best"] == "5/6 OBS~ 1/2"


def test_existing_numerical_reporting_values_are_not_discarded():
    from bilqis_mlx.presentation.bamf_terminal.rows import teacher_row
    visit = _visit(3, 4)
    visit.update(loss_total=0.25, gradient_norm=0.5, reward=0.75, credit=0.75)
    row = candidate_row(visit)
    assert row["loss"] == "0.250"
    assert row["gradient"] == "0.500"
    assert row["reward"] == "0.750"
    assert teacher_row(visit)["credit"] == "0.750"
