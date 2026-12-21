"""Current accepted-learner C05 observations, not certification authority."""
from dataclasses import asdict, dataclass, replace
from enum import Enum
from fractions import Fraction

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.learning.teacher_lineage_records import valid_hex
from bilqis_mlx.runtime.outcomes.observations import SCORE_FIELDS
from bilqis_mlx.runtime.state import _fingerprint

_CERTIFICATION_DEBT_PRIORITY = 4


class CompetenceEvidenceState(str, Enum):
    MEASURED_DEFICIENT = "MEASURED_DEFICIENT"
    MEASURED_COMPETENT = "MEASURED_COMPETENT"
    UNMEASURED = "UNMEASURED"
    STALE = "STALE"
    INCOMPATIBLE = "INCOMPATIBLE"


@dataclass(frozen=True)
class CompetenceScore:
    correct: int
    total: int
    kind: str
    outcome_sha256: str

    @property
    def accuracy(self):
        return Fraction(self.correct, self.total)


@dataclass(frozen=True)
class CapabilityCompetence:
    reference: CompetenceScore | None = None
    target: CompetenceScore | None = None
    reference_conflict: bool = False
    currentness_issue: CompetenceEvidenceState | None = None
    failed_obligations: tuple[str, ...] = ()
    regressed_on_acceptance: bool = False

    @property
    def deficit(self):
        if self.reference is not None and self.reference.accuracy < 1:
            return self.reference
        if self.target is not None and self.target.accuracy < 1:
            return self.target
        return None

    @property
    def priority(self):
        # Prefer the current reference for each capability; a fresh target
        # sample supplies its score when no comparable reference exists.
        deficit = self.deficit
        if self.reference is not None and self.reference.accuracy < 1:
            return 0, self.reference.accuracy
        if self.reference is None and deficit is not None:
            return 0, deficit.accuracy
        # Certification debt remains schedulable, but is not a license to
        # teach a stronger capability before a measured weaker one.
        if self.failed_obligations:
            return 1, Fraction(0)
        if self.reference is None:
            return 2, Fraction(0)
        if deficit is not None:
            return 3, deficit.accuracy
        return _CERTIFICATION_DEBT_PRIORITY, Fraction(1)

    @property
    def state(self):
        if self.reference_conflict:
            return CompetenceEvidenceState.INCOMPATIBLE
        if self.deficit is not None or self.failed_obligations:
            return CompetenceEvidenceState.MEASURED_DEFICIENT
        if self.reference is not None or self.target is not None:
            return CompetenceEvidenceState.MEASURED_COMPETENT
        return self.currentness_issue or CompetenceEvidenceState.UNMEASURED

    def to_record(self):
        deficit = self.deficit
        if deficit is not None:
            reason = deficit.kind + "_DEFICIT"
        elif self.failed_obligations:
            reason = "FAILED_OBLIGATION"
        elif self.reference is not None:
            # A perfect comparable competence observation is not itself proof of
            # certification, coverage, or graduation debt. Those obligations and
            # their owners live on the lawful teaching frontier.
            reason = "REFERENCE_PERFECT_NONDEFICIT"
        elif self.reference_conflict:
            reason = "REFERENCE_CONFLICT"
        elif self.target is not None:
            reason = "TARGET_PERFECT_UNCONFIRMED"
        elif self.currentness_issue is not None:
            reason = self.currentness_issue.value
        else:
            reason = "UNMEASURED"
        record = asdict(self)
        # The flag is a process-local cadence input; the paired score receipt
        # remains the durable authority, not a second serialized claim.
        del record["regressed_on_acceptance"]
        if not self.failed_obligations:
            del record["failed_obligations"]
        return {**record, "state": self.state.value, "reason": reason}


UNKNOWN_COMPETENCE = CapabilityCompetence()


def instructional_members(ready, competence):
    """Defer perfect references while actionable deficits or unknowns remain.

    Contrary target-sample evidence remains an actionable deficit. If all
    references are perfect, the lawful frontier still owns any distinct reason a
    READY member remains schedulable; competence must not invent that obligation.
    """
    ready = tuple(ready)
    active = tuple(cap for cap in ready
                   if competence.get(cap, UNKNOWN_COMPETENCE).priority[0]
                   < _CERTIFICATION_DEBT_PRIORITY)
    return active or ready


def _deficit_weight(score, attempts=0):
    """Remaining error ratio per unit of teaching exposure."""
    return (1 - score.priority[1]) / (1 + attempts)


