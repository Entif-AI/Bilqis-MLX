"""C05 prospective FOUNDATION target assessment, before candidate execution."""
from dataclasses import dataclass, replace
import os
from weakref import WeakKeyDictionary
from bilqis_mlx.runtime.learning_diagnostics import (
    target as diagnostic_target, observe_reference_preflight,
)

from bilqis_mlx.runtime._factory_retention_support import (
    C05_PROBE_EACH, _cohort, _instruments,
)
from bilqis_mlx.runtime.baseline.currentness import baseline_coverage
from bilqis_mlx.runtime.baseline.accepted_snapshot import current_baseline_evidence
from bilqis_mlx.runtime.capability_retention import EvidenceKind, evaluate_capabilities
from bilqis_mlx.runtime.capability_evaluation import _invalid
from bilqis_mlx.runtime.factory_complete_solver import (
    factory_complete_solver, factory_evaluation_case_from_source,
)
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.semantics.domains import contract_digest

from .local_screen_support import comparison_epoch, foundation_policy, split_cached_rows


_ISSUED = WeakKeyDictionary()


@dataclass(frozen=True, eq=False)
class ProspectiveTarget:
    binding: tuple
    seed: int
    rows: tuple
    assessment: object
    coverage: object
    comparison: object
    visit: object
    cadence: dict
    journal_ordinal: int
    release_sha256: str
    plan_sha256: str
    source_each: int
    teaches_reference: bool = False
    reference_authority: object = None
    fallback_panel: tuple | None = None
    panel_reason: str = "unknown"
    reference_requested: bool = False

    @property
    def skip(self):
        correct, total = self.assessment.score(self.visit.capability_id)
        return (self.visit.capability_id in self.coverage.measured_capabilities
                and total > 0 and correct == total)

    def require(self):
        if (type(self) is not ProspectiveTarget
                or _ISSUED.get(self, (None,))[0] != _fingerprint(self)):
            _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")


def _fingerprint(target):
    return contract_digest((
        target.panel_reason, target.reference_requested, target.binding, target.seed, target.source_each, target.teaches_reference,
        source_content_digest(target.rows),
        getattr(target.reference_authority, "content_sha256", None),
        (None if target.fallback_panel is None else
         (*target.fallback_panel[:2], source_content_digest(target.fallback_panel[2]))),
        target.assessment.digest(), target.coverage, target.comparison,
        target.visit.to_record(), target.cadence,
        target.journal_ordinal, target.release_sha256, target.plan_sha256))


def _binding(parent, cache, release, plan, target_plan):
    return (
        parent.run_id, parent.generation, parent.retained_state.optimizer_step,
        cache.accepted_manifest_sha256, cache.generation_binding,
        release.release_sha256, plan.digest, target_plan.comparison_scope_sha256,
    )



def _taught_panel(offer, target):
    """The first optimizer step delivers this offer in both execution modes."""
    rows = tuple(offer.rows())
    if (offer.capability_id != target or not rows or len(rows) != offer.source_each
            or any(row.get("capability") != target for row in rows)):
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    return offer.source_seed, offer.source_each, rows[:C05_PROBE_EACH]


def _select_panel(source_context, selection, target, reference_seed, reference_rows, strict):
    requested = os.environ.get("BILQIS_TAUGHT_REFERENCE_PANEL") == "1"
    teaches_reference = requested and not strict
    reason = "strict_mode" if strict else "opt_out"
    reference_authority = None
    fallback_panel = None
    if teaches_reference:
        # Pin the source authority once; never redraw halfway through a lesson.
        bound, authority = source_context.draw_bound_rows(
            seed=reference_seed, capability=target, each=len(reference_rows))
        from bilqis_mlx.runtime.source_batch_authority import plan_reference_delivery
        offer = selection.offer
        reason = "content_mismatch"
        if source_content_digest(bound) == source_content_digest(reference_rows):
            if (offer.source_each == len(bound)
                    and source_content_digest(offer.rows()) == source_content_digest(bound)):
                reason = "reference"
            else:
                _, reason = plan_reference_delivery(
                    source_context, offer.rows(), offer.source_authority, bound, authority)
        if reason == "reference":
            seed, rows = reference_seed, tuple(bound)
            source_each = len(rows)
            reference_authority = authority
            fallback_panel = _taught_panel(selection.offer, target)
        else:
            teaches_reference = False
    if not teaches_reference:
        seed, source_each, rows = _taught_panel(selection.offer, target)
    return seed, source_each, rows, teaches_reference, reference_authority, fallback_panel, reason, requested


