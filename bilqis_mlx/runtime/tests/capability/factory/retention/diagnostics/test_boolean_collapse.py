"""Balanced candidate answers trigger a diagnostic only after a sustained streak."""
import json
from types import SimpleNamespace as Record

import pytest

from bilqis_mlx.runtime.retention import boolean_collapse as monitor


def panel(root, answers, *, run="test", gold="TFTFTF"):
    def typed(value):
        return Record(type_name="Boolean", value=value == "T", state=monitor.ValueState.VALUE)
    cases = tuple(Record(case_id=str(i), gold=typed(v)) for i, v in enumerate(gold))
    results = tuple(Record(answer=typed(v)) for v in answers)
    monitor.observe_boolean_collapse(
        Record(run_id=run, _run_dir=root, generation=30), "A.EDGE",
        Record(cohort=Record(cases=cases), results=results, generation_digest="student"))


@pytest.mark.parametrize("answer", ["T", "F"])
def test_collapsed_run_warns_once_and_saves_evidence(tmp_path, capsys, answer):
    path = tmp_path / "boolean-collapse.json"
    for _ in range(monitor.WINDOW - 1):
        panel(tmp_path, answer * 6)
    assert not path.exists()
    for _ in range(3):
        panel(tmp_path, answer * 6)
    assert capsys.readouterr().err.count("WARNING") == 1
    report = json.loads(path.read_text())
    assert report["answer"] == (answer == "T")
    assert len(report["panels"]) == monitor.WINDOW


def test_change_of_run_direction_balance_or_diversity_resets(tmp_path, capsys):
    for _ in range(monitor.WINDOW - 1):
        panel(tmp_path, "FFFFFF")
    panel(tmp_path, "FFFFFF", run="other")
    for _ in range(monitor.WINDOW - 1):
        panel(tmp_path, "FFFFFF")
    panel(tmp_path, "TTTTTT")
    for _ in range(monitor.WINDOW - 2):
        panel(tmp_path, "TTTTTT")
    panel(tmp_path, "TTTTTT", gold="TTTTTT")
    for _ in range(monitor.WINDOW - 1):
        panel(tmp_path, "TTTTTT")
    panel(tmp_path, "TTFFTT")
    panel(tmp_path, "TTTTTT")
    assert not capsys.readouterr().err


def test_capture_failure_is_advisory(tmp_path, capsys):
    for _ in range(monitor.WINDOW):
        panel(tmp_path / "absent", "TTTTTT")
    assert "unavailable" in capsys.readouterr().err
