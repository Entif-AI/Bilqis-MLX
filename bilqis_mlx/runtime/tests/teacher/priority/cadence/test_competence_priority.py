"""Grade-neutral WHAT allocation from current accepted evidence."""
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.factory.schedule import ScheduleCapability, ScheduleGrade, ScheduleProgram
from bilqis_mlx.runtime._learning_first.priority_frontier import learning_first_priority_frontier
from bilqis_mlx.runtime.active_grade_cadence import issue_active_grade_cadence
from bilqis_mlx.runtime.active_grade_cadence_contracts import ActiveGradeCadencePhase
from bilqis_mlx.runtime.active_grade_cadence_policy import recovery_members
from bilqis_mlx.runtime.outcomes.issuance import selection_context
from bilqis_mlx.runtime.priority_competence import (
    CapabilityCompetence, CompetenceEvidenceState, CompetenceScore,
    current_competence, instructional_members,
)

from bilqis_mlx.runtime.tests.teacher.priority.test_active_grade_cadence import (
    _capability, _epoch, _frontier, _obligations, _record_terminal,
)

SHA = "a" * 64
PERFECT, MEDIUM, WEAK, UNMEASURED = "Z.A", "Z.M", "Z.W", "Z.U"
MEMBERS = (PERFECT, MEDIUM, WEAK, UNMEASURED)


@dataclass(frozen=True)
class Binding:
    capability: str


def _fixture():
    grade = ScheduleGrade("Z", tuple(ScheduleCapability(cap, 6) for cap in MEMBERS),
                          (), SHA)
    program = ScheduleProgram(SHA, (grade,), False)
    release = SimpleNamespace(
        release_sha256=SHA,
        source_bindings=SimpleNamespace(
            by_capability={cap: Binding(cap) for cap in MEMBERS}))
    parent = SimpleNamespace(
        generation=7, parent_manifest_sha256="b" * 64,
        retained_state=SimpleNamespace(optimizer_step=84), outbox=())
    cache = SimpleNamespace(generation=7, accepted_manifest_sha256="c" * 64)
    return parent, cache, release, program


def _outcome(release, program, target, rows, *, generation, manifest, accepted):
    return {
        "schema": "bilqis.bamf.teacher-outcome/v2",
        "teacher_visit": {
            "capability_id": target, "visit_id": "visit",
            "generation": generation, "accepted_manifest_sha256": manifest,
        },
        "context": selection_context(
            release, program, "Z", "MAIN", "factory/foundation", {}, target),
        "decision": {"decision": "PROVISIONAL" if accepted else "REJECT",
                     "retention_protection_plan_sha256": SHA},
        "scores": rows, "protected_capabilities": [row[0] for row in rows if row[0] != target],
        "candidate_evidence": None, "proposal_id": None, "outcome_sha256": SHA,
    }


def _accepted_fixture():
    parent, cache, release, program = _fixture()
    observation = _outcome(
        release, program, MEDIUM,
        [(MEDIUM, 4, 5, 6), (PERFECT, 5, 6, 6), (WEAK, 3, 2, 6)],
        generation=6, manifest=parent.parent_manifest_sha256, accepted=True)
    parent.outbox = ({
        "event": "BAMF_C16_3_ACCEPTED", "parent_generation": 6,
        "accepted_manifest_sha256": parent.parent_manifest_sha256,
        "optimizer_step": 84, "capability": MEDIUM, "visit_id": "visit",
        "how_outcome": observation,
    },)
    return parent, cache, release, program


def _project(fixture, rejections=()):
    return current_competence(*fixture, MEMBERS, rejections)


def _rejection(fixture, target, rows, **overrides):
    _, cache, release, program = fixture
    outcome = _outcome(release, program, target, rows, generation=cache.generation,
                       manifest=cache.accepted_manifest_sha256, accepted=False)
    outcome.update(overrides)
    return (target, "visit", "REJECT", SHA, {"how_outcome": outcome})


