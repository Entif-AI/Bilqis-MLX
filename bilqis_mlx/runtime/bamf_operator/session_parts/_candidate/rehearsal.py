"""Authority-bounded R14 rehearsal planning for native BAMF lessons."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
from functools import lru_cache
from pathlib import Path
from typing import Mapping

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.factory._model.weakness import WeaknessClassId, classify_weakness
from bilqis_mlx.runtime.factory_retention_owner import require_current_retention_plan
from bilqis_mlx.runtime.priority_rejection_replay import (
    current_exact_misses, current_structural_weaknesses,
)
from bilqis_mlx.semantic_sampling import DEFAULT_BINARY_BALANCE
from bilqis_mlx.semantics.domains import contract_digest
from .reference_rehearsal import compile_reference_support, reference_support_row
from .weakness_search import preservation_draw_candidates, select_preservation_row


_SOURCE_DRAW_EACH = DEFAULT_BINARY_BALANCE.minimum_total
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


@dataclass(frozen=True)
class RehearsalRows:
    prior: tuple[dict, ...] = ()
    preservation: tuple[dict, ...] = ()
    retention_support: tuple[dict, ...] = ()
    exact_replay: tuple[dict, ...] = ()
    bindings: tuple[dict, ...] = ()
    authorities: tuple[tuple[str, object], ...] = ()
    exact_replay_unavailable_reason: str | None = None
    exact_replay_selected_sha256: str | None = None

    @property
    def by_id(self) -> dict[str, str]:
        return {
            **{row["id"]: "prior" for row in self.prior},
            **{row["id"]: "preservation" for row in self.preservation},
            **{row["id"]: "retention_support" for row in self.retention_support},
            **{row["id"]: "exact_miss_replay" for row in self.exact_replay},
        }

    @property
    def bindings_by_id(self) -> dict[str, dict]:
        return {item["row_id"]: item for item in self.bindings}

    @property
    def authorities_by_id(self) -> dict[str, object]:
        return dict(self.authorities)


def _seed(plan: RehearsalPlan, role: str, capability: str, ordinal: int) -> int:
    digest = hashlib.sha256(
        f"{plan.identity}|{role}|{capability}|{ordinal}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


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


def _binding(source_context, row, authority, *, role, capability, seed, each):
    execution = source_context.execution_for(capability)
    family = row.get("source_family_id")
    if not isinstance(family, str) or not family:
        family = contract_digest({
            "schema": "bilqis.mlx.source-draw-family/v1",
            "provider": execution.provider_id,
            "implementation": execution.provider_implementation_sha256,
            "capability": capability,
        })
    episode = row.get("episode_id")
    if not isinstance(episode, str) or not episode:
        episode = row["id"]
    if (authority.capability_id != capability or authority.seed != seed
            or authority.each != each or authority.source_family_id != family):
        _invalid("BAMF_REHEARSAL_SOURCE_AUTHORITY_DRIFT")
    return {
        "row_id": row["id"], "role": role, "capability": capability,
        "seed": seed, "each": each, "source_family_id": family,
        "episode_id": episode,
    }


def _draw_one(source_context, plan, role, capability, ordinal):
    reference = reference_support_row(plan, role, capability, ordinal)
    if reference is not None:
        return reference
    each = dict(plan.enrolled_support).get(capability) if role == "retention_support" else None
    if each is None:
        each = _SOURCE_DRAW_EACH
        seed = index = _seed(plan, role, capability, ordinal)
    else:
        from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_seed
        seed = enrollment_seed(plan.active_grade_activation_sha256, capability)
        index = _seed(plan, role, capability, 0) + ordinal
        missed = dict(plan.support_misses).get(capability)
        if missed and ordinal > each:
            index = missed[index % len(missed)]
    rows, parent_authority = source_context.draw_bound_rows(
        seed=seed, capability=capability, each=each)
    rows = tuple(rows)
    if (len(rows) != each
            or any(row.get("capability") != capability for row in rows)):
        _invalid("BAMF_REHEARSAL_SOURCE_DRAW_INVALID")
    row = rows[index % len(rows)]
    authority = source_context.bind_authorized_subset_rows(
        rows, (row,), parent_authority)
    return row, _binding(
        source_context, row, authority, role=role, capability=capability,
        seed=seed, each=1), authority


def _materialize_exact_replay(source_context, plan, reserved_ids):
    reason = plan.exact_replay_unavailable_reason
    if plan.exact_miss is None or reason is not None:
        return (), (), (), reason
    from bilqis_mlx.errors import BilqisError
    from bilqis_mlx.runtime.exact_miss_replay import materialize_exact_miss
    try:
        row, authority, binding = materialize_exact_miss(
            source_context, plan.exact_miss)
    except BilqisError as error:
        reason = error.context.get("reason")
        if reason != "BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE":
            raise
        return (), (), (), reason
    if row["id"] in reserved_ids:
        return (), (), (), "BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON"
    return (row,), (binding,), ((row["id"], authority),), None


@lru_cache(maxsize=64)
def _warn_missing(capability, signature):
    logging.getLogger(__name__).warning(
        "BAMF_REHEARSAL_WEAKNESS_SPECIMEN_UNAVAILABLE: %s %.12s, bounded source search exhausted, skipping optional row",
        capability, signature)


def _materialize_preservation(source_context, plan, ordinal, reserved):
    if not plan.weakness_records:
        return (), (), ()
    from bilqis_mlx.runtime.structural_weakness_capture import _provider_for_context
    execution, adapter, admitted = _provider_for_context(source_context, plan.target_capability_id)
    preservation, bindings, authorities = [], [], []
    for record in plan.weakness_records:
        weakness = WeaknessClassId.from_record(record["weakness_class"])
        historical = set(record.get("historical_source_ids") or ())

        def draws(weakness=weakness):
            for seed, each in preservation_draw_candidates(
                    plan, weakness, ordinal, execution, adapter, _seed, _SOURCE_DRAW_EACH):
                drawn, parent = source_context.draw_bound_rows(
                    seed=seed, capability=plan.target_capability_id, each=each)
                candidates = tuple(drawn)
                if (len(candidates) != each
                        or any(row.get("capability") != plan.target_capability_id for row in candidates)):
                    _invalid("BAMF_REHEARSAL_SOURCE_DRAW_INVALID")
                yield seed, candidates, parent

        def matches(row, weakness=weakness):
            classified = classify_weakness(adapter, execution, row, provider_descriptor=admitted)
            return classified is not None and classified.class_sha256 == weakness.class_sha256

        selected = select_preservation_row(draws(), historical, reserved, matches)
        if selected is None:
            _warn_missing(plan.target_capability_id, weakness.class_sha256)
            continue
        seed, candidates, parent, row = selected
        authority = source_context.bind_authorized_subset_rows(candidates, (row,), parent)
        bindings.append(_binding(source_context, row, authority, role="preservation",
            capability=plan.target_capability_id, seed=seed, each=1))
        authorities.append((row["id"], authority))
        preservation.append(row)
        reserved.add(row["id"])
    return tuple(preservation), tuple(bindings), tuple(authorities)


def _validate_materialized_rows(rows):
    ids = [row["id"] for row in (
        *rows.prior, *rows.preservation, *rows.retention_support, *rows.exact_replay)]
    if len(ids) != len(set(ids)):
        _invalid("BAMF_REHEARSAL_ROW_ID_COLLISION")
    if set(ids) != set(rows.bindings_by_id):
        _invalid("BAMF_REHEARSAL_BINDING_COVERAGE_INVALID")
    if set(ids) != set(rows.authorities_by_id):
        _invalid("BAMF_REHEARSAL_AUTHORITY_COVERAGE_INVALID")


def materialize_rehearsal_rows(
        source_context, plan: RehearsalPlan, ordinal: int, *, reserved_rows=()) -> RehearsalRows:
    """Materialize fresh rows for an already-compiled plan; never expand its scope."""
    reserved_ids = {row["id"] for row in reserved_rows
                    if isinstance(row, dict) and isinstance(row.get("id"), str)}
    prior_pairs = tuple(_draw_one(source_context, plan, "prior", cap, ordinal)
                        for cap in plan.prior_capability_ids)
    support_pairs = tuple(_draw_one(source_context, plan, "retention_support", cap, ordinal)
                          for cap in plan.retention_support_capability_ids)
    exact_replay, exact_bindings, exact_authorities, exact_replay_unavailable_reason = (
        _materialize_exact_replay(source_context, plan, reserved_ids))
    reserved_ids.update(row["id"] for row in exact_replay)
    reserved_ids.update(pair[0]["id"] for pair in (*prior_pairs, *support_pairs))
    preservation, preservation_bindings, preservation_authorities = (
        _materialize_preservation(source_context, plan, ordinal, reserved_ids))
    target = plan.target_capability_id
    if target in dict(plan.enrolled_support):
        practice = _draw_one(source_context, plan, "retention_support", target, ordinal)
        if practice[0]["id"] not in reserved_ids:
            support_pairs += (practice,)
    prior = tuple(row for row, _binding_record, _authority in prior_pairs)
    support = tuple(row for row, _binding_record, _authority in support_pairs)
    bindings = [record for _row, record, _authority in (*prior_pairs, *support_pairs)]
    authorities = [(row["id"], authority)
                   for row, _record, authority in (*prior_pairs, *support_pairs)]
    bindings.extend((*exact_bindings, *preservation_bindings))
    authorities.extend((*exact_authorities, *preservation_authorities))
    rows = RehearsalRows(
        prior, preservation, support, exact_replay,
        tuple(bindings), tuple(authorities), exact_replay_unavailable_reason,
        (None if plan.exact_miss is None else plan.exact_miss["exact_miss_sha256"]))
    _validate_materialized_rows(rows)
    return rows


__all__ = (
    "RehearsalPlan", "RehearsalRows", "compile_rehearsal_plan",
    "materialize_rehearsal_rows",
)
