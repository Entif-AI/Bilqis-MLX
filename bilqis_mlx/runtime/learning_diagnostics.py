"""Bounded, optional observations of existing ordinary candidate work.

No authority is issued, no additional inference is requested, and missing
numerical evidence remains missing. The native HOW receipt is unchanged.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
from uuid import uuid4

from bilqis_mlx.runtime.operator_session import MAX_CANDIDATE_HORIZON
from bilqis_mlx.runtime import learning_supervision_diagnostics as supervision
from bilqis_mlx.runtime.learning_step_attribution import PROFILE as _ATTRIBUTION_PROFILE, session_hooks as attribution_hooks
from bilqis_mlx.runtime.learning_step_attribution.refusal import RefusalReason

MAX_VISITS = 64
MAX_CASES = 64
# Prospective parent, fallback parent, and terminal candidate target scopes.
MAX_TARGET_EVALUATIONS_PER_ATTEMPT = 3
MAX_MARGIN_OBSERVATIONS = MAX_CASES * MAX_TARGET_EVALUATIONS_PER_ATTEMPT
MAX_RECORD_BYTES = 32_768
FLAG = "BILQIS_LEARNING_DIAGNOSTICS"
_BOOLEAN = frozenset((("Boolean", "TRUE"), ("Boolean", "FALSE")))
_ERRORS = (AttributeError, IndexError, KeyError, OSError, RuntimeError, TypeError, ValueError)
_SESSION = ContextVar("learning_diagnostic_session", default=None)
_ATTEMPT = ContextVar("learning_diagnostic_attempt", default=None)
_TARGET = ContextVar("learning_diagnostic_target", default=None)


@dataclass
class _Session:
    run: Path
    visits: int = 0
    stream: object = None
    failed: bool = False
    attribution_profile: object = None
    attribution_used: bool = False

    def write(self, record):
        if self.failed or self.visits >= MAX_VISITS:
            return
        line = _bounded_line(record)
        if line is None:
            return
        if self.stream is None:
            directory = self.run.parent / ".trainer-learning-diagnostics"
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{self.run.name}-{os.getpid()}-{uuid4().hex}.jsonl"
            self.stream = os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
        self.stream.write(line)
        self.stream.flush()
        self.visits += 1

    def unavailable(self):
        if not self.failed:
            self.failed = True
            try:
                print("Candidate learning diagnostics unavailable; training continues.", file=sys.stderr)
            except (OSError, ValueError):
                pass


@dataclass
class _Attempt:
    rates: list = field(default_factory=list)
    margins: dict = field(default_factory=dict)
    pair: dict | None = None
    pending_supervision: object = None
    supervision_steps: dict = field(default_factory=dict)
    finished: bool = False
    attribution: object = None
    attribution_unavailable: bool = False
    attribution_evaluation_routes: list = field(default_factory=list)


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _bounded_line(record):
    """Keep existing rate/margin evidence if optional supervision exceeds the receipt cap."""
    while True:
        raw = _encoded(record)
        line = _encoded({**record, "receipt_sha256": sha256(raw).hexdigest()}) + b"\n"
        if len(line) <= MAX_RECORD_BYTES:
            return line
        attribution = record.get("step_attribution")
        if attribution is not None:
            if attribution_hooks.trim_optional_row_direction(attribution): continue
            if attribution.get("reason") == RefusalReason.OMITTED_RECEIPT_BOUND.value:
                record.pop("step_attribution")
            else:
                record["step_attribution"] = {"schema": _ATTRIBUTION_PROFILE.schema,
                                              "status": "unavailable", "reason": RefusalReason.OMITTED_RECEIPT_BOUND.value}
            continue
        details = record.get("supervision")
        if details is None:
            return None
        if details.get("steps"):
            omitted = details["steps"].pop()
            details["omitted_steps"] += 1
            details["transmitted_steps"] -= 1
            if omitted["status"] == "observed":
                details["omitted_observed_steps"] += 1
                details["transmitted_observed_steps"] -= 1
        elif "group_columns" in details:
            # No rows remain; omit now-unused column metadata before counters.
            details.pop("group_columns")
            details.pop("reference_columns")
            details["status"] = "omitted_receipt_bound"
        elif set(details) != {"status"}:
            record["supervision"] = {"status": "omitted_receipt_bound"}
        else:
            # The existing base receipt remains useful on its own.
            record.pop("supervision")


@contextmanager
def session(run_dir, *, enabled):
    """Own a separate process-session receipt file; disabled does no I/O."""
    owner = (_Session(Path(run_dir).expanduser().absolute(),
                      attribution_profile=(_ATTRIBUTION_PROFILE if os.environ.get(_ATTRIBUTION_PROFILE.flag) == "1" else None))
             if enabled else None)
    token = _SESSION.set(owner)
    try:
        yield
    finally:
        _SESSION.reset(token)
        if owner is not None and owner.stream is not None:
            try:
                owner.stream.close()
            except OSError:
                owner.unavailable()


@contextmanager
def candidate(*, enabled=True):
    owner = _SESSION.get()
    active = enabled and owner is not None and not owner.failed and owner.visits < MAX_VISITS
    token = _ATTEMPT.set(_Attempt() if active else None)
    try:
        yield
    finally:
        _ATTEMPT.reset(token)


def active():
    return _ATTEMPT.get() is not None


def begin_supervision(training_batch, *, resource_plan=None, enabled=True, previous_steps=0):
    """Reset pending facts for each native dispatch, including capacity retries."""
    attempt = _ATTEMPT.get()
    if attempt is not None:
        attempt.pending_supervision = None
        attribution_hooks.begin(attempt, training_batch, resource_plan, enabled=enabled, previous_steps=previous_steps)
        if enabled:
            try:
                attempt.pending_supervision = supervision.BatchObservation(training_batch, resource_plan)
            except _ERRORS:
                pass


def observe_supervision_row(index, original, gradient_input, plan, targets, mask, multiplier):
    attempt = _ATTEMPT.get()
    pending = None if attempt is None else attempt.pending_supervision
    if pending is not None:
        try:
            pending.capture(index, original, gradient_input, plan, targets, mask, multiplier)
        except _ERRORS:
            pending.failed = True


def observe_applied_rate(rate, previous_steps, completed_steps):
    attempt = _ATTEMPT.get()
    if (attempt is not None and type(previous_steps) is int and type(completed_steps) is int
            and completed_steps == previous_steps + 1 and 1 <= completed_steps <= MAX_CANDIDATE_HORIZON
            and type(rate) in (float, int) and math.isfinite(rate) and rate > 0):
        # A capacity retry must replace, not double-count, the same local step.
        attempt.rates = [item for item in attempt.rates if item["step"] != completed_steps]
        attempt.rates.append({"step": completed_steps, "learning_rate": rate})
        pending = attempt.pending_supervision
        attempt.pending_supervision = None
        attempt.supervision_steps[completed_steps] = None if pending is None else pending.completed()
        if attempt.attribution is not None:
            attempt.attribution.complete(previous_steps=previous_steps, completed_steps=completed_steps, rate=rate)


@contextmanager
def target(role, cohort, generation):
    """Authorize numerical readback solely for the currently scored target cases."""
    context = None
    if active():
        try:
            if role in ("parent", "candidate") and len(cohort.cases) <= MAX_CASES:
                context = (role, cohort.expected_case_digest, generation,
                           {case.goal.goal_id: case for case in cohort.cases if _binary(case.gold) is not None})
        except _ERRORS:
            pass
    token = _TARGET.set(context)
    try:
        yield
    finally:
        _TARGET.reset(token)


def _binary(value):
    if (value.type_name == "Boolean" and getattr(value.state, "value", None) == "VALUE"
            and type(value.value) is bool):
        return value.value
    return None


def _boolean_margin(goal, output):
    """A direct SELECT_BOOLEAN operand is the actual answer, not a route proxy."""
    nodes = goal.expression_or_holes.nodes
    if (goal.output_signature != "Boolean" or goal.allowed_operator_ids != ("SELECT_BOOLEAN",)
            or len(nodes) != 1 or nodes[0].operator_id != "SELECT_BOOLEAN"
            or getattr(output.execution_mode, "value", None) != "INFERENCE"
            or not output.plan.route_only or len(output.plan.decisions) != 1
            or len(output.decisions) != 1 or len(output.committed) != 1):
        return None
    spec, record, committed = output.plan.decisions[0], output.decisions[0], output.committed[0]
    labels = dict(zip(spec.legal_values, spec.semantic_candidates, strict=True))
    if (record.decision_id != spec.decision_id or committed.decision_id != spec.decision_id
            or len(labels) != len(_BOOLEAN) or set(labels.values()) != _BOOLEAN
            or len(record.candidates) != len(_BOOLEAN) or set(record.candidates) != set(labels)
            or committed.value not in labels):
        return None
    scores = record.logits.tolist()
    if len(scores) != len(_BOOLEAN) or any(type(x) not in (float, int) or not math.isfinite(x) for x in scores):
        return None
    logits = {labels[value]: score for value, score in zip(record.candidates, scores, strict=True)}
    margin = logits[("Boolean", "TRUE")] - logits[("Boolean", "FALSE")]
    if not math.isfinite(margin):
        return None
    return margin, labels[committed.value][1] == "TRUE"


def observe_output(goal, generation, output):
    attempt, scope = _ATTEMPT.get(), _TARGET.get()
    if attempt is None or scope is None:
        return
    try:
        role, digest, expected, cases = scope
        case = cases.get(goal.goal_id)
        if (case is None or case.goal != goal or generation != expected
                or output.plan.generation_binding != expected):
            return
        key = (role, digest, expected, case.case_id)
        if len(attempt.margins) >= MAX_MARGIN_OBSERVATIONS or key in attempt.margins:
            return
        attempt.margins[key] = _boolean_margin(goal, output)
    except _ERRORS:
        pass


def _paired_margin(attempt, role, assessment, case_id, answer):
    value = attempt.margins.get((role, assessment.cohort.expected_case_digest,
                                 assessment.generation_digest, case_id))
    return value[0] if value is not None and value[1] is answer else None


def observe_target_pair(parent, candidate_assessment):
    attempt = _ATTEMPT.get()
    if attempt is None:
        return
    try:
        cohort = parent.cohort
        if (len(cohort.cases) > MAX_CASES
                or cohort.expected_case_digest != candidate_assessment.cohort.expected_case_digest
                or cohort.rubric_sha256 != candidate_assessment.cohort.rubric_sha256):
            return
        cases = []
        for case, before, after in zip(cohort.cases, parent.results, candidate_assessment.results, strict=True):
            gold = _binary(case.gold)
            if gold is None:
                continue
            original, terminal = _binary(before.answer), _binary(after.answer)
            cases.append({
                "case_id": case.case_id, "gold": gold,
                "parent_answer": original, "candidate_answer": terminal,
                "parent_margin": _paired_margin(attempt, "parent", parent, case.case_id, original),
                "candidate_margin": _paired_margin(attempt, "candidate", candidate_assessment,
                                                   case.case_id, terminal),
            })
        attempt.pair = {
            "cohort_sha256": cohort.expected_case_digest,
            "assessment_rubric_sha256": cohort.rubric_sha256,
            "case_ids": [case.case_id for case in cohort.cases],
            "parent_execution_generation": parent.generation_digest,
            "candidate_execution_generation": candidate_assessment.generation_digest,
            "cases": cases,
        }
    except _ERRORS:
        attempt.pair = None


def observe_reference_preflight(preflight):
    attribution_hooks.reference_preflight(_SESSION.get(), _ATTEMPT.get(), preflight, _paired_margin, _binary)


def attribution_pending():
    return attribution_hooks.pending(_ATTEMPT.get())


def attribution_evaluation_pending():
    return attribution_hooks.evaluation_pending(_SESSION.get(), _ATTEMPT.get(), _TARGET.get())


def capture_attribution_evaluation(parameters, items, make):
    attribution_hooks.capture_evaluation(_SESSION.get(), _ATTEMPT.get(), _TARGET.get(), parameters, items, make)


def observe_optimizer_attribution(*args):
    attribution_hooks.observe_optimizer(_ATTEMPT.get(), *args)


def finish(how):
    """Only a completed native candidate HOW can anchor a diagnostic receipt."""
    attempt, owner = _ATTEMPT.get(), _SESSION.get()
    if attempt is None or owner is None or attempt.finished:
        return
    attempt.finished = True
    try:
        panel = how.get("target_panel")
        pair = attempt.pair
        decision = how["decision"]
        context = how.get("context") or {}
        # Native HOW candidate identities are not C04 execution generations;
        # its teacher rubric is not the C05 protection-plan assessment rubric.
        # Only the native panel census is the common identity domain.
        if pair is not None and (
                panel is None or pair["case_ids"] != panel.get("case_ids")
                or pair["cohort_sha256"] != panel.get("cohort_sha256")):
            pair = None
        completed_supervision = supervision.summary(attempt.supervision_steps, panel,
                                                    attempted_steps=how["attempted_steps"])
        attribution = attribution_hooks.finish(attempt, how, pair, completed_supervision)
        owner.write({
            **attribution,
            "schema": "bilqis.trainer.candidate-learning-diagnostics/v1",
            "outcome_sha256": how["outcome_sha256"], "attempt_id": how["attempt_id"],
            "teacher_visit": how["teacher_visit"], "retention_decision": decision,
            "teacher_rubric_sha256": context.get("rubric_sha256"),
            "attempted_steps": how["attempted_steps"], "retained_steps": how["retained_steps"],
            "applied_rates": [item for item in sorted(attempt.rates, key=lambda item: item["step"])
                              if item["step"] <= how["attempted_steps"]], "pair": pair,
            "supervision": completed_supervision,
            "margin_semantics": "direct_select_boolean_true_logit_minus_false_logit",
        })
    except _ERRORS:
        owner.unavailable()
