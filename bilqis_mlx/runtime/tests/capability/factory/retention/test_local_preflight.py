"""Prospective assessment behavior with deterministic complete-solver fixtures."""
from dataclasses import replace
from types import SimpleNamespace as N
from unittest.mock import Mock

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning.teacher_visit_identity import TeacherVisitIdentity
from bilqis_mlx.runtime import factory_retention_owner as owner
from bilqis_mlx.runtime import accepted_priority_visit_contracts as priority
from bilqis_mlx.runtime.baseline.lifecycle import BaselineLedger, BaselineMeasurement
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.retention import local_preflight as pre
from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import _cases, _solver, PARENT


def _fixture(monkeypatch, measured, perfect, *, strict=False):
    cases, contexts = _cases('target', 'grade', pre.C05_PROBE_EACH, 'fresh')
    rows = tuple({'id': c.case_id, 'capability': 'target',
                  'source_family_id': 'family', 'episode_id': c.case_id} for c in cases)
    plan = N(digest='1'*64, rubric_sha256='2'*64, source_sha256='3'*64,
             policy_epoch_sha256='4'*64, evidence_stage='FOUNDATION_ACQUISITION')
    target = N(target_capability_id='target', target_grade_id='grade',
               evaluated_capability_ids=('target',), protected_capability_ids=(),
               comparison_scope_sha256='5'*64)
    release = N(release_sha256='6'*64, semantic_catalog_sha256='7'*64)
    parent = N(run_id='run', generation=1, retained_state=N(optimizer_step=4),
               baseline_evidence=None, correction_frontier={}, evaluation_contract={})
    cache = N(accepted_manifest_sha256='8'*64, generation_binding=PARENT,
              _candidate_identity_sha256='9'*64, source_authority_registry_sha256=None)
    epoch = pre.comparison_epoch(release, plan, target, cases, parent, cache)
    if measured:
        parent.baseline_evidence = BaselineLedger((BaselineMeasurement(
            epoch.identity('target'), 'run', 1, 'a'*64, 'b'*64, 'c'*64),)).to_record()
    identity = TeacherVisitIdentity('d'*64, 1, 1, '8'*64, 'e'*64, 0,
                                    '9'*64, 0, 'cursor', 'target', 'policy')
    cadence = {'phase_sha256': 'f'*64, 'run_id': 'run', 'cadence_sha256': 'a'*64,
               'authorized_capability_ids': ['target']}
    selection = N(status='TEACHER_SELECTED', visit=N(identity=identity),
                  offer=N(capability_id='target', source_seed=37, source_each=len(rows),
                          rows=lambda: rows))
    monkeypatch.setattr(priority, 'require_priority_cadence_authorization', lambda _: N(
        authorized_capability_ids=('target',), to_record=lambda: cadence))
    monkeypatch.setattr(owner, 'bind_current_retention_protection_plan', Mock())
    monkeypatch.setattr(owner, 'bind_current_retention_source_rows', Mock())
    monkeypatch.setattr(owner, 'require_current_retention_source_rows', lambda *_: (
        plan, target, (('target', 2, rows),)))
    monkeypatch.setattr(pre, 'factory_evaluation_case_from_source', lambda _, row, **kw: next(
        c for c in cases if c.case_id == row['id']))
    monkeypatch.setattr(pre, '_instruments', lambda *a, **kw: tuple(N(case=c) for c in cases))
    solver = Mock(return_value=(_solver(contexts, {c.case_id for c in cases[:len(cases) if perfect else 1]}), PARENT))
    monkeypatch.setattr(pre, 'factory_complete_solver', solver)
    source = N(release=release, draw_rows=Mock(side_effect=AssertionError('target must not redraw')),
               draw_bound_rows=Mock(return_value=(rows, N(content_sha256='b'*64))),
               _accepted_feature_context=N(features=N(semantic_release='7'*64)))
    with evidence_mode(strict=strict):
        issued = pre.prepare_factory_target_preflight(source, parent, cache, 'artifact', selection, 1)
    return issued, parent, cache, release, plan, target, solver


