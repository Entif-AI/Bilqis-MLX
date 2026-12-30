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


def test_grad_bootstrap_first_sweep_and_repeat(tmp_path):
    import json
    from bilqis_mlx.presentation.bamf_terminal.dashboard_summary import _refresh_graduation_metadata

    board = SimpleNamespace(state={})
    grades = tmp_path / "generated-grades"
    cert = tmp_path / "grade-certification"

    def write(path, **fields):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(fields))

    def activate(key, previous, capabilities):
        write(grades / "definitions" / f"{key}.json",
              members=[{"capability_id": cap} for cap in capabilities])
        write(grades / "activations" / f"{key}.json", activation_sha256=key,
              predecessor_activation_sha256=previous, definition_sha256=key,
              transition_kind="CERTIFICATION" if previous else "BOOTSTRAP")
        write(grades / "current.json", activation_sha256=key)
        _refresh_graduation_metadata(board, tmp_path)
        return board.state["graduations"]

    a, b, repeat = ("a" * 64, "b" * 64, "c" * 64)
    assert activate(a, None, ["A.EDGE"]) == "0.0.0 / 1.0.0"
    write(cert / "enrollments" / "probe" / "panel.json")
    write(cert / "attempts" / "first" / "attempt.json")
    _refresh_graduation_metadata(board, tmp_path)
    assert board.state["graduations"] == "0.0.1 / 1.0.1"
    assert activate(b, a, ["A.EDGE", "B.NOT"]) == "1.1.1 / 2.1.1"
    write(cert / "attempts" / "again" / "attempt.json")
    assert activate(repeat, b, ["A.EDGE", "B.NOT"]) == "1.1.2 / 2.1.2"
    resumed = SimpleNamespace(state={})
    _refresh_graduation_metadata(resumed, tmp_path)
    assert resumed.state["graduations"] == "0.0.0 / 2.1.2"