def test_measured_deficit_overrides_recency_and_certification_counts():
    competence = _project(_accepted_fixture())
    assert instructional_members(MEMBERS, competence) == (MEDIUM, WEAK, UNMEASURED)
    assert competence[WEAK].reference.correct == 2
    assert competence[PERFECT].reference.correct == 6
    assert competence[MEDIUM].target.correct == 5
    assert competence[UNMEASURED].to_record()["reason"] == "UNMEASURED"
    _, frontier = learning_first_priority_frontier(
        SHA, tuple((cap, None) for cap in MEMBERS), SimpleNamespace(selection=None),
        100, {WEAK: 100}, 12, {WEAK: 12}, competence=competence)
    assert tuple(option.stable_id for option in frontier.options) == (
        WEAK, MEDIUM, UNMEASURED, PERFECT)
    state = SimpleNamespace(recovery_retained_counts=((WEAK, 8),),
                            recovery_attempt_counts=((WEAK, 8),))
    assert recovery_members(state, MEMBERS, {PERFECT: 99, WEAK: 1},
                            MEMBERS, competence) == (WEAK, MEDIUM, UNMEASURED)


def test_current_rejection_uses_parent_not_candidate_and_stale_scores_do_not_survive():
    fixture = _accepted_fixture()
    rejection = _rejection(fixture, PERFECT, [(PERFECT, 3, 6, 6), (WEAK, 2, 6, 6)])
    competence = _project(fixture, (rejection,))
    assert competence[PERFECT].target.correct == 3
    assert competence[WEAK].reference.correct == 2
    assert PERFECT in instructional_members(MEMBERS, competence)
    assert competence[PERFECT].to_record()["reason"] == "TARGET_SAMPLE_DEFICIT"
    parent, cache, _, _ = fixture
    parent.generation += 1
    parent.retained_state.optimizer_step += 12
    cache.generation += 1
    cache.accepted_manifest_sha256 = "d" * 64
    stale = _project(fixture, (rejection,))
    assert all(score.reference is None and score.target is None for score in stale.values())
    assert stale[PERFECT].to_record()["reason"] == "STALE"
    assert stale[WEAK].to_record()["reason"] == "STALE"
    assert stale[UNMEASURED].to_record()["reason"] == "UNMEASURED"


def test_incompatible_rubric_and_conflicting_reference_do_not_supply_perfection():
    fixture = _accepted_fixture()
    wrong = _rejection(fixture, UNMEASURED, [(UNMEASURED, 1, 6, 6)])
    wrong[4]["how_outcome"]["context"]["rubric_sha256"] = "d" * 64
    incompatible = _project(fixture, (wrong,))[UNMEASURED]
    assert incompatible.target is None
    assert incompatible.to_record()["reason"] == "INCOMPATIBLE"
    conflict = _rejection(fixture, MEDIUM, [(MEDIUM, 4, 5, 6), (WEAK, 6, 6, 6)])
    weak = _project(fixture, (conflict,))[WEAK]
    assert weak.reference is None
    assert weak.to_record()["reason"] == "REFERENCE_CONFLICT"


def test_main_and_recovery_skip_perfect_but_preserve_unknown_exploration(tmp_path):
    competence = _project(_accepted_fixture())
    frontier = _frontier(tuple(_capability(cap) for cap in MEMBERS))
    epoch = _epoch({PERFECT: 9, MEDIUM: 2, WEAK: 1, UNMEASURED: 1})
    with patch("bilqis_mlx.runtime.active_grade_cadence_policy.obligations_for_capability",
               side_effect=_obligations(epoch)):
        for cap in (WEAK, MEDIUM, UNMEASURED):
            issued = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                                competence=competence)
            assert cap in issued.authorized_capability_ids
            assert PERFECT not in issued.authorized_capability_ids
            _record_terminal(tmp_path, issued, cap, "REJECTED")
        recovery = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                              competence=competence)
        assert recovery.phase is ActiveGradeCadencePhase.RECOVERY_1
        assert recovery.authorized_capability_ids == (WEAK, MEDIUM, UNMEASURED)
        for cap in (WEAK, MEDIUM, UNMEASURED):
            issued = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                                competence=competence)
            _record_terminal(tmp_path, issued, cap, "REJECTED")
        second = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                            competence=competence)
        assert second.phase is ActiveGradeCadencePhase.RECOVERY_2
        assert second.authorized_capability_ids == (WEAK, MEDIUM, UNMEASURED)