@pytest.mark.parametrize('measured,perfect,skip', [(True, True, True), (False, True, False), (True, False, False)])
def test_only_measured_perfect_target_skips(monkeypatch, measured, perfect, skip):
    issued, parent, cache, release, plan, target, solver = _fixture(monkeypatch, measured, perfect)
    assert issued.skip is skip
    assert solver.call_count == 1
    if not skip:
        cohort = replace(issued.assessment.cohort, training_family_ids=('delivered',),
                         training_episode_ids=('delivered-episode',))
        reused = pre.reuse_parent_assessment(issued, parent, cache, release, plan, target,
                                            cohort, issued.coverage)
        assert reused.results == issued.assessment.results
        assert reused.cohort == cohort
        assert solver.call_count == 1
        with pytest.raises(BilqisError):
            pre.reuse_parent_assessment(issued, parent, cache, release, plan, target,
                                        replace(cohort, rubric_sha256='0'*64), issued.coverage)


def test_unissued_preflight_token_fails(monkeypatch):
    issued, *_ = _fixture(monkeypatch, True, False)
    with pytest.raises(BilqisError):
        pre.require_preflight(replace(issued))


def _skip_replay_fixture(monkeypatch, tmp_path):
    from contextlib import nullcontext
    from bilqis_mlx.data_plane import DataPlane
    from bilqis_mlx.runtime import active_grade_cadence_custody, active_grade_cadence_replay
    from bilqis_mlx.runtime.bamf_bundle.publication import preflight as journal

    issued, parent, cache, _, _, _, _ = _fixture(monkeypatch, True, True)
    parent.run_identity = N(digest=issued.visit.run_identity_sha256, run_seed=1)
    parent.teacher_state = {'next_seed': 0, 'cursor': 'cursor'}
    parent.parent_manifest_sha256 = 'a'*64
    parent.outbox = ()
    parent.retained_state.custody = N(manifest_sha256=cache.accepted_manifest_sha256)
    pointer = {'run_id': 'run', 'generation': 1,
               'manifest_sha256': cache.accepted_manifest_sha256,
               'acceptance_sha256': 'b'*64}
    (tmp_path / 'bamf-state.json').write_text('{}')
    plane = DataPlane(tmp_path / 'plane.sqlite3')
    monkeypatch.setattr('bilqis_mlx.data_plane.data_plane', lambda: plane)
    monkeypatch.setattr(journal, 'data_plane', lambda: plane)
    monkeypatch.setattr('bilqis_mlx.learning._atlas_candidate.identity_binding.'
                        'candidate_identity_for_canonical_consumer', lambda _: '9'*64)
    monkeypatch.setattr(journal, '_pointer_lock', lambda _: nullcontext())
    monkeypatch.setattr(journal, '_read_pointer', lambda _: pointer)
    monkeypatch.setattr(journal, '_live_bundle_manifest', lambda *_: {'optimizer': {'step': 4}})
    monkeypatch.setattr(active_grade_cadence_custody, 'read_current_cadence',
                        lambda _: N(cadence_sha256='a'*64))
    monkeypatch.setattr(active_grade_cadence_replay, '_accepted_chain',
                        lambda _: {1: (parent, cache.accepted_manifest_sha256)})
    monkeypatch.setattr(active_grade_cadence_replay, '_current_accepted',
                        lambda _: (pointer, parent))
    return issued, parent, cache, plane, journal, active_grade_cadence_replay


def _historical_skip_parent(parent):
    from bilqis_mlx.runtime.bamf_bundle.feature.historical_custody import HistoricalBamfBundle
    return HistoricalBamfBundle(
        manifest={"run_id": parent.run_id, "generation": parent.generation,
                  "optimizer": {"step": parent.retained_state.optimizer_step}},
        topology=None, extents=None, provenance=None, optimizer_hyperparameters=None,
        records={"outbox": [], "teacher_state": parent.teacher_state,
                 "correction_frontier": parent.correction_frontier,
                 "evaluation_contract": parent.evaluation_contract,
                 "baseline_evidence": parent.baseline_evidence},
        run_identity=parent.run_identity, accepted_candidate_identity_sha256='9'*64)


def _authenticated_historical_skip(journal, event, parent, manifest):
    historical = _historical_skip_parent(parent)
    assert journal.authenticate_perfect_target_skip(
        event, historical, manifest)['parent_correct'] == pre.C05_PROBE_EACH
    for foreign in (None, '0'*64):
        with pytest.raises(BilqisError):
            journal.authenticate_perfect_target_skip(
                event, replace(historical, accepted_candidate_identity_sha256=foreign),
                manifest)
    return historical


