"""Experimental optimizer admission preserves nominal teacher policy (#1750)."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import bilqis_mlx.runtime.atlas_model  # noqa: F401 - completes backbone import cycle
from bilqis_mlx.runtime.atlas_optimizer import AdamWHyperparameters
from bilqis_mlx.runtime.atlas_training_contracts import BamfLearningRowMetadata
from bilqis_mlx.runtime.candidate import execution


@pytest.mark.parametrize('flag,divisor', [(None, 1), ('0', 1), ('1', 3)])
def test_learning_first_optimizer_rate_experiment(monkeypatch, flag, divisor, tmp_path):
    if flag is None:
        monkeypatch.delenv('BILQIS_REDUCED_LEARNING_RATE', raising=False)
    else:
        monkeypatch.setenv('BILQIS_REDUCED_LEARNING_RATE', flag)
    nominal = AdamWHyperparameters(0.0003, (0.9, 0.999), 1e-8, 0.01)
    metadata = object.__new__(BamfLearningRowMetadata)
    object.__setattr__(metadata, 'source_family_id', 'family')
    object.__setattr__(metadata, 'episode_id', 'episode')
    prepared = SimpleNamespace(training_batch=SimpleNamespace(
        delivery_capability='B.IFF', rows=(SimpleNamespace(provenance=metadata),)))
    for key, value in {"capability_id":"B.IFF", "rehearsal":None, "auxiliary_role":None,
                       "source_row_content_sha256":"a"*64, "row_id":"row"}.items():
        object.__setattr__(metadata, key, value)
    candidate = SimpleNamespace(learning_first=True, update_steps=0)
    completed = SimpleNamespace(learning_first=True, update_steps=1)
    gradient = SimpleNamespace(execution=object(), gradients=object())
    parent = SimpleNamespace(topology=object(), extents=object())
    from bilqis_mlx.runtime import learning_diagnostics as diag
    with (diag.session(tmp_path/"student", enabled=True), diag.candidate(),
          patch.object(execution, 'derive_participation_inputs', return_value=(None, None)),
          patch('bilqis_mlx.learning._atlas_candidate.step.learning_first_candidate_step',
                return_value=completed) as admit):
        result = execution._learning_first_admit(parent, None, candidate, gradient, nominal, 1.0, prepared)
        assert result is completed
        diag.finish({"attempt_id":"attempt", "outcome_sha256":"e"*64, "teacher_visit":{},
                     "decision":{}, "attempted_steps":1, "retained_steps":0})
    import json
    file, = (tmp_path/".trainer-learning-diagnostics").glob("student-*.jsonl")
    assert json.loads(file.read_text())["applied_rates"] == [
        {"step":1, "learning_rate":nominal.learning_rate / divisor}]
    actual = admit.call_args.args[4]
    assert actual.learning_rate == nominal.learning_rate / divisor
    assert (actual.betas, actual.eps, actual.weight_decay) == (nominal.betas, nominal.eps, nominal.weight_decay)
    assert nominal.learning_rate == 0.0003
    assert admit.call_args.args[:3] == (candidate, gradient.gradients, (gradient.execution,))
    if divisor == 1:
        assert actual is nominal