def test_all_perfect_is_not_grade_certification():
    scores = {cap: CapabilityCompetence(CompetenceScore(6, 6, "FIXED_REFERENCE", SHA))
              for cap in MEMBERS}
    assert instructional_members(MEMBERS, scores) == MEMBERS
    assert scores[WEAK].to_record()["reason"] == "REFERENCE_PERFECT_NONDEFICIT"


def test_charter_fixture_orders_deficits_without_faking_unknown_or_stale_weakness():
    capabilities = ("A", "B", "C", "D", "E")
    competence = {
        "A": CapabilityCompetence(CompetenceScore(2, 6, "FIXED_REFERENCE", SHA)),
        "B": CapabilityCompetence(CompetenceScore(5, 6, "FIXED_REFERENCE", SHA)),
        "C": CapabilityCompetence(CompetenceScore(6, 6, "FIXED_REFERENCE", SHA)),
        "D": CapabilityCompetence(),
        "E": CapabilityCompetence(currentness_issue=CompetenceEvidenceState.STALE),
    }
    _, frontier = learning_first_priority_frontier(
        SHA, tuple((cap, None) for cap in capabilities), SimpleNamespace(selection=None),
        0, {}, 0, {}, competence=competence)
    assert tuple(option.stable_id for option in frontier.options) == (
        "A", "B", "D", "E", "C")
    assert competence["A"].to_record()["reason"] == "FIXED_REFERENCE_DEFICIT"
    assert competence["C"].to_record()["reason"] == "REFERENCE_PERFECT_NONDEFICIT"
    assert competence["D"].to_record()["reason"] == "UNMEASURED"
    assert competence["E"].to_record()["reason"] == "STALE"
    assert competence["A"].to_record()["state"] == "MEASURED_DEFICIENT"
    assert competence["C"].to_record()["state"] == "MEASURED_COMPETENT"


@pytest.mark.parametrize("prior_policy", (2, 4, 5))
def test_legacy_cadence_migrates_once_and_preserves_history(tmp_path, prior_policy):
    competence = _project(_accepted_fixture())
    frontier = _frontier(tuple(_capability(cap) for cap in MEMBERS))
    epoch = _epoch({cap: 1 for cap in MEMBERS})
    with patch("bilqis_mlx.runtime.active_grade_cadence_policy.obligations_for_capability",
               side_effect=_obligations(epoch)):
        with patch("bilqis_mlx.runtime.active_grade_cadence_policy.CADENCE_POLICY_EPOCH", prior_policy):
            legacy = issue_active_grade_cadence(tmp_path, epoch, frontier)
        assert legacy.state.policy_epoch == prior_policy
        assert PERFECT in legacy.authorized_capability_ids
        migrated = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                              competence=competence)
        resumed = issue_active_grade_cadence(tmp_path, epoch, frontier,
                                             competence=competence)
    assert migrated.state.policy_epoch == 3
    assert migrated.state.predecessor_sha256 == legacy.state.cadence_sha256
    assert migrated.state.cadence_epoch == legacy.state.cadence_epoch + 1
    assert PERFECT not in migrated.authorized_capability_ids
    assert resumed.state.cadence_sha256 == migrated.state.cadence_sha256
    assert resumed.authorized_capability_ids == migrated.authorized_capability_ids


def test_contradictory_target_sample_does_not_displace_reference_deficits():
    fixture = _accepted_fixture()
    rejection = _rejection(fixture, PERFECT, [(PERFECT, 0, 6, 6), (WEAK, 2, 2, 6)])
    competence = _project(fixture, (rejection,))
    assert PERFECT in instructional_members(MEMBERS, competence)
    _, frontier = learning_first_priority_frontier(
        SHA, tuple((cap, None) for cap in MEMBERS), SimpleNamespace(selection=None),
        100, {}, 12, {}, competence=competence)
    assert tuple(option.stable_id for option in frontier.options) == (
        WEAK, MEDIUM, UNMEASURED, PERFECT)
    state = SimpleNamespace(recovery_retained_counts=(), recovery_attempt_counts=())
    assert recovery_members(state, MEMBERS, {PERFECT: 99}, MEMBERS, competence) == (
        WEAK, MEDIUM, UNMEASURED)