def prepare_factory_target_preflight(
        source_context, parent, cache, artifact_path, selection, journal_ordinal,
        *, mastery_debt_min_utility=0.05):
    """Score a bounded subset of the actual selected lesson on the accepted parent."""
    from bilqis_mlx.runtime.accepted_priority_visit_contracts import (
        require_priority_cadence_authorization,
    )
    from bilqis_mlx.runtime.factory_retention_owner import (
        bind_current_retention_protection_plan, bind_current_retention_source_rows,
        require_current_retention_source_rows,
    )
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled

    authorization = require_priority_cadence_authorization(selection)
    identity = selection.visit.identity
    if (authorization is None or selection.status != "TEACHER_SELECTED"
            or identity.capability_id not in authorization.authorized_capability_ids
            or identity.generation != parent.generation
            or identity.accepted_manifest_sha256 != cache.accepted_manifest_sha256
            or identity.student_sha256 != cache._candidate_identity_sha256):
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    cadence = authorization.to_record()
    target = identity.capability_id
    release = source_context.release
    bind_current_retention_protection_plan(source_context, parent, cache)
    bind_current_retention_source_rows(source_context, cache, target)
    plan, target_plan, cached_rows = require_current_retention_source_rows(
        cache, release, target)
    authenticated = source_context._accepted_feature_context
    (reference_seed, reference_rows), _ = split_cached_rows(cached_rows, target_plan)
    if strict_mode_enabled():
        reference_cases = tuple(item.case for item in _instruments(
            source_context, parent, artifact_path, reference_rows, seed=reference_seed,
            release_prevalidated=True, authenticated=authenticated))
    else:
        reference_cases = tuple(factory_evaluation_case_from_source(
            source_context, row, semantic_release=authenticated.features.semantic_release)
            for row in reference_rows)
    epoch = comparison_epoch(release, plan, target_plan, reference_cases, parent, cache)
    groups = ((target, target_plan.target_grade_id),)
    ledger, _ = current_baseline_evidence(cache, parent)
    coverage = baseline_coverage(ledger, epoch, groups)
    from .local_screen_support import promoted_coverage
    coverage = promoted_coverage(cache, coverage, target, target_plan.target_grade_id)
    (seed, source_each, rows, teaches_reference, reference_authority,
     fallback_panel, reason, requested) = _select_panel(
        source_context, selection, target, reference_seed, reference_rows, strict_mode_enabled())
    instruments = tuple(_instruments(
        source_context, parent, artifact_path, rows, seed=seed,
        each=source_each, release_prevalidated=True, authenticated=authenticated))
    policy = foundation_policy(
        groups, (), tuple(item.case for item in instruments), coverage, mastery_debt_min_utility)
    cohort = _cohort(
        EvidenceKind.FRESH_TARGET, instruments, groups, release, policy, ((), ()),
        rubric_sha256=plan.rubric_sha256, scope_sha256=target_plan.comparison_scope_sha256,
        source_sha256=plan.source_sha256)
    solver, generation = factory_complete_solver(
        source_context, parent, artifact_path, instruments, execution_cache=cache)
    with diagnostic_target("parent", cohort, generation):
        assessment = evaluate_capabilities(solver, cohort, generation)
    issued = ProspectiveTarget(
        _binding(parent, cache, release, plan, target_plan), seed,
        rows, assessment, coverage, epoch.identity(target), identity, cadence, journal_ordinal,
        release.release_sha256, plan.digest, source_each, teaches_reference, reference_authority,
        fallback_panel, reason, requested)
    _ISSUED[issued] = (_fingerprint(issued), instruments)
    observe_reference_preflight(issued)
    return issued


def require_preflight(preflight):
    if type(preflight) is not ProspectiveTarget:
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    preflight.require()


def require_reusable_preflight(preflight, parent, cache, release, plan, target_plan):
    """Reject stale or skipped authority before candidate assessment preparation."""
    require_preflight(preflight)
    if (preflight.skip
            or preflight.binding != _binding(parent, cache, release, plan, target_plan)):
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")


def reuse_parent_assessment(preflight, parent, cache, release, plan, target_plan,
                            cohort, coverage):
    """Attach actual delivered provenance to the unchanged parent measurements."""
    require_reusable_preflight(preflight, parent, cache, release, plan, target_plan)
    if (preflight.coverage != coverage
            or replace(cohort, training_family_ids=(), training_episode_ids=())
            != preflight.assessment.cohort):
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    return replace(preflight.assessment, cohort=cohort)


def preflight_misses(preflight, parent, cache, release, plan, target_plan, visit):
    """Use the scored parent's source instruments for an available replay slot."""
    from bilqis_mlx.runtime.exact_miss_replay import capture_accepted_parent_exact_misses

    require_reusable_preflight(preflight, parent, cache, release, plan, target_plan)
    if preflight.visit != visit:
        _invalid("BAMF_C05_PROSPECTIVE_TARGET_INVALID")
    _, instruments = _ISSUED[preflight]
    return capture_accepted_parent_exact_misses(
        preflight.assessment, instruments, run_id=parent.run_id,
        accepted_generation=parent.generation,
        accepted_manifest_sha256=cache.accepted_manifest_sha256,
        factory_release_sha256=release.release_sha256,
        retention_policy_epoch_sha256=plan.policy_epoch_sha256)
