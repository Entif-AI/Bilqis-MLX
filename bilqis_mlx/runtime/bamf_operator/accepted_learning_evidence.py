"""Refresh accepted A09 learner evidence before post-accept C07 re-entry."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.factory.autonomy import (
    AutonomyActionKind, EvidenceKind,
    obligations_for_capability,
)
from bilqis_mlx.runtime.atlas_flywheel_runtime import _accepted_checkpoint
from bilqis_mlx.runtime.autonomy_live import LiveAutonomySession
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver,
    factory_evaluation_instruments,
)
from bilqis_mlx.semantics.cognitive_operators import TypedValue, ValueState

from .session_parts.session_support import _execution_context


def _invalid(reason: str) -> None:
    ErrorBus.Raise(SCHOOL.BAMF_OPERATOR.INVALID, reason=reason)


@dataclass(frozen=True)
class AcceptedLearningEvidenceRefresh:
    """Bounded receipt for synchronous accepted-checkpoint evidence refresh."""

    measured: int
    passed: int
    final_action: str


def _answer_text(answer: TypedValue) -> str:
    """Render one solver answer in the Factory cohort's canonical gold form."""
    if not isinstance(answer, TypedValue):
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_ANSWER_INVALID")
    if answer.state is not ValueState.VALUE:
        return "__UNRESOLVED__"
    if answer.type_name == "Boolean":
        return "TRUE" if answer.value else "FALSE"
    if answer.type_name == "Number":
        return str(answer.value)
    if answer.type_name == "OperatorId":
        return str(answer.value)
    _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_MODALITY_UNSUPPORTED")


def _accepted_predictions(
    source_context,
    parent,
    atlas_artifact_path: Path,
    rows,
    source_draws,
    *,
    seed: int | None = None,
) -> dict[str, str]:
    """Evaluate fresh A09 evidence rows with the exact accepted BAMF solver."""
    rows = tuple(rows)
    if not rows:
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_ROWS_REQUIRED")
    source_by_id = {item.row_id: item for item in source_draws}
    if (len(source_by_id) != len(rows)
            or set(source_by_id) != {row["id"] for row in rows}):
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_SOURCE_DRAW_DRIFT")
    # A witness may span several source draws. Preserve each draw's original
    # seed and size, then restore the exact scoring order.
    groups = {}
    for row in rows:
        draw = source_by_id[row["id"]]
        groups.setdefault((draw.source_seed, draw.source_each), []).append(row)
    compiled = {}
    authenticated = source_context._accepted_feature_context
    for (source_seed, each), group in groups.items():
        batch = factory_evaluation_instruments(
            source_context, parent, str(atlas_artifact_path), tuple(group),
            seed=source_seed, each=each, authenticated=authenticated,
            release_prevalidated=True)
        for row, instrument in zip(group, batch, strict=True):
            if instrument.case.case_id != row["id"]:
                _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_SOURCE_DRAW_DRIFT")
            compiled[row["id"]] = instrument
    instruments = tuple(compiled[row["id"]] for row in rows)
    solver, generation = factory_complete_solver(
        source_context, parent, str(atlas_artifact_path), instruments,
        authenticated=authenticated)
    measurements = solver.evaluate_cases(
        tuple(item.case.goal for item in instruments), generation)
    if len(measurements) != len(rows):
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_RESULT_COUNT_DRIFT")
    return {
        row["id"]: _answer_text(result.answer)
        for row, (result, _contract) in zip(rows, measurements, strict=True)
    }


def enrollment_seed(activation_sha256: str, capability: str) -> int:
    """Pin direct practice to a generated enrollment across checkpoint changes."""
    key = f"bilqis.bamf.enrolled-direct/v1\n{activation_sha256}\n{capability}"
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")


def enrollment_misses(context, parent, activation, enrolled):
    """Score support rows together before a candidate changes the learner."""
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw

    groups, draws = {}, []
    for capability, count in enrolled:
        seed = enrollment_seed(activation, capability)
        rows = context.draw_rows(seed=seed, capability=capability, each=count)
        if (capability in groups or len(rows) != count or count < 1
                or len({row["id"] for row in rows}) != count
                or any(row.get("capability") != capability for row in rows)):
            _invalid("BAMF_OPERATOR_ENROLLMENT_DRAW_INVALID")
        groups[capability] = rows
        draws.extend(EvidenceSourceDraw(row["id"], seed, count) for row in rows)
    predictions = _accepted_predictions(
        context, parent, context._accepted_feature_context.selection.path,
        tuple(row for rows in groups.values() for row in rows), draws)
    return tuple(
        (capability, tuple(index for index, row in enumerate(rows)
                           if predictions[row["id"]] != row["gold"]))
        for capability, rows in groups.items())


def _measurement_seed(checkpoint, obligation_id: str, offset: int) -> int:
    if (not isinstance(obligation_id, str) or not obligation_id
            or type(offset) is not int or offset < 0):
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_SEED_INPUT_INVALID")
    payload = (
        "bilqis.bamf.accepted-learning-evidence/v1\n"
        + checkpoint.sha256 + "\n"
        + str(checkpoint.optimizer_step) + "\n"
        + obligation_id + "\n"
        + str(offset)
    ).encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def _measurement_bound(session: LiveAutonomySession) -> int:
    """Bound one checkpoint refresh by the owner's current obligation census."""
    capability_ids = tuple(
        item.capability_id
        for item in session.release.execution_plan.capabilities)
    return max(
        1,
        sum(
            len(obligations_for_capability(
                session.release, capability_id, plan=session.plan))
            for capability_id in capability_ids
        ),
    )