def _assert_missing_teacher_witness_policy(monkeypatch, tmp_path, plane, journal, replay, event, parent, historical, manifest):
    with pytest.raises(BilqisError):
        journal.authenticate_perfect_target_skip(
            event, parent, manifest)
    with pytest.raises(BilqisError):
        journal.authenticate_perfect_target_skip(
            event, historical, manifest)
    with pytest.raises(journal.HistoricalPerfectSkipUnavailable):
        journal.authenticate_perfect_target_skip(
            event, historical, manifest,
            allow_missing_historical_witness=True)
    with pytest.raises(BilqisError):
        journal.authenticate_perfect_target_skip(
            event, parent, manifest,
            allow_missing_historical_witness=True)
    tip = N(run_id=parent.run_id, generation=2, outbox=())
    monkeypatch.setattr(replay, '_accepted_chain', lambda _: {
        1: (historical, manifest), 2: (tip, '2'*64)})
    monkeypatch.setattr(replay, '_current_accepted', lambda _: (
        {'manifest_sha256': '2'*64, 'acceptance_sha256': '3'*64}, tip))
    with evidence_mode(strict=False):
        assert replay.rebuild_authenticated_cadence_attempts(tmp_path) == ()
    state = plane.event_projection_state(tmp_path, replay._PROJECTION_KEY,
                                         replay._PROJECTION_SCHEMA)
    assert state['payload']['missing_historical_attempts'] == 1


def test_skip_receipt_replays_neutrally_from_real_journal_and_cas(monkeypatch, tmp_path):
    from bilqis_mlx.data_plane import DataPlane, REBUILDABLE_OBJECT_REFERENCE_PREFIX
    from bilqis_mlx._data_plane.maintenance import gc_report
    from bilqis_mlx.learning.teacher_visit_identity import (
        record_teacher_visit_receipt, teacher_visit_receipt_sha256,
    )
    # The deterministic assessment fixture uses a stand-in for authenticated bundle
    # hydration, but the C03 receipt, event identity, CAS and replay are real.
    issued, parent, cache, plane, journal, active_grade_cadence_replay = (
        _skip_replay_fixture(monkeypatch, tmp_path))
    try:
        record_teacher_visit_receipt(issued.visit)
        receipt = journal.record_perfect_target_skip(tmp_path, parent, issued)
        assert journal.record_perfect_target_skip(tmp_path, parent, issued) == receipt
        events = plane.indexed_event_tail(tmp_path, terminal_generation=1)['events']
        assert len(events) == 1
        assert events[0]['event'] == journal.EVENT
        assert journal.authenticate_perfect_target_skip(events[0], parent, cache.accepted_manifest_sha256)['parent_correct'] == pre.C05_PROBE_EACH
        historical = _authenticated_historical_skip(
            journal, events[0], parent, cache.accepted_manifest_sha256)
        teacher_receipt = teacher_visit_receipt_sha256(issued.visit)
        cache_reference = REBUILDABLE_OBJECT_REFERENCE_PREFIX + 'perfect-target-gc-fixture'
        dead = plane.put_object_reference(cache_reference, b'ordinary transient object')
        plane.discard_rebuildable_object_reference(cache_reference)
        (tmp_path / 'bamf-state.json').unlink()
        gc_report(plane, (tmp_path,), apply=True)
        assert plane.get_object(receipt)
        assert plane.get_object(teacher_receipt)
        with pytest.raises(ValueError, match='BILQIS_DATA_PLANE_OBJECT_MISSING'):
            plane.get_object(dead)
        with plane.transaction():
            plane._db.execute(
                "DELETE FROM meta WHERE key LIKE 'object_reference_v1:bamf-perfect-target-skip-v1:%'")
            plane._db.execute("DELETE FROM objects WHERE sha256=?", (receipt,))
            plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (receipt,))
        with pytest.raises(ValueError, match='BILQIS_DATA_PLANE_OBJECT_MISSING'):
            plane.get_object(receipt)
        plane.close()
        plane = DataPlane(tmp_path / 'plane.sqlite3')
        monkeypatch.setattr('bilqis_mlx.data_plane.data_plane', lambda: plane)
        monkeypatch.setattr(journal, 'data_plane', lambda: plane)
        (tmp_path / 'bamf-state.json').write_text('{}')
        assert journal.authenticate_perfect_target_skip(
            events[0], parent, cache.accepted_manifest_sha256)['parent_correct'] == pre.C05_PROBE_EACH
        assert plane.get_object(receipt) == journal.canonical({
            'run_id': parent.run_id,
            'generation': parent.generation,
            'student_manifest_sha256': cache.accepted_manifest_sha256,
            'optimizer_step': parent.retained_state.optimizer_step,
            'evidence': events[0]['evidence'],
        })
        (tmp_path / 'bamf-state.json').unlink()
        gc_report(plane, (tmp_path,), apply=True)
        assert plane.get_object(receipt)
        assert plane.get_object(teacher_receipt)
        (tmp_path / 'bamf-state.json').write_text('{}')
        assert active_grade_cadence_replay.rebuild_authenticated_cadence_attempts(tmp_path) == ((issued.cadence, 'target', journal.PERFECT_TARGET_SKIPPED),)
        with pytest.raises(BilqisError):
            journal.authenticate_perfect_target_skip({**events[0], 'optimizer_step': 5}, parent, cache.accepted_manifest_sha256)
        with plane.transaction():
            plane._db.execute("DELETE FROM objects WHERE sha256=?", (teacher_receipt,))
            plane._db.execute("DELETE FROM archived_objects WHERE sha256=?", (teacher_receipt,))
        _assert_missing_teacher_witness_policy(
            monkeypatch, tmp_path, plane, journal, active_grade_cadence_replay,
            events[0], parent, historical, cache.accepted_manifest_sha256)
    finally:
        plane.close()


