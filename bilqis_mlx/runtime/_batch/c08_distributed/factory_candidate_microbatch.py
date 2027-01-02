"""C08 execution of source-bound Factory rows as scalar or true MLX microbatches."""
from __future__ import annotations

from bilqis_mlx.profiling import diagnostic_clock

import mlx.core as mx

from bilqis_mlx.b11_observation import attach_performance_observation
from bilqis_mlx.errors import BilqisError, ErrorBus, SCHOOL, SEMANTIC_FRAME
from bilqis_mlx.runtime.atlas_model import (
    bamf_microbatch_value_and_grad, bamf_value_and_grad, microbatch_compatible,
)
from bilqis_mlx.runtime.factory_task_authority import (
    _bind_validated_factory_task_compiled_batch, factory_task_authority,
    factory_task_training_goal,
)
from bilqis_mlx.runtime.factory_task_template import _source_view
from bilqis_mlx.runtime.task_goal_readout import (
    prepare_task_goal_route, task_goal_route_plan, task_goal_training_targets,
)
from bilqis_mlx.runtime.factory_training_preparation_cache import task_source_row
from bilqis_mlx.source_adapters.task_goal_registry import (
    learning_first_task_goal_lowerer,
)
from bilqis_mlx.runtime.atlas_resources import validate_runtime_rank

from .c08_gradient_accumulation import (
    DistributedLogicalBatchMetadata, accumulate_logical_batch_gradients,
)
from .c08_distributed_gradient import (
    execute_distributed_rank, reduce_distributed_rank_gradients,
)
from .c08_distributed_coordinator import logical_batch_from_distributed_outcome
from .c08_distributed_outcome import (
    DistributedRuntimeAttestation, DistributedStepOutcome,
    all_gather_runtime_attestation,
)
from .c08_distributed_collective import all_reduce_fp32_rank_mean
from .c08_distributed_evidence import (
    all_gather_b11_evidence, evidence_training_extension,
)
from bilqis_mlx.runtime.atlas_training_authority import extend_training_dependencies
from bilqis_mlx.runtime.atlas_resources import partition_logical_batch


def _learning_first_task_goals(source_context, row, semantic_release, *, cache=None):
    row = task_source_row(row)
    capability = source_context.release.execution_plan.capability_map.get(
        row.get("capability"))
    if capability is None:
        ErrorBus.raise_(
            SCHOOL.BAMF_TRAINING_ADAPTER.INVALID,
            reason="FACTORY_TRAINING_CAPABILITY_MISMATCH")
    lower, resolve = learning_first_task_goal_lowerer(capability.provider_id)
    registry = source_context.operator_registry_for(semantic_release)
    if cache is not None:
        registry = cache.visit_operator_registry(registry)
    kwargs = {
        "semantic_release": semantic_release,
        "source_root": source_context.source_root,
        "graph": source_context.graph,
        "release": source_context.release,
        "capability": capability,
        "operator_registry": registry,
    }
    try:
        goal, binding = lower(_source_view(row), **kwargs)
    except BilqisError as error:
        if (error.spec is not SEMANTIC_FRAME.BINDING.INVALID
                or error.context.get("reason") != "BAMF_OPERATOR_IMPLEMENTATION_DRIFT"):
            raise
        # A transient source read may be inconsistent. Retry against the SAME
        # declaration, never regenerate authority from potentially changed code.
        goal, binding = lower(_source_view(row), **kwargs)
    return goal, resolve(row, goal, binding, **kwargs), binding


def prepare_learning_first_task_route(source_context, row, semantic_release, *, cache=None):
    """Compile or retrieve a problem before binding any neural execution geometry."""
    key = (None if cache is None else cache.task_key(
        row, semantic_release, source_context.release.release_sha256))
    prepared = None if cache is None else cache.get_task_inputs(key)
    if prepared is None:
        goal, resolved, binding = _learning_first_task_goals(
            source_context, row, semantic_release, cache=cache)
        prepared = prepare_task_goal_route(goal, resolved, binding=binding)
        if cache is not None:
            cache.put_task_inputs(key, prepared)
    return prepared


