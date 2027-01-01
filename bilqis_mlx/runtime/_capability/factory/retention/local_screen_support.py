"""Shared helpers for the target-first FOUNDATION retention screen."""
from bilqis_mlx.profiling import diagnostic_clock

from bilqis_mlx.runtime._factory_retention_support import (
    C05_PROBE_EACH,
    C05_PROTECTED_REFERENCE_LOSS,
    _instruments,
)
from bilqis_mlx.runtime.baseline.currentness import (
    BaselineComparisonEpoch,
    BaselineCoverage,
)
from bilqis_mlx.runtime.capability_evaluation import _invalid
from bilqis_mlx.runtime.capability_retention import case_census_digest
from bilqis_mlx.runtime.capability_retention_foundation import (
    FoundationRetentionPolicy,
    mastery_debt_utility_margin_units,
)
from bilqis_mlx.semantics.domains import contract_digest


def observe(observer, **fields):
    if observer is None:
        return
    try:
        observer(fields)
    except Exception:
        # Retention profiling is observational and cannot gate C05 authority.
        pass


def elapsed(observer, field, started):
    if observer is None or started is None:
        return
    observe(observer, **{field: max(0.0, diagnostic_clock() - started)})


def solver_profile(observer, prefix, *solvers):
    shared = scalar = rows = padded = attention = 0
    largest_rows = largest_positions = 0
    for solver in solvers:
        telemetry_for = getattr(solver, "telemetry_for", None)
        if not callable(telemetry_for):
            continue
        try:
            telemetry = telemetry_for()
        except Exception:
            continue
        if not isinstance(telemetry, dict):
            continue
        shared += int(telemetry.get("shared_backbone_launches", 0) or 0)
        scalar += int(telemetry.get("scalar_neural_launches", 0) or 0)
        rows += int(telemetry.get("shared_backbone_rows", 0) or 0)
        padded += int(telemetry.get("shared_backbone_padded_positions", 0) or 0)
        attention += int(telemetry.get("shared_backbone_attention_cells", 0) or 0)
        largest_rows = max(
            largest_rows, int(telemetry.get("largest_shared_rows", 0) or 0))
        largest_positions = max(
            largest_positions, int(telemetry.get("largest_shared_positions", 0) or 0))
    observe(
        observer,
        **{f"{prefix}_shared_backbone_launches": shared,
           f"{prefix}_shared_backbone_rows": rows,
           f"{prefix}_shared_backbone_padded_positions": padded,
           f"{prefix}_shared_backbone_attention_cells": attention,
           f"{prefix}_largest_shared_rows": largest_rows,
           f"{prefix}_largest_shared_positions": largest_positions,
           f"{prefix}_scalar_neural_launches": scalar},
    )


def comparison_epoch(release, plan, target_plan, cases, parent, cache):
    target_cases = tuple(
        case for case in cases
        if case.capability_id == target_plan.target_capability_id)
    if not target_cases:
        _invalid("BAMF_C05_RETENTION_PROTECTION_SCOPE_INVALID")
    return BaselineComparisonEpoch(
        release.release_sha256,
        release.semantic_catalog_sha256,
        plan.rubric_sha256,
        target_plan.comparison_scope_sha256,
        plan.policy_epoch_sha256,
        plan.source_sha256,
        cache.source_authority_registry_sha256,
        contract_digest(parent.correction_frontier),
        contract_digest(parent.evaluation_contract),
        case_census_digest(target_cases),
        plan.evidence_stage,
    )


def split_cached_rows(cached_rows, target_plan):
    by_capability = {capability: (seed, rows)
                     for capability, seed, rows in cached_rows}
    if (set(by_capability) != set(target_plan.evaluated_capability_ids)
            or len(by_capability) != len(cached_rows)):
        _invalid("BAMF_C05_RETENTION_SOURCE_CACHE_INVALID")
    target = target_plan.target_capability_id
    return by_capability[target], tuple(
        (capability, *by_capability[capability])
        for capability in target_plan.protected_capability_ids)


def cached_instruments(
        source_context, candidate_bundle, artifact_path, cached_rows, *,
        authenticated=None):
    result = []
    for _capability, seed, rows in cached_rows:
        result.extend(_instruments(
            source_context, candidate_bundle, artifact_path, rows,
            seed=seed, release_prevalidated=True, authenticated=authenticated))
    return tuple(result)


def foundation_policy(
        groups, protected, cases, coverage, mastery_debt_min_utility):
    return FoundationRetentionPolicy(
        groups,
        tuple(dict.fromkeys(group for _capability, group in groups)),
        tuple((capability, C05_PROTECTED_REFERENCE_LOSS) for capability in protected),
        C05_PROBE_EACH, case_census_digest(cases), coverage,
        mastery_debt_min_utility_units=mastery_debt_utility_margin_units(
            mastery_debt_min_utility))


def coverage_for_groups(coverage, groups):
    capabilities = tuple(capability for capability, _group in groups)
    measured = tuple(capability for capability in capabilities
                     if capability in set(coverage.measured_capabilities))
    measured_set = set(measured)
    unmeasured = tuple(capability for capability in capabilities
                       if capability not in measured_set)
    group_names = tuple(dict.fromkeys(group for _capability, group in groups))
    return BaselineCoverage(
        measured, unmeasured,
        tuple((
            group,
            sum(capability in measured_set for capability, member in groups
                if member == group),
            sum(member == group for _capability, member in groups),
        ) for group in group_names),
        len(measured), len(capabilities), coverage.epoch_sha256)