def weak_instructional_members(ready, competence, exposure=None):
    """Admit alternatives competitive with the best member's next visit.

    The comparison is relative: a candidate's unused turn competes against
    the best deficit after one additional visit, not a fixed accuracy cutoff.
    Accumulated recovery attempts reduce weight, admitting other weaknesses.
    """
    exposure = exposure or {}
    active = instructional_members(ready, competence)
    measured = tuple(cap for cap in active
                     if competence.get(cap, UNKNOWN_COMPETENCE).priority[0] == 0)
    if measured:
        next_weight = max(_deficit_weight(competence[cap], exposure.get(cap, 0) + 1)
                          for cap in measured)
        return tuple(cap for cap in measured
                     if _deficit_weight(competence[cap], exposure.get(cap, 0)) >= next_weight)
    if not active:
        return ()
    floor = min(competence.get(cap, UNKNOWN_COMPETENCE).priority for cap in active)
    return tuple(cap for cap in active
                 if competence.get(cap, UNKNOWN_COMPETENCE).priority == floor)


def teaching_priority(score, attempts=0):
    """Rank by exposure-adjusted deficit, with a relative restoration boost."""
    tier, accuracy = score.priority
    if tier == 0:
        weight = _deficit_weight(score, attempts)
        if score.regressed_on_acceptance:
            weight *= Fraction(3, 2)
        return tier, -weight
    return tier, accuracy


def lowest_instructional_members(ready, competence, exposure=None):
    """Order the remaining unattempted pool, not the whole curriculum."""
    ready = tuple(ready)
    if not ready:
        return ()
    exposure = exposure or {}
    rank = lambda cap: teaching_priority(
        competence.get(cap, UNKNOWN_COMPETENCE), exposure.get(cap, 0))
    floor = min(map(rank, ready))
    return tuple(cap for cap in ready if rank(cap) == floor)


def _validated_scores(scores):
    if not isinstance(scores, (list, tuple)):
        return None
    result = {}
    for row in scores:
        if not isinstance(row, (tuple, list)) or len(row) != len(SCORE_FIELDS):
            return None
        cap, before, after, total = row
        if (not isinstance(cap, str) or cap in result
                or any(type(value) is not int for value in (before, after, total))
                or total <= 0 or not 0 <= before <= total or not 0 <= after <= total):
            return None
        result[cap] = (before, after, total)
    return result


def _reference_rows(observation, scores, target):
    decision = observation["decision"]
    if not valid_hex(decision.get("retention_protection_plan_sha256"), SHA256_HEX_LENGTH):
        return {}
    if ("fixed_reference_scores" in observation
            or "fixed_reference_cohort_sha256" in observation):
        reference = _validated_scores(observation.get("fixed_reference_scores"))
        if (reference is None
                or not valid_hex(observation.get("fixed_reference_cohort_sha256"),
                                 SHA256_HEX_LENGTH)
                or target not in reference or reference.keys() != scores.keys()
                or any(reference[cap] != row for cap, row in scores.items() if cap != target)):
            return {}
        return reference
    # Legacy ordinary C05 signed deterministic peer references, but never
    # the fixed reference of the independently sampled target itself.
    protected = observation.get("protected_capabilities")
    if (not isinstance(protected, (list, tuple))
            or "candidate_evidence" not in observation
            or observation["candidate_evidence"] is not None
            or observation.get("proposal_id") is not None):
        return {}
    return {cap: row for cap, row in scores.items() if cap != target and cap in protected}


def _score_rows(observation, target, accepted, members):
    scores = _validated_scores(observation.get("scores"))
    digest = observation.get("outcome_sha256")
    if scores is None or not valid_hex(digest, SHA256_HEX_LENGTH):
        return ()
    target_rows = {target: scores[target]} if target in scores else {}
    result = []
    for kind, rows in (("TARGET_SAMPLE", target_rows),
                       ("FIXED_REFERENCE", _reference_rows(observation, scores, target))):
        for cap, (before, after, total) in rows.items():
            if cap in members:
                result.append((cap, CompetenceScore(
                    after if accepted else before, total, kind, digest)))
    return tuple(result)


def _compatibility_issue(observation, target, visit_id, generation, manifest,
                         accepted, release_sha256, contexts):
    if not isinstance(observation, dict):
        return "INCOMPATIBLE"
    context = observation.get("context")
    visit = observation.get("teacher_visit")
    decision = observation.get("decision")
    if not all(isinstance(item, dict) for item in (context, visit, decision)):
        return "INCOMPATIBLE"
    expected = contexts.get(target)
    if (visit.get("generation") != generation
            or visit.get("accepted_manifest_sha256") != manifest):
        return "STALE"
    if (expected is None
            or visit.get("capability_id") != target
            or visit.get("visit_id") != visit_id
            or decision.get("decision") != ("PROVISIONAL" if accepted else "REJECT")
            or context.get("factory_release_sha256") != release_sha256
            or any(context.get(key) != value for key, value in expected.items())):
        return "INCOMPATIBLE"
    return None


