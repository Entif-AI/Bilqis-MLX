"""Authority-bounded R14 rehearsal planning for native BAMF lessons."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.factory_retention_owner import require_current_retention_plan
from bilqis_mlx.runtime.priority_rejection_replay import (
    current_exact_misses, current_structural_weaknesses,
)
from bilqis_mlx.semantics.domains import contract_digest
from .reference_rehearsal import compile_reference_support
from .rehearsal_materialization import (
    EXACT_REPLAY_ALREADY_IN_LESSON, RehearsalRows, _binding, _seed,
    materialize_rehearsal_rows,
)


EXACT_REPLAY_POLICY_VERSION = "bilqis.bamf.exact-miss-replay-policy/v1"
EXACT_REPLAY_MAX_SPECIMENS_PER_HORIZON = 1


def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


@dataclass(frozen=True)
class RehearsalPlan:
    target_capability_id: str
    target_grade_id: str
    prior_capability_ids: tuple[str, ...]
    retention_support_capability_ids: tuple[str, ...]
    weakness_records: tuple[dict, ...]
    protection_plan_sha256: str
    active_grade_definition_sha256: str
    active_grade_activation_sha256: str
    identity: str
    exact_miss: dict | None = None
    enrolled_support: tuple[tuple[str, int], ...] = ()
    support_misses: tuple[tuple[str, tuple[int, ...]], ...] = ()
    exact_replay_unavailable_reason: str | None = None
    taught_reference: tuple | None = None
    reference_support: Mapping | None = None


def _enrollment_support_misses(context, parent, active, enrolled, steps_per_visit):
    repeated = tuple((cap, count) for cap, count in enrolled
                     if steps_per_visit is None or steps_per_visit > count)
    if not repeated:
        return ()
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_misses
    return enrollment_misses(context, parent, active.activation_sha256, repeated)


def _select_exact_replay(exact_candidates, protection):
    exact_replay_unavailable_reason = None
    for miss in exact_candidates:
        if (miss["factory_release_sha256"] != protection.factory_release_sha256
                or miss["accepted_generation"] != protection.accepted_generation
                or miss["accepted_manifest_sha256"]
                != protection.accepted_manifest_sha256
                or miss["rubric_sha256"] != protection.rubric_sha256
                or miss["source_sha256"] != protection.source_sha256
                or miss["retention_policy_epoch_sha256"]
                != protection.policy_epoch_sha256):
            exact_replay_unavailable_reason = "BAMF_EXACT_MISS_REPLAY_CURRENTNESS_DRIFT"
            break
    exact_miss = (
        exact_candidates[0] if exact_candidates else None)
    return exact_miss, exact_replay_unavailable_reason


def compile_rehearsal_plan(run_dir, parent, cache, source_context, selection, *,
                           preflight=None, steps_per_visit=None) -> RehearsalPlan:
    """Compile WHAT to rehearse from R05/R13 authority without choosing curriculum."""
    capability = selection.offer.capability_id
    protection, target = require_current_retention_plan(
        cache, source_context.release, capability)
    execution = source_context.release.execution_plan.capability_map[capability]
    if target.target_grade_id != execution.grade_id:
        _invalid("BAMF_REHEARSAL_GRADE_AUTHORITY_DRIFT")
    from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade
    active = read_active_generated_grade(Path(run_dir), repair=False)
    if capability not in active.member_capability_ids:
        _invalid("BAMF_REHEARSAL_TARGET_OUTSIDE_ACTIVE_GRADE")
    from bilqis_mlx.runtime.retention.protection_plan import ProtectionReason
    prior_reasons = {ProtectionReason.PREREQUISITE, ProtectionReason.CONSTITUENT}
    prior = tuple(sorted({
        edge.capability_id for edge in target.affected_edges
        if edge.reason in prior_reasons
        and edge.capability_id in set(target.protected_capability_ids)
    }))
    support = tuple(
        item for item in target.protected_capability_ids if item not in set(prior))
    enrolled = tuple(
        (cap, source_context.execution_for(cap).exam_item_count)
        for cap in support if cap in active.member_capability_ids)
    if preflight is not None:
        enrolled += ((capability, execution.exam_item_count),)
    support_misses = _enrollment_support_misses(
        source_context, parent, active, enrolled, steps_per_visit)
    weaknesses = current_structural_weaknesses(
        run_dir, parent, cache, source_context, selection, capability)
    weakness_records = tuple(item["weakness"] for item in weaknesses)
    exact_candidates = current_exact_misses(
        run_dir, parent, cache, capability)
    if not exact_candidates and preflight is not None:
        from bilqis_mlx.runtime.retention.local_preflight import preflight_misses
        exact_candidates = preflight_misses(
            preflight, parent, cache, source_context.release, protection, target,
            selection.visit.identity)
    exact_miss, exact_replay_unavailable_reason = _select_exact_replay(
        exact_candidates, protection)
    from .taught_reference import compile_taught_reference
    taught_reference = compile_taught_reference(preflight)
    payload = {
        "schema": "bilqis.bamf.rehearsal-plan/v1",
        **({"taught_reference": taught_reference[:3]} if taught_reference else {}),
        "target_capability_id": capability,
        "target_grade_id": target.target_grade_id,
        "prior_capability_ids": prior,
        "retention_support_capability_ids": support,
        "enrolled_support": enrolled,
        "support_misses": support_misses,
        "weakness_evidence_sha256": tuple(
            item["weakness_evidence_sha256"] for item in weakness_records),
        "exact_replay_policy_version": EXACT_REPLAY_POLICY_VERSION,
        "exact_replay_max_specimens_per_horizon":
            EXACT_REPLAY_MAX_SPECIMENS_PER_HORIZON,
        "exact_miss_sha256": (
            None if exact_miss is None else exact_miss["exact_miss_sha256"]),
        "protection_plan_sha256": protection.digest,
        "active_grade_definition_sha256": active.definition.definition_sha256,
        "active_grade_activation_sha256": active.activation_sha256,
    }
    return RehearsalPlan(
        capability, target.target_grade_id, prior, support, weakness_records,
        protection.digest, active.definition.definition_sha256,
        active.activation_sha256, contract_digest(payload), exact_miss=exact_miss,
        enrolled_support=enrolled, support_misses=support_misses,
        exact_replay_unavailable_reason=exact_replay_unavailable_reason,
        taught_reference=taught_reference,
        reference_support=compile_reference_support(
            source_context, parent, cache, capability, support, _binding,
            steps=steps_per_visit,
            visit_id=selection.visit.identity.visit_id if steps_per_visit else ""))


__all__ = (
    "RehearsalPlan", "RehearsalRows", "compile_rehearsal_plan",
    "materialize_rehearsal_rows",
)