def _row_execution_inputs(
        source_context, compiled, feature_snapshot, generation,
        learning_first_cache=None):
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_evidence_enabled,
    )
    if not strict_evidence_enabled():
        prepared = prepare_learning_first_task_route(
            source_context, compiled.sources[0].source_row,
            compiled.compiled.features.semantic_release, cache=learning_first_cache)
        targets, mask, plan = prepared.bind(compiled, feature_snapshot, generation)
        return compiled, None, targets, mask, plan
    authority = factory_task_authority(
        source_context, compiled, generation_binding=generation)
    bound = _bind_validated_factory_task_compiled_batch(compiled, authority)
    resolved = factory_task_training_goal(source_context, bound, authority)
    targets, mask = task_goal_training_targets(authority.goal, resolved)
    plan = task_goal_route_plan(
        authority.goal, bound, feature_snapshot, generation)
    return bound, authority, targets, mask, plan


def _mentor_multiplier(mentor_supervision, compiled):
    if mentor_supervision is None:
        return 1.0
    from bilqis_mlx.learning._championship.adviser_supervision import MentorSupervision
    if type(mentor_supervision) is not MentorSupervision:
        ErrorBus.raise_(
            SCHOOL.BAMF_TRAINING_ADAPTER.INVALID,
            reason="FACTORY_MENTOR_SUPERVISION_TYPE_INVALID")
    return 1.0 + mentor_supervision.influence_for(compiled)


def execute_factory_training_row(
        parameters, compiled, source_context, feature_snapshot, generation, cache, *,
        salience_supervision=None, mentor_supervision=None,
        learning_first_cache=None):
    """Preserve the scalar B11 path as correctness oracle and fallback."""
    if getattr(compiled, "study_provenance", None) is not None:
        from bilqis_mlx.runtime.atlas_study_provenance import _invalid
        _invalid("BAMF_STUDY_LOGICAL_BATCH_REQUIRED")
    bound, authority, targets, mask, plan = _row_execution_inputs(
        source_context, compiled, feature_snapshot, generation,
        learning_first_cache=learning_first_cache)
    multiplier = _mentor_multiplier(mentor_supervision, compiled)
    gradient = bamf_value_and_grad(
        parameters, bound, plan, targets, mask, cache,
        salience_supervision=salience_supervision,
        source_loss_multiplier=multiplier)
    from bilqis_mlx.runtime import learning_diagnostics
    if learning_diagnostics.active():
        learning_diagnostics.observe_supervision_row(
            0, compiled, bound, plan, targets, mask, multiplier)
    return gradient, authority, targets


def _validate_private_study_batch(compiled_rows, gradient_rows, salience_supervision,
                                  mentor_supervision, learning_diagnostics):
    study = (any(getattr(item, "study_provenance", None) is not None for item in compiled_rows)
             or any(getattr(item, "study_provenance", None) is not None
                    for item in (gradient_rows or ())))
    if study:
        from bilqis_mlx.runtime.atlas_study_provenance import _invalid
        if (gradient_rows is not None or learning_diagnostics.active()
                or salience_supervision is not None or mentor_supervision is not None):
            _invalid("BAMF_STUDY_AUXILIARY_SUPERVISION_UNSUPPORTED")
        if not all(getattr(item, "study_provenance", None) is not None
                   for item in compiled_rows):
            _invalid("BAMF_STUDY_SUPERVISION_ROW_DRIFT")
    return study


def _logical_supervision_observers(study, compiled_rows, mentor_supervision,
                                   bound, plans, targets, masks, resource_plan,
                                   learning_diagnostics):
    if not study:
        return None, (learning_diagnostics.observe_supervision_row
                      if learning_diagnostics.active() else None)
    from bilqis_mlx.runtime.atlas_study_provenance import record_private_study_supervision
    multipliers = tuple(_mentor_multiplier(mentor_supervision, item) for item in compiled_rows)
    record_private_study_supervision(bound, plans, targets, masks, multipliers, resource_plan)
    return multipliers, None


def _attach_logical_batch_observation(gradient, row_seconds, cache, hits_before, misses_before):
    observation = dict(getattr(gradient, "_performance_observation", {}) or {})
    observation["c08_row_execution_inputs_wall_seconds"] = float(row_seconds)
    observation["learning_first_task_cache_hits"] = int(getattr(cache, "task_hits", 0)) - hits_before
    observation["learning_first_task_cache_misses"] = int(getattr(cache, "task_misses", 0)) - misses_before
    attach_performance_observation(gradient, observation)


