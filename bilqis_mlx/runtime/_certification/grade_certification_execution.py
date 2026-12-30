"""Grade-neutral #1334 certification state machine over injected measurement."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .grade_certification_contracts import (
    CertificationOutcome,
    GradeCertificationPolicy,
    GradeCertificationRequest,
    _issue_success_receipt,
)
from .grade_certification_custody import (
    commit_certification_result,
    fail_certification_attempt,
    load_certification_attempt,
    policy_continuation_eligible,
    policy_entry_eligible,
    retry_certification_eligible,
    start_certification_attempt,
    succeed_certification_attempt,
)
from .grade_certification_policy import protected_regression_eligible

from .grade_certification_execution_support import (
    CertificationExecutionResult, CertificationMeasurement,
    _attempt_path, _blockers, _current_or_supersede, _invalid,
    _replace_active, _supersede_stale_running_attempts,
    _terminal_result, _trigger_matches_request,
)


def _start_or_resume(
        root, request, policy, trigger_measure, require_current, *,
        trigger=None):
    if _attempt_path(root, request).is_file():
        return load_certification_attempt(root, request)
    if trigger is None:
        _report(progress, "Checking entry", trigger.scores, policy.entry_threshold)
        require_current()
        _supersede_stale_running_attempts(root, request)
        _report(progress, "Scoring entry panel", (), policy.entry_threshold)
        trigger = trigger_measure()
        if not _trigger_matches_request(request, trigger):
            _invalid("BAMF_GRADE_CERTIFICATION_TRIGGER_SCOPE_INVALID")
        require_current()
    else:
        _supersede_stale_running_attempts(root, request)
    return start_certification_attempt(
        root, request, policy,
        trigger_cohort_sha256=trigger.cohort_sha256,
        trigger_scores=trigger.scores)


def _initial_gate_result(root, request, policy, view, require_current):
    if not policy_entry_eligible(
            policy, view.trigger_scores, request.protected_baselines):
        require_current()
        failed = fail_certification_attempt(
            root, request, _blockers(request, view.trigger_scores))
        return _terminal_result(root, failed)
    if not retry_certification_eligible(
            root, request, policy, view.trigger_scores):
        require_current()
        failed = fail_certification_attempt(
            root, request, _blockers(request, view.trigger_scores),
            retry_baseline=False)
        return _terminal_result(root, failed)
    return None


def _running_scores(view):
    running = tuple(view.trigger_scores)
    for score in view.committed_scores:
        running = _replace_active(running, score)
    return running


def _resume_gate_result(root, request, policy, view, running, require_current):
    if not view.next_cursor or policy_continuation_eligible(
            policy, running, request.protected_baselines):
        return None
    _current, superseded = _current_or_supersede(
        root, request, require_current)
    if superseded is not None:
        return superseded
    failed = fail_certification_attempt(
        root, request, _blockers(request, running))
    return _terminal_result(root, failed)


def _report(progress, stage, scores, threshold):
    if progress is None:
        return
    from .grade_certification_retry import _mean
    active = tuple(s for s in scores if s.owner == "ACTIVE")
    mean = f"{float(_mean(active)):.1%}" if active else "pending"
    floor = threshold[0] / threshold[1]
    progress(f"CERT | {stage} | Active mean {mean}  required {floor:.0%}")


def _measure_remaining(
        root, request, policy, view, running, obligation_measure,
        require_current, progress):
    total = len(request.active_obligations)
    for key in request.active_obligations[view.next_cursor:]:
        last = view.committed_scores[-1] if view.next_cursor else None
        prior = f"  last {last.obligation_key} {last.correct}/{last.total}" if last else ""
        _report(progress, f"Sweep {view.next_cursor + 1}/{total} {key}{prior}",
                running, policy.continuation_threshold)
        _current, superseded = _current_or_supersede(
            root, request, require_current)
        if superseded is not None:
            return view, running, superseded
        measurement = obligation_measure(key)
        if (
            len(measurement.scores) != 1
            or measurement.scores[0].owner != "ACTIVE"
            or measurement.scores[0].obligation_key != key
        ):
            _invalid("BAMF_GRADE_CERTIFICATION_OBLIGATION_SCOPE_INVALID")
        _current, superseded = _current_or_supersede(
            root, request, require_current)
        if superseded is not None:
            return view, running, superseded
        score = measurement.scores[0]
        view = commit_certification_result(
            root, request, score, cohort_sha256=measurement.cohort_sha256)
        running = _replace_active(running, score)
        _report(progress, f"Scored {view.next_cursor}/{total} {key} {score.correct}/{score.total}",
                running, policy.continuation_threshold)
        if policy_continuation_eligible(
                policy, running, request.protected_baselines):
            continue
        _current, superseded = _current_or_supersede(
            root, request, require_current)
        if superseded is not None:
            return view, running, superseded
        failed = fail_certification_attempt(
            root, request, _blockers(request, running))
        return failed, running, _terminal_result(root, failed)
    return view, running, None


def _finish_attempt(root, request, view, running, require_current):
    debt = tuple(item for item in running if item.correct != item.total)
    if debt and request.debt_authority is None:
        _current, superseded = _current_or_supersede(
            root, request, require_current)
        if superseded is not None:
            return superseded
        failed = fail_certification_attempt(root, request, debt)
        return _terminal_result(root, failed)
    live_request, superseded = _current_or_supersede(
        root, request, require_current)
    if superseded is not None:
        return superseded
    outcome = (
        CertificationOutcome.CERTIFIED_WITH_DEBT
        if debt else CertificationOutcome.CERTIFIED_CLEAN)
    receipt = _issue_success_receipt(
        live_request, outcome=outcome, scores=running, debt=debt)
    succeeded = succeed_certification_attempt(root, request, receipt)
    return CertificationExecutionResult(
        succeeded.status, request.request_sha256, receipt=receipt)


def execute_grade_certification(
    run_dir: Path,
    request: GradeCertificationRequest,
    policy: GradeCertificationPolicy,
    *,
    trigger_measure: Callable[[], CertificationMeasurement],
    obligation_measure: Callable[[str], CertificationMeasurement],
    require_current: Callable[[], GradeCertificationRequest],
    progress=None,
) -> CertificationExecutionResult:
    """Run or resume one passive certification attempt.

    Measurement is injected so the state machine remains independent of MLX,
    source adapters, teaching cadence, and optimizer ownership.
    """
    root = Path(run_dir)
    request.verify()
    policy.verify()
    if (
        request.policy_sha256 != policy.policy_sha256
        or request.policy_epoch != policy.policy_epoch
    ):
        _invalid("BAMF_GRADE_CERTIFICATION_POLICY_DRIFT")

    trigger = None
    if not _attempt_path(root, request).is_file():
        require_current()
        _report(progress, "Scoring entry panel", (), policy.entry_threshold)
        trigger = trigger_measure()
        if not _trigger_matches_request(request, trigger):
            _invalid("BAMF_GRADE_CERTIFICATION_TRIGGER_SCOPE_INVALID")
        _report(progress, "Checking entry", trigger.scores, policy.entry_threshold)
        require_current()
        _supersede_stale_running_attempts(root, request)
        protected_ok = protected_regression_eligible(
            trigger.scores, request.protected_baselines)
        if protected_ok and not policy_entry_eligible(
                policy, trigger.scores, request.protected_baselines):
            return CertificationExecutionResult(
                "NOT_ELIGIBLE",
                request.request_sha256,
                blockers=_blockers(request, trigger.scores),
            )

    view = _start_or_resume(
        root, request, policy, trigger_measure, require_current,
        trigger=trigger)
    if view.status != "RUNNING":
        return _terminal_result(root, view)
    gated = _initial_gate_result(root, request, policy, view, require_current)
    if gated is not None:
        return gated
    running = _running_scores(view)
    gated = _resume_gate_result(
        root, request, policy, view, running, require_current)
    if gated is not None:
        return gated
    view, running, measured = _measure_remaining(
        root, request, policy, view, running, obligation_measure, require_current, progress)
    if measured is not None:
        return measured
    _report(progress, "Verifying final scores", running, policy.continuation_threshold)
    return _finish_attempt(root, request, view, running, require_current)


__all__ = (
    "CertificationExecutionResult", "CertificationMeasurement",
    "execute_grade_certification",
)
