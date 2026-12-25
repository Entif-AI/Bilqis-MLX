"""Optional HOW recovery cannot halt ordinary training or invent credit."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity
from bilqis_mlx.runtime import state
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.outcomes.observations import UnreplayableTeacherSelection, apply_outcome
from bilqis_mlx.runtime.outcomes.replay_fold import PORTABLE_TEACHER_AUTHORITY, fold_rejections
from bilqis_mlx.runtime.tests.teacher.outcomes.test_outcome_credit import outcome, teacher_fixture


def _row(teacher, ordinal, *, unavailable=False):
    observation = outcome(teacher, ordinal)
    visit = observation['teacher_visit']
    visit.update(generation=7, visit_id=f'visit:{ordinal}')
    observation.update(candidate_evidence=None, proposal_id=None)
    if unavailable:
        observation.pop('selected_teacher')
        observation['selected_teacher_sha256'] = '0' * 64
    observation['outcome_sha256'] = state._fingerprint({
        name: value for name, value in observation.items() if name != 'outcome_sha256'})
    evidence = {
        PORTABLE_TEACHER_AUTHORITY: True, 'candidate_evidence': None,
        'candidate_optimizer_step': ordinal, 'retained_optimizer_step': ordinal - 1,
        'decision': observation['decision'], 'how_outcome': observation,
    }
    return (visit['capability_id'], visit['visit_id'], observation['decision']['reason'],
            'd' * 64, evidence)


def test_unavailable_teacher_replay_preserves_evidence_and_continues(tmp_path, caplog):
    teacher = teacher_fixture()
    failed, valid = _row(teacher, 1, unavailable=True), _row(teacher, 2)
    rows = (failed, valid)
    original = deepcopy(rows)
    expected = apply_outcome(teacher, valid[-1]['how_outcome'])
    cache = SimpleNamespace(generation=7, accepted_manifest_sha256='b' * 64)

    def unavailable(*_args):
        raise UnreplayableTeacherSelection()

    with patch.object(TeacherVisitIdentity, 'from_record', side_effect=lambda row: SimpleNamespace(**row)):
        with evidence_mode(strict=False):
            result = fold_rejections(tmp_path, cache, teacher, rows, unavailable)
        with evidence_mode(strict=True), pytest.raises(UnreplayableTeacherSelection):
            fold_rejections(tmp_path, cache, teacher, rows, unavailable)

    assert result == expected
    assert teacher == teacher_fixture()
    assert rows == original
    assert 'TEACHER_SELECTION_REPLAY_UNAVAILABLE' in caplog.text
    assert 'visit:1' in caplog.text
    assert not list(tmp_path.iterdir())