def execute_factory_logical_batch(
        parameters, prepared, source_context, feature_snapshot, generation, cache,
        resource_plan, *, salience_supervision=None, mentor_supervision=None):
    """Execute each compatible C08 group with one MLX gradient launch."""
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_evidence_enabled,
    )
    strict = strict_evidence_enabled()
    learning_first_cache = getattr(prepared, "learning_first_cache", None)
    task_hits_before = int(getattr(learning_first_cache, "task_hits", 0)) if strict else 0
    task_misses_before = int(getattr(learning_first_cache, "task_misses", 0)) if strict else 0
    row_inputs_started = diagnostic_clock() if strict else None
    gradient_rows = getattr(prepared, "gradient_rows", None)
    compiled_rows = prepared.compiled_rows
    from bilqis_mlx.runtime import learning_diagnostics
    study = _validate_private_study_batch(
        compiled_rows, gradient_rows, salience_supervision,
        mentor_supervision, learning_diagnostics)
    rows = tuple(_row_execution_inputs(
        source_context, compiled, feature_snapshot, generation,
        learning_first_cache=learning_first_cache)
        for compiled in (gradient_rows or compiled_rows))
    row_execution_inputs_wall_seconds = (
        diagnostic_clock() - row_inputs_started if strict else 0.0)
    bound = tuple(item[0] for item in rows)
    authorities = tuple(item[1] for item in rows)
    targets = tuple(item[2] for item in rows)
    masks = tuple(item[3] for item in rows)
    plans = tuple(item[4] for item in rows)
    study_multipliers, observe = _logical_supervision_observers(
        study, compiled_rows, mentor_supervision, bound, plans, targets, masks,
        resource_plan, learning_diagnostics)

    def observe_row(index, multiplier):
        if observe is not None:
            observe(index, compiled_rows[index], bound[index],
                    plans[index], targets[index], masks[index], multiplier)

    def multiplier_for(index):
        return (study_multipliers[index] if study_multipliers is not None else
                _mentor_multiplier(mentor_supervision, compiled_rows[index]))

    def execute_row(index):
        multiplier = multiplier_for(index)
        result = bamf_value_and_grad(
            parameters, bound[index], plans[index], targets[index], masks[index], cache,
            salience_supervision=salience_supervision,
            source_loss_multiplier=multiplier)
        if observe is not None:
            observe_row(index, multiplier)
        return result

    def execute_group(group):
        group_rows = tuple(bound[index] for index in group)
        group_plans = tuple(plans[index] for index in group)
        group_targets = tuple(targets[index] for index in group)
        group_masks = tuple(masks[index] for index in group)
        group_multipliers = tuple(multiplier_for(index) for index in group)
        if not microbatch_compatible(
                group_rows, group_plans, group_targets, group_masks):
            return None
        result = bamf_microbatch_value_and_grad(
            parameters,
            group_rows,
            group_plans,
            group_targets,
            group_masks,
            cache,
            salience_supervision=salience_supervision,
            source_loss_multipliers=group_multipliers)
        if observe is not None and result is not None:
            for index, multiplier in zip(group, group_multipliers, strict=True):
                observe_row(index, multiplier)
        return result

    gradient = accumulate_logical_batch_gradients(
        resource_plan, execute_row, execute_group=execute_group)
    if learning_diagnostics.attribution_pending():
        from bilqis_mlx.runtime.learning_step_attribution.row_capture_hooks import confirm_group
        confirm_group(gradient, resource_plan, prepared)
    if strict:
        _attach_logical_batch_observation(
            gradient, row_execution_inputs_wall_seconds, learning_first_cache,
            task_hits_before, task_misses_before)
    return gradient, authorities, targets


from .factory_candidate_distributed import (
    bind_factory_distributed_outcome, execute_factory_distributed_group,
    execute_factory_distributed_rank, execute_factory_distributed_rank_collective,
    execute_factory_distributed_rows_group,
)


__all__ = (
    "bind_factory_distributed_outcome", "execute_factory_distributed_rank",
    "execute_factory_distributed_group", "execute_factory_distributed_rank_collective",
    "execute_factory_distributed_rows_group",
    "execute_factory_logical_batch",
    "execute_factory_training_row",
)