def test_recovery_rotates_equally_weak_members_after_rejected_attempts():
    scores = {cap: CapabilityCompetence(CompetenceScore(2, 6, "FIXED_REFERENCE", SHA))
              for cap in MEMBERS}
    state = SimpleNamespace(recovery_retained_counts=(),
                            recovery_attempt_counts=((WEAK, 2),))
    assert recovery_members(state, MEMBERS, {WEAK: 99}, MEMBERS, scores) == (
        PERFECT, MEDIUM, UNMEASURED)


def test_explicit_fixed_reference_for_target_overrides_fresh_sample_priority():
    fixture = _fixture()
    rejected = _rejection(fixture, WEAK,
                          [(WEAK, 6, 6, 6), (MEDIUM, 5, 5, 6)],
                          fixed_reference_scores=[(WEAK, 2, 4, 6), (MEDIUM, 5, 5, 6)],
                          fixed_reference_cohort_sha256=SHA)
    competence = _project(fixture, (rejected,))
    assert competence[WEAK].reference.correct == 2
    assert competence[WEAK].target.correct == 6
    assert competence[MEDIUM].reference.correct == 5
    assert competence[WEAK].priority < competence[MEDIUM].priority


def test_incomplete_explicit_reference_cannot_fall_back_to_inferred_peers():
    fixture = _fixture()
    rejected = _rejection(fixture, WEAK,
                          [(WEAK, 3, 6, 6), (MEDIUM, 5, 5, 6)],
                          fixed_reference_scores=[(WEAK, 2, 4, 6), (MEDIUM, 6, 6, 6)],
                          fixed_reference_cohort_sha256=SHA)
    competence = _project(fixture, (rejected,))
    assert competence[WEAK].reference is None
    assert competence[WEAK].target.correct == 3
    assert competence[MEDIUM].reference is None


def test_accepted_target_reference_uses_successor_score_not_fresh_or_parent():
    fixture = _accepted_fixture()
    parent, _, _, _ = fixture
    observation = parent.outbox[0]["how_outcome"]
    observation["fixed_reference_scores"] = [
        (MEDIUM, 2, 3, 6), (PERFECT, 5, 6, 6), (WEAK, 3, 2, 6)]
    observation["fixed_reference_cohort_sha256"] = SHA
    competence = _project(fixture)
    assert competence[MEDIUM].reference.correct == 3
    assert competence[MEDIUM].target.correct == 5


def test_current_failed_obligation_keeps_perfect_reference_teachable():
    from bilqis_mlx.runtime.priority_competence import with_failed_obligations
    perfect = CapabilityCompetence(reference=CompetenceScore(6, 6, 'REFERENCE', SHA))
    weak = CapabilityCompetence(reference=CompetenceScore(2, 6, 'REFERENCE', SHA))
    snapshot = {PERFECT: perfect, WEAK: weak}
    receipt = SimpleNamespace(obligation_id='opaque', checkpoint_sha256=SHA,
                              optimizer_step=9, passed=False)
    epoch = SimpleNamespace(evidence_ledger=SimpleNamespace(receipts=(receipt,)),
                            current_release=object(), autonomy_plan=object())
    with patch('bilqis_mlx.factory.autonomy.obligations_for_capability',
               side_effect=lambda _, cap, **kw: (receipt,) if cap == PERFECT else ()):
        updated = with_failed_obligations(snapshot, epoch, SHA, 9)
        assert instructional_members((PERFECT, WEAK), updated) == (PERFECT, WEAK)
        assert updated[PERFECT].reference == perfect.reference
        assert updated[PERFECT].priority < weak.priority
        assert updated[PERFECT].state == CompetenceEvidenceState.MEASURED_DEFICIENT
        assert updated[PERFECT].to_record()['reason'] == 'FAILED_OBLIGATION'
        assert with_failed_obligations(snapshot, epoch, SHA, 10) == snapshot
        assert with_failed_obligations(snapshot, epoch, 'd'*64, 9) == snapshot
        receipt.passed = True
        assert with_failed_obligations(snapshot, epoch, SHA, 9) == snapshot
