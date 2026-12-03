"""Historical fixed-reference HOW outcomes replay with their original safety credit."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime import state
from bilqis_mlx.runtime.outcomes.observations import apply_outcome, apply_replayed_outcome
from bilqis_mlx.runtime.tests.teacher.outcomes.test_outcome_credit import (
    outcome,
    signed,
    teacher_fixture,
)


def fixed_reference_outcome(parent, *, ordinal=1,
                            schema='bilqis.bamf.teacher-outcome/v3',
                            measured_target=True):
    capability = 'opaque:next'
    value = outcome(parent, ordinal=ordinal)
    measured = [capability, 'peer'] if measured_target else ['peer']
    value['decision'].update(
        reason='PROTECTED_CAPABILITY_REGRESSION',
        retention_protection_plan_sha256='f' * 64,
        baseline_coverage={
            'schema': 'bilqis.mlx.c05-baseline-coverage/v1',
            'epoch_sha256': 'a' * 64,
            'measured_capabilities': measured,
            'unmeasured_capabilities': [] if measured_target else [capability],
            'measured_denominator': len(measured),
            'total_capabilities': 2,
            'group_denominators': [{
                'group': 'Z', 'measured': len(measured), 'total': 2,
            }],
        },
    )
    return signed(
        value,
        schema=schema,
        candidate_evidence=None,
        proposal_id=None,
        scores=[[capability, 1, 3, 6], ['peer', 5, 4, 6]],
        protected_capabilities=['peer'],
        fixed_reference_scores=[[capability, 5, 2, 6], ['peer', 5, 4, 6]],
        fixed_reference_cohort_sha256='e' * 64,
    )


@pytest.mark.parametrize('measured_target, expected_loss', [(True, .5), (False, 1 / 6)])
def test_fixed_reference_v3_credit_preserves_fresh_gain_and_measured_safety(
        measured_target, expected_loss):
    parent = teacher_fixture()
    value = fixed_reference_outcome(parent, measured_target=measured_target)
    credited = apply_outcome(parent, value)
    channel = credited['causal_experiment']
    record = channel['contexts']['opaque:next|MAIN|factory/test']['policy']
    reference = ({'opaque:next': -.5, 'peer': -1 / 6}
                 if measured_target else {'peer': -1 / 6})
    assert record['target_delta_sum'] == pytest.approx(1 / 3)
    assert record['protected_net_delta_sum'] == pytest.approx(sum(reference.values()))
    assert record['worst_protected_loss_sum'] == pytest.approx(expected_loss)
    assert credited['global_stats']['policy']['latest'] == pytest.approx(-expected_loss)
    assert channel['negative_archetypes'][0]['fixed_reference_deltas'] == reference
    assert channel['negative_archetypes'][0]['fixed_reference_cohort_sha256'] == 'e' * 64
    assert apply_outcome(credited, value) == credited
    assert parent == teacher_fixture()


def test_fixed_reference_v3_replays_from_compact_selected_teacher():
    parent = teacher_fixture()
    value = fixed_reference_outcome(parent)
    selected = value.pop('selected_teacher')
    value['selected_teacher_sha256'] = state._fingerprint(selected)
    value['outcome_sha256'] = state._fingerprint(
        {key: item for key, item in value.items() if key != 'outcome_sha256'})
    replayed = apply_replayed_outcome(
        deepcopy(parent), value, lambda teacher, _observation: deepcopy(teacher))
    record = replayed['causal_experiment']['contexts'][
        'opaque:next|MAIN|factory/test']['policy']
    assert record['target_delta_sum'] == pytest.approx(1 / 3)
    assert record['worst_protected_loss_sum'] == pytest.approx(.5)
    assert replayed['global_stats']['policy']['latest'] == pytest.approx(-.5)
    assert apply_replayed_outcome(
        replayed, value, lambda teacher, _observation: deepcopy(teacher)) == replayed
    assert parent == teacher_fixture()


def test_mixed_v2_v3_replay_preserves_ordered_credit_and_idempotence():
    parent = teacher_fixture()
    v2 = signed(outcome(parent, ordinal=1), schema='bilqis.bamf.teacher-outcome/v2')
    after_v2 = apply_outcome(parent, v2)
    v3 = fixed_reference_outcome(after_v2, ordinal=2)
    expected = apply_outcome(after_v2, v3)
    replayed = apply_replayed_outcome(
        deepcopy(parent), v2, lambda teacher, _observation: deepcopy(teacher))
    replayed = apply_replayed_outcome(
        replayed, v3, lambda teacher, _observation: deepcopy(teacher))
    assert replayed == expected
    assert apply_replayed_outcome(
        replayed, v2, lambda teacher, _observation: deepcopy(teacher)) == replayed
    assert apply_replayed_outcome(
        replayed, v3, lambda teacher, _observation: deepcopy(teacher)) == replayed
    assert replayed['how_outcomes']['applied'] == {
        'attempt:1': v2['outcome_sha256'],
        'attempt:2': v3['outcome_sha256'],
    }
    assert parent == teacher_fixture()


def test_mixed_v2_v3_rejection_fold_replays_in_journal_order():
    from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity
    from bilqis_mlx.runtime.outcomes.replay_fold import PORTABLE_TEACHER_AUTHORITY, fold_rejections

    parent = teacher_fixture()
    manifest = 'b' * 64

    def bind_visit(value, visit_id):
        value['teacher_visit'].update(
            generation=71, accepted_manifest_sha256=manifest, visit_id=visit_id)
        value['outcome_sha256'] = state._fingerprint(
            {key: item for key, item in value.items() if key != 'outcome_sha256'})
        return value

    v2 = bind_visit(
        signed(outcome(parent, ordinal=1), schema='bilqis.bamf.teacher-outcome/v2',
               candidate_evidence=None, proposal_id=None),
        'visit:1')
    after_v2 = apply_outcome(parent, v2)
    v3 = bind_visit(fixed_reference_outcome(after_v2, ordinal=2), 'visit:2')

    def rejection_row(value, ordinal, visit_id):
        decision = deepcopy(value['decision'])
        evidence = {
            PORTABLE_TEACHER_AUTHORITY: True,
            'candidate_evidence': None,
            'candidate_optimizer_step': ordinal,
            'retained_optimizer_step': ordinal - 1,
            'decision': decision,
            'retention_reason': decision['reason'],
            'capability': 'opaque:next',
            'visit_id': visit_id,
            'how_outcome': value,
        }
        return ('opaque:next', visit_id, decision['reason'], 'd' * 64, evidence)

    rows = (rejection_row(v2, 1, 'visit:1'), rejection_row(v3, 2, 'visit:2'))
    cache = SimpleNamespace(generation=71, accepted_manifest_sha256=manifest)

    def visit_from_record(record):
        return SimpleNamespace(
            generation=record['generation'],
            accepted_manifest_sha256=record['accepted_manifest_sha256'],
            capability_id=record['capability_id'],
            visit_id=record['visit_id'],
        )

    with patch.object(TeacherVisitIdentity, 'from_record', side_effect=visit_from_record):
        replayed = fold_rejections(
            None, cache, deepcopy(parent), rows,
            lambda _run_dir, _teacher, _observation: None)
        repeated = fold_rejections(
            None, cache, replayed, rows,
            lambda _run_dir, _teacher, _observation: None)
    expected = apply_outcome(after_v2, v3)
    assert replayed == expected
    assert repeated == replayed
    assert replayed['how_outcomes']['applied'] == {
        'attempt:1': v2['outcome_sha256'],
        'attempt:2': v3['outcome_sha256'],
    }
    assert parent == teacher_fixture()


def test_v2_observation_with_fixed_reference_fields_keeps_v2_credit():
    parent = teacher_fixture()
    value = fixed_reference_outcome(parent, schema='bilqis.bamf.teacher-outcome/v2')
    with_reference_fields = apply_outcome(parent, value)
    historical = deepcopy(value)
    historical.pop('fixed_reference_scores')
    historical.pop('fixed_reference_cohort_sha256')
    historical = signed(historical)
    without_reference_fields = apply_outcome(parent, historical)
    assert with_reference_fields['causal_experiment'] == without_reference_fields['causal_experiment']
    assert with_reference_fields['global_stats'] == without_reference_fields['global_stats']


@pytest.mark.parametrize('tamper', [
    'missing_cohort',
    'invalid_protection_plan',
    'mismatched_protected_row',
    'missing_reference_row',
    'wrong_protected_partition',
    'invalid_baseline_coverage',
])
def test_fixed_reference_v3_rejects_inconsistent_signed_evidence(tamper):
    parent = teacher_fixture()
    value = fixed_reference_outcome(parent)
    if tamper == 'missing_cohort':
        value['fixed_reference_cohort_sha256'] = None
    elif tamper == 'invalid_protection_plan':
        value['decision']['retention_protection_plan_sha256'] = None
    elif tamper == 'mismatched_protected_row':
        value['fixed_reference_scores'][1] = ['peer', 5, 5, 6]
    elif tamper == 'missing_reference_row':
        value['fixed_reference_scores'] = value['fixed_reference_scores'][:1]
    elif tamper == 'wrong_protected_partition':
        value['protected_capabilities'] = []
    elif tamper == 'invalid_baseline_coverage':
        value['decision']['baseline_coverage']['measured_denominator'] = 1
    value = signed(value)
    with pytest.raises(BilqisError):
        apply_outcome(parent, value)