def refresh_accepted_learning_evidence(
    run_dir: Path,
    *,
    progress=None,
    max_measurements: int | None = None,
) -> AcceptedLearningEvidenceRefresh:
    """Run only owner-requested A09 evidence work on the accepted checkpoint.

    This phase is neural-inert with respect to optimizer state. It may perform
    inference for fresh evidence cohorts, but it stops immediately when A09
    requests teaching, source work, qualification, or any other non-evidence
    action. C07 remains the sole successor-admission owner.
    """
    if (not isinstance(run_dir, Path)
            or (max_measurements is not None
                and (type(max_measurements) is not int or max_measurements < 1))):
        _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_INPUT_INVALID")
    parent, source_context, atlas_artifact_path, _feature_path = (
        _execution_context(run_dir))
    return _refresh(run_dir, parent, source_context, atlas_artifact_path,
                    progress, max_measurements)


def refresh_rearmed_grade(run_dir, context, parent, atlas_path, planning_cache, progress):
    """Measure the current grade after recovery, without authorizing promotion."""
    from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade
    active = read_active_generated_grade(run_dir, repair=False)
    result = _refresh(run_dir, parent, context, atlas_path, progress, None,
                      active=active)
    if result.measured and planning_cache is not None:
        planning_cache.evidence_changed()
    return result


def _refresh(run_dir, parent, source_context, atlas_artifact_path, progress,
             max_measurements, *, active=None):
    checkpoint = _accepted_checkpoint(run_dir)
    session = LiveAutonomySession.open(
        run_dir, Path(source_context.source_root), source_context.release)
    measurement_limit = (
        _measurement_bound(session)
        if max_measurements is None else max_measurements)
    measured = 0
    passed = 0
    while True:
        action = session.action(checkpoint)
        if action.kind is not AutonomyActionKind.LEARNING_EVIDENCE:
            return AcceptedLearningEvidenceRefresh(
                measured, passed, action.kind.value)
        if measured >= measurement_limit:
            _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_BOUND_EXHAUSTED")
        work = action.evidence_work
        if work is None:
            _invalid("BAMF_OPERATOR_ACCEPTED_EVIDENCE_WORK_REQUIRED")
        if active is not None and work.capability_id not in active.member_capability_ids:
            return AcceptedLearningEvidenceRefresh(measured, passed, action.kind.value)
        if active is not None and work.obligation.kind is EvidenceKind.DIRECT:
            seed = enrollment_seed(active.activation_sha256, work.capability_id)
        else:
            seed = _measurement_seed(checkpoint, work.obligation.obligation_id, measured)
        evidence = session.measure(
            source_context.graph,
            work,
            checkpoint={
                "sha256": checkpoint.sha256,
                "optimizer_step": checkpoint.optimizer_step,
                "model_and_native_adamw": True,
            },
            seed=seed,
            source_bound_predictor=(
                lambda rows, source_draws, _seed=seed: _accepted_predictions(
                source_context,
                parent,
                atlas_artifact_path,
                rows,
                source_draws,
                seed=_seed,
            )),
        )
        measured += 1
        passed += int(evidence.passed)
        if progress is not None:
            progress(
                "evidence: measured "
                + work.capability_id
                + " "
                + ("PASS" if evidence.passed else "FAIL"))


__all__ = (
    "AcceptedLearningEvidenceRefresh",
    "refresh_accepted_learning_evidence",
)


def remeasure_trigger_misses(run_dir, context, parent, atlas_path, result):
    """Reopen completed evidence only on an independent direct failure."""
    from bilqis_mlx.factory.evidence import measure_evidence
    from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade

    if result.status != "NOT_ELIGIBLE" or not result.trigger_seeds:
        _invalid("BAMF_OPERATOR_CERTIFICATION_TRIGGER_REQUIRED")
    active = read_active_generated_grade(run_dir, repair=False)
    from bilqis_mlx.learning.atlas_acceptance import candidate_identity_digest
    accepted = _accepted_checkpoint(run_dir)
    if (accepted.sha256 != candidate_identity_digest(parent.retained_state)
            or accepted.optimizer_step != parent.retained_state.optimizer_step):
        _invalid("BAMF_OPERATOR_CERTIFICATION_CHECKPOINT_DRIFT")
    checkpoint = {
        "sha256": accepted.sha256,
        "optimizer_step": accepted.optimizer_step,
        "model_and_native_adamw": True,
    }
    session = LiveAutonomySession.open(run_dir, Path(context.source_root), context.release)
    confirmed = False
    for score in result.blockers:
        capability = score.obligation_key
        if (score.owner != "ACTIVE" or score.correct >= score.total
                or capability not in active.member_capability_ids):
            continue
        for obligation in obligations_for_capability(
                session.release, capability, plan=session.plan):
            if obligation.kind is not EvidenceKind.DIRECT:
                continue
            evidence = measure_evidence(
                session.source_root, context.graph, session.release,
                context.source_registry, obligation, checkpoint=checkpoint,
                seed=dict(result.trigger_seeds)[capability],
                source_bound_predictor=lambda rows, source_draws: _accepted_predictions(
                    context, parent, atlas_path, rows, source_draws))
            if not evidence.passed:
                session.record_measurement(evidence, checkpoint=checkpoint)
                confirmed = True
    return confirmed