@pytest.mark.parametrize('measured,perfect', [(True, True), (False, True), (True, False)])
@pytest.mark.parametrize('strict', [False, True])
def test_native_visit_preflight_routes_before_any_candidate_execution(monkeypatch, tmp_path, measured, perfect, strict):
    from bilqis_mlx.runtime.bamf_bundle import execution_cache
    from bilqis_mlx.runtime.bamf_operator.session_parts import native_session
    issued, parent, cache, _, _, _, _ = _fixture(monkeypatch, measured, perfect, strict=strict)
    selection = N(offer=N(capability_id='target', rows=lambda: ()), visit=N(identity=issued.visit))
    monkeypatch.setattr(execution_cache, 'require_accepted_execution_cache', lambda value: value)
    monkeypatch.setattr(native_session, 'rejection_attempt_ordinals', lambda *_: (1, 1))
    prepare = Mock(return_value=issued)
    monkeypatch.setattr(pre, 'prepare_factory_target_preflight', prepare)
    horizon = Mock(return_value=(cache, (), None, 1, 1, None))
    final = Mock(return_value='CONTINUED')
    monkeypatch.setattr(native_session, 'candidate_horizon_execution', horizon)
    monkeypatch.setattr(native_session, 'retention_result', final)
    with evidence_mode(strict=strict):
        result = native_session.execute_selected_visit(
            tmp_path, parent, N(), 'atlas', 'features', selection, cache, 6, 1,
            None, 0, None, None, None, emit_progress=lambda *_: None,
            invalid=lambda reason: pytest.fail(reason))
    prepare.assert_called_once()
    if measured and perfect:
        assert result.status == 'PERFECT_TARGET_SKIPPED'
        assert result.preflight is issued
        horizon.assert_not_called()
        final.assert_not_called()
    else:
        assert result == 'CONTINUED'
        assert horizon.call_args.kwargs['attempt_ordinals'] == (1, 1)
        assert final.call_args.kwargs['preflight'] is issued


@pytest.mark.parametrize('drift', ['generation', 'manifest', 'release', 'scope', 'perfect'])
def test_invalid_preflight_stops_before_reference_or_candidate_work(monkeypatch, drift):
    from bilqis_mlx.runtime.retention import local_screen_stages as stages
    issued, parent, cache, release, plan, target, _ = _fixture(monkeypatch, True, drift == 'perfect')
    if drift == 'generation':
        parent.generation += 1
    elif drift == 'manifest':
        cache.accepted_manifest_sha256 = '0'*64
    elif drift == 'release':
        release.release_sha256 = '0'*64
    elif drift == 'scope':
        target.comparison_scope_sha256 = '0'*64
    reference = Mock(side_effect=AssertionError('invalid preflight reached reference construction'))
    monkeypatch.setattr(stages, '_reference_cases', reference)
    with evidence_mode(strict=False), pytest.raises(BilqisError):
        stages.target_stage(N(), parent, N(), N(), 'artifact', release, plan, target,
                            ((), ()), (('target', 2, issued.rows),), cache, preflight=issued)
    reference.assert_not_called()


