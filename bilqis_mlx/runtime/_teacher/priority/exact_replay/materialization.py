"""Exact source-authorized specimen reconstruction for remedial replay."""
from __future__ import annotations

from collections.abc import Mapping

from bilqis_mlx.runtime.factory_task_template import _source_view
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.semantics.domains import contract_digest

from .identity import EXACT_REPLAY_ROLE, _invalid, validate_exact_miss_record


EXACT_REPLAY_LOWERED_ARITY = 2


def materialize_exact_miss(source_context, miss: Mapping):
    """Redraw the bounded source cohort and bind only the exact failed specimen."""
    miss = validate_exact_miss_record(miss)
    release = getattr(source_context, "release", None)
    if getattr(release, "release_sha256", None) != miss["factory_release_sha256"]:
        _invalid("BAMF_EXACT_MISS_REPLAY_RELEASE_DRIFT")
    rows, parent_authority = source_context.draw_bound_rows(
        seed=miss["source_seed"], capability=miss["capability_id"],
        each=miss["source_each"])
    rows = tuple(rows)
    authority_episodes = tuple(getattr(parent_authority, "episode_ids", ()))
    authority_family = getattr(parent_authority, "source_family_id", None)
    matches = []
    for index, row in enumerate(rows):
        if (row.get("id") != miss["case_id"]
                or source_content_digest((_source_view(row),)) != miss["source_row_sha256"]):
            continue
        family = row.get("source_family_id") or authority_family
        episode = row.get("episode_id") or (
            authority_episodes[index] if index < len(authority_episodes) else row.get("id"))
        if family == miss["source_family_id"] and episode == miss["episode_id"]:
            matches.append(row)
    if len(matches) != 1:
        _invalid("BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    row = matches[0]
    from bilqis_mlx.factory.generation import runtime_adapter_for_release
    from bilqis_mlx.source_adapters.task_goal_registry import require_task_goal_lowerer
    execution = source_context.release.execution_plan.capability_map.get(
        miss["capability_id"])
    if execution is None:
        _invalid("BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    adapter = runtime_adapter_for_release(
        source_context.source_root, source_context.graph,
        source_context.release, source_context.source_registry, execution,
        drift_code="BAMF_C04_FACTORY_TASK_ADAPTER_DRIFT")
    try:
        lowerer = require_task_goal_lowerer(
            execution.provider_id, adapter.descriptor.implementation_sha256)
    except ValueError:
        _invalid("BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    authenticated = getattr(source_context, "_accepted_feature_context", None)
    semantic_release = getattr(getattr(authenticated, "features", None),
                               "semantic_release", None)
    if not isinstance(semantic_release, str) or not semantic_release:
        _invalid("BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    lowered = lowerer.lower(
        _source_view(row), semantic_release=semantic_release,
        source_root=source_context.source_root, graph=source_context.graph,
        release=source_context.release, capability=execution,
        operator_registry=source_context.operator_registry_for(semantic_release))
    if (not isinstance(lowered, tuple) or len(lowered) != EXACT_REPLAY_LOWERED_ARITY
            or lowerer.implementation_sha256 != miss["lowerer_sha256"]
            or contract_digest(lowered[0]) != miss["goal_sha256"]
            or contract_digest(lowered[1]) != miss["source_binding_sha256"]):
        _invalid("BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    authority = source_context.bind_authorized_subset_rows(
        rows, (row,), parent_authority)
    return row, authority, {
        "row_id": row["id"], "role": EXACT_REPLAY_ROLE,
        "capability": miss["capability_id"], "seed": authority.seed,
        "each": authority.each, "source_family_id": miss["source_family_id"],
        "episode_id": miss["episode_id"],
        "exact_miss_sha256": miss["exact_miss_sha256"],
    }