def current_competence(parent, cache, release, program, members, rejections):
    """Read accepted-after and authenticated current-parent-before scores."""
    members = set(members)
    bindings = release.source_bindings.by_capability
    grades = {cap.id: grade for grade in program.grades for cap in grade.capabilities}
    contexts = {}
    reference, target_scores, conflicts, currentness = {}, {}, set(), {}
    regressed = set()

    def mark_currentness(observation, issue):
        rows = _validated_scores(observation.get("scores")) if isinstance(observation, dict) else None
        if rows is None:
            return
        for cap in rows:
            if (cap in members
                    and currentness.get(cap) is not CompetenceEvidenceState.INCOMPATIBLE):
                currentness[cap] = issue

    def consume(observation, target, visit_id, generation, manifest, accepted):
        if target not in contexts and target in grades and target in bindings:
            grade = grades[target]
            contexts[target] = {
                "grade": grade.id, "rubric_sha256": grade.assessment_sha256,
                "grade_definition_sha256": _fingerprint(asdict(grade)),
                "source_binding_sha256": _fingerprint(asdict(bindings[target])),
            }
        issue = _compatibility_issue(
            observation, target, visit_id, generation, manifest,
            accepted, release.release_sha256, contexts)
        if issue is not None:
            mark_currentness(observation, CompetenceEvidenceState(issue))
            return
        if accepted and valid_hex(observation.get("outcome_sha256"), SHA256_HEX_LENGTH):
            scores = _validated_scores(observation.get("scores"))
            if scores is not None:
                for cap, (before, after, _total) in _reference_rows(
                        observation, scores, target).items():
                    if cap in members and after < before:
                        regressed.add(cap)
        for cap, score in _score_rows(observation, target, accepted, members):
            if score.kind == "TARGET_SAMPLE":
                target_scores[cap] = score
                continue
            prior = reference.get(cap)
            if prior is not None and (prior.correct, prior.total) != (
                    score.correct, score.total):
                # Conflicting fixed scores at one checkpoint are not authority.
                conflicts.add(cap)
            reference[cap] = score

    for event in parent.outbox:
        if not (isinstance(event, dict)
                and event.get("event") == "BAMF_C16_3_ACCEPTED"
                and event.get("capability") in members):
            continue
        observation = event.get("how_outcome")
        if (event.get("parent_generation") != parent.generation - 1
                or event.get("accepted_manifest_sha256") != parent.parent_manifest_sha256
                or event.get("optimizer_step") != parent.retained_state.optimizer_step):
            mark_currentness(observation, CompetenceEvidenceState.STALE)
            continue
        consume(observation, event.get("capability"), event.get("visit_id"),
                parent.generation - 1, parent.parent_manifest_sha256, True)
    for capability, visit_id, _reason, _receipt, evidence in rejections:
        consume(evidence.get("how_outcome"), capability, visit_id,
                cache.generation, cache.accepted_manifest_sha256, False)
    return {
        cap: CapabilityCompetence(
            None if cap in conflicts else reference.get(cap), target_scores.get(cap),
            cap in conflicts, currentness.get(cap),
            regressed_on_acceptance=cap in regressed and cap not in conflicts)
        for cap in members
    }


def priority_competence_snapshot(run_dir, parent, cache, release, program, members):
    """Project competence and recency from one authenticated rejection read."""
    if program is None:
        return {}, None
    from .priority_rejection_replay import rejection_priority_snapshot
    snapshot = rejection_priority_snapshot(run_dir, parent, cache)
    return current_competence(parent, cache, release, program, members, snapshot[2]), snapshot


def fill_missing_references(competence, measure):
    """Do not rank stale/unknown members below established scores without measuring."""
    missing = tuple(sorted(cap for cap, score in competence.items()
                           if score.reference is None))
    if not missing:
        return competence
    measured = measure(missing)
    return {
        cap: (replace(score, reference=CompetenceScore(
            *measured[cap][:2], "FIXED_REFERENCE_PROBE", measured[cap][2]),
            reference_conflict=False, currentness_issue=None)
              if cap in measured else score)
        for cap, score in competence.items()
    }


def with_failed_obligations(competence, epoch, checkpoint_sha256, optimizer_step):
    """Keep failed current obligations teachable without inventing a score."""
    from bilqis_mlx.factory.autonomy import obligations_for_capability

    latest = {r.obligation_id: r for r in epoch.evidence_ledger.receipts}
    failed = {key for key, receipt in latest.items()
              if not receipt.passed and receipt.checkpoint_sha256 == checkpoint_sha256
              and receipt.optimizer_step == optimizer_step}
    if not failed:
        return competence
    updated = dict(competence)
    for capability, observation in competence.items():
        obligations = obligations_for_capability(
            epoch.current_release, capability, plan=epoch.autonomy_plan)
        missing = tuple(item.obligation_id for item in obligations
                        if item.obligation_id in failed)
        if missing:
            updated[capability] = replace(observation, failed_obligations=missing)
    return updated