def test_stage_reuses_exact_issued_target_and_executes_only_candidate(monkeypatch):
    from bilqis_mlx.runtime.retention import local_screen_stages as stages
    from bilqis_mlx.runtime.tests.capability.capability_retention_helpers import CANDIDATE
    issued, parent, cache, release, plan, target, parent_solver = _fixture(monkeypatch, True, False)
    cases, contexts = _cases('target', 'grade', pre.C05_PROBE_EACH, 'fresh')
    candidate = N()
    monkeypatch.setattr(stages, '_reference_cases', lambda *a: cases)
    def instruments(*args, **kwargs):
        assert args[3] is issued.rows
        assert kwargs['seed'] == issued.seed
        return tuple(N(case=c) for c in cases)
    monkeypatch.setattr(stages, '_instruments', instruments)
    redraw = Mock(side_effect=AssertionError('issued target redrawn'))
    monkeypatch.setattr(stages, '_fresh_rows', redraw)
    solve = Mock(return_value=(_solver(contexts, {c.case_id for c in cases}), CANDIDATE))
    monkeypatch.setattr(stages, 'factory_complete_solver', solve)
    with evidence_mode(strict=False):
        _, _, _, pair, _, _, decision = stages.target_stage(
            N(), parent, candidate, N(), 'artifact', release, plan, target,
            (('delivered',), ('delivered-episode',)), (('target', 2, issued.rows),), cache,
            preflight=issued)
    redraw.assert_not_called()
    assert parent_solver.call_count == 1
    assert solve.call_count == 1 and solve.call_args.args[1] is candidate
    assert pair.parent.results == issued.assessment.results
    assert pair.parent.cohort == pair.candidate.cohort
    assert pair.parent.cohort.training_family_ids == ('delivered',)
    assert pair.candidate.score('target') == (len(cases), len(cases))
    assert decision is None


def test_rehearsal_uses_issued_parent_misses_without_rescoring(monkeypatch):
    from bilqis_mlx.runtime import exact_miss_replay
    issued, parent, cache, release, plan, target, solver = _fixture(monkeypatch, True, False)
    capture = Mock(return_value=({'case_id': 'failed'},))
    monkeypatch.setattr(exact_miss_replay, 'capture_accepted_parent_exact_misses', capture)
    args = (parent, cache, release, plan, target, issued.visit)
    assert pre.preflight_misses(issued, *args) == capture.return_value
    assessment, instruments = capture.call_args.args
    assert assessment is issued.assessment
    assert tuple(item.case for item in instruments) == assessment.cohort.cases
    assert solver.call_count == 1
    with pytest.raises(BilqisError):
        pre.preflight_misses(replace(issued), *args)
    with pytest.raises(BilqisError):
        pre.preflight_misses(issued, *args[:-1], replace(issued.visit, generation=2))
    assert capture.call_count == 1


@pytest.mark.parametrize('strict', [False, True])
def test_target_is_the_selected_taught_offer_in_both_modes(monkeypatch, strict):
    issued, *_ = _fixture(monkeypatch, True, False, strict=strict)
    assert issued.seed == 37
    assert issued.source_each == pre.C05_PROBE_EACH
    assert tuple(row['id'] for row in issued.rows) == tuple(
        case.case_id for case in issued.assessment.cohort.cases)


def test_taught_reference_preflight_reuses_stable_panel(monkeypatch):
    monkeypatch.setenv("BILQIS_TAUGHT_REFERENCE_PANEL", "1")
    issued, *_, solver = _fixture(monkeypatch, True, False)
    assert issued.teaches_reference
    assert issued.seed == 2
    assert issued.fallback_panel[0] == 37
    assert issued.reference_authority is not None
    assert solver.call_count == 1
    strict, *_ = _fixture(monkeypatch, True, False, strict=True)
    assert not strict.teaches_reference
    assert strict.seed == 37