def local_coverage(target_coverage, target_plan, plan_sha256):
    measured = set(target_plan.protected_capability_ids)
    if target_plan.target_capability_id in set(target_coverage.measured_capabilities):
        measured.add(target_plan.target_capability_id)
    groups = target_plan.evaluated_capability_groups
    capabilities = tuple(capability for capability, _group in groups)
    measured_ordered = tuple(capability for capability in capabilities
                             if capability in measured)
    measured_set = set(measured_ordered)
    unmeasured = tuple(capability for capability in capabilities
                       if capability not in measured_set)
    group_names = tuple(dict.fromkeys(group for _capability, group in groups))
    return BaselineCoverage(
        measured_ordered, unmeasured,
        tuple((
            group,
            sum(capability in measured_set for capability, member in groups
                if member == group),
            sum(member == group for _capability, member in groups),
        ) for group in group_names),
        len(measured_ordered), len(capabilities),
        contract_digest({
            "schema": "bilqis.mlx.c05-local-baseline-coverage/v1",
            "target_epoch_sha256": target_coverage.epoch_sha256,
            "retention_protection_plan_sha256": plan_sha256,
            "evaluated_capability_ids": capabilities,
        }))


def _local_retention_seed_for_scope(run_id, release, capability_id: str, *, state) -> int:
    record = {
        "schema": "bilqis.mlx.c05-local-retention-seed/v1",
        "run_id": run_id,
        "factory_release_sha256": release.release_sha256,
        "semantic_catalog_sha256": release.semantic_catalog_sha256,
        "capability_id": capability_id,
    }
    if capability_id in state.get("members", ()):
        record["promotion"] = state["promotion"]
    digest = contract_digest(record)
    return int(digest[:16], 16)


def _local_retention_seed(cache, release, capability_id: str, *, state=None) -> int:
    if state is None:
        state = getattr(cache, "_instruction_panel", {})
    return _local_retention_seed_for_scope(cache.run_id, release, capability_id, state=state)


def promotion_scores(run_dir, parent, cache, frontier):
    """One accepted-parent measurement per checkpoint and active grade."""
    import os
    from pathlib import Path
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled
    from bilqis_mlx.runtime.active_generated_grade import read_active_generated_grade
    from bilqis_mlx.runtime.grade_certification_custody import load_certification_receipt

    context = frontier._source_context
    host = getattr(context, "_accepted_runtime_host", None)
    runtime = getattr(host, "_accepted_cache", None) or cache
    enabled = os.environ.get("BILQIS_TAUGHT_REFERENCE_PANEL") == "1" and not strict_mode_enabled()
    key = (frontier.active_grade_activation_sha256, cache.accepted_manifest_sha256,
           context.release.release_sha256, enabled)
    state = runtime._instruction_panel
    if state.get("key") != key:
        updated = {"key": key, "enabled": enabled}
        if enabled:
            active = read_active_generated_grade(Path(run_dir), repair=False)
            if active.activation_sha256 != key[0]:
                _invalid("BAMF_ACTIVE_GRADE_ACTIVATION_DRIFT")
            promotion = active.definition.predecessor_certification_sha256
            if promotion:
                receipt = load_certification_receipt(Path(run_dir), promotion)
                members = set(active.member_capability_ids)
                carried = tuple(s.obligation_key for s in receipt.scores if s.obligation_key in members)
                updated.update(promotion=promotion, members=carried)
                if carried:
                    updated.update(_measure_promotion(context, parent, cache, updated))
        runtime._retention_source_rows.clear()
        state.clear()
        state.update(updated)
    if cache is not runtime and cache._instruction_panel.get("key") != key:
        cache._retention_source_rows.clear()
        cache._instruction_panel.clear()
        cache._instruction_panel.update(state)
    return state


def _measure_promotion(context, parent, cache, state):
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw
    from .semantic_panel import reference_draw
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import _accepted_predictions
    groups, rows, draws = {}, [], []
    for cap in state["members"]:
        seed = _local_retention_seed(cache, context.release, cap, state=state)
        draw = reference_draw(context, cap, seed, state["enabled"])
        groups[cap] = draw.rows
        rows.extend(draw.rows)
        draws.extend(EvidenceSourceDraw(row["id"], draw.seed, len(draw.rows)) for row in draw.rows)
    predictions = _accepted_predictions(
        context, parent, context._accepted_feature_context.selection.path, tuple(rows), tuple(draws))
    scores = tuple((cap, sum(predictions[row["id"]] == row["gold"] for row in group), len(group))
                   for cap, group in groups.items())
    return dict(scores=scores, digest=contract_digest({
        "checkpoint": cache.accepted_manifest_sha256, "promotion": state["promotion"],
        "ids": [row["id"] for row in rows], "scores": [list(s) for s in scores]}))


def promoted_coverage(cache, coverage, target, grade):
    # The accepted parent was measured directly on this replacement panel.
    if target not in getattr(cache, "_instruction_panel", {}).get("members", ()):
        return coverage
    return BaselineCoverage((target,), (), ((grade, 1, 1),), 1, 1, coverage.epoch_sha256)
