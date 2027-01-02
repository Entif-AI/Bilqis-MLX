"""Materialize and authenticate bounded R14 source specimens without training."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import logging
from typing import TYPE_CHECKING

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.factory._model.weakness import WeaknessClassId, classify_weakness
from bilqis_mlx.semantic_sampling import DEFAULT_BINARY_BALANCE
from bilqis_mlx.semantics.domains import contract_digest
from .reference_rehearsal import reference_support_row
from .weakness_search import preservation_draw_candidates, select_preservation_row

if TYPE_CHECKING:
    from .rehearsal import RehearsalPlan


_SOURCE_DRAW_EACH = DEFAULT_BINARY_BALANCE.minimum_total
EXACT_REPLAY_ALREADY_IN_LESSON = "BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON"


def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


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
    exact_replay_overlap: tuple[str, str] | None = None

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


def _materialize_exact_replay(source_context, plan, reserved_rows):
    reason = plan.exact_replay_unavailable_reason
    if plan.exact_miss is None or reason is not None:
        return (), (), (), reason, None
    from bilqis_mlx.errors import BilqisError
    from bilqis_mlx.runtime.exact_miss_replay import materialize_exact_miss
    try:
        row, authority, binding = materialize_exact_miss(
            source_context, plan.exact_miss)
    except BilqisError as error:
        reason = error.context.get("reason")
        if reason != "BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE":
            raise
        return (), (), (), reason, None
    if row["id"] in reserved_rows:
        from bilqis_mlx.runtime.source_execution import source_content_digest
        identity = source_content_digest((row,))
        if source_content_digest((reserved_rows[row["id"]],)) != identity:
            return (), (), (), "BAMF_EXACT_MISS_REPLAY_OVERLAP_DRIFT", None
        # The already reserved row is a distinct, verified source occurrence.
        # Its identity must survive subsequent fitting before ALREADY is realized.
        return (), (), (), EXACT_REPLAY_ALREADY_IN_LESSON, (row["id"], identity)
    return (row,), (binding,), ((row["id"], authority),), None, None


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
    reserved_by_id = {row["id"]: row for row in reserved_rows
                      if isinstance(row, dict) and isinstance(row.get("id"), str)}
    reserved_ids = set(reserved_by_id)
    prior_pairs = tuple(_draw_one(source_context, plan, "prior", cap, ordinal)
                        for cap in plan.prior_capability_ids)
    support_pairs = tuple(_draw_one(source_context, plan, "retention_support", cap, ordinal)
                          for cap in plan.retention_support_capability_ids)
    (exact_replay, exact_bindings, exact_authorities,
     exact_replay_unavailable_reason, exact_replay_overlap) = (
        _materialize_exact_replay(source_context, plan, reserved_by_id))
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
        (None if plan.exact_miss is None else plan.exact_miss["exact_miss_sha256"]),
        exact_replay_overlap)
    _validate_materialized_rows(rows)
    return rows
