"""Bind the exact already observed native C05 parent inference geometry."""
from dataclasses import dataclass, replace

from bilqis_mlx.learning.atlas_readout import DecisionKind
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.runtime.learning_supervision_diagnostics import _BOOLEAN

_BOOLEAN_LABEL_COUNT = len(_BOOLEAN)


@dataclass(frozen=True)
class EvaluationRoute:
    cohort: str
    generation: str
    rows: tuple
    parameters: object
    function: object
    activation_bytes: int


def capture(scope, parameters, items, make, *, profile):
    role, cohort, generation, cases = scope
    if role != "parent" or not 1 <= len(items) <= profile.case_count:
        return None
    selected, coordinates = [], []
    for index, item in enumerate(items):
        case, plan, owner = cases.get(item.authority.goal.goal_id), item.plan, item.authority
        if (case is None or case.capability_id != profile.capability_id or case.goal != owner.goal
                or case.goal.allowed_operator_ids != ("SELECT_BOOLEAN",)
                or owner.generation_binding != generation or plan.generation_binding != generation
                or case.source_family_id != owner.source_family_id or case.episode_id != owner.episode_id
                or not plan.route_only or len(plan.decisions) != 1):
            return None
        decision = plan.decisions[0]
        if (decision.kind is not DecisionKind.OPERAND or decision.depends_on
                or set(decision.semantic_candidates) != _BOOLEAN or len(decision.semantic_candidates) != _BOOLEAN_LABEL_COUNT
                or len(decision.legal_values) != _BOOLEAN_LABEL_COUNT or type(case.gold.value) is not bool):
            return None
        row = item.batch.sources[0].source_row
        gold = "TRUE" if case.gold.value else "FALSE"
        if row["id"] != case.case_id or row["gold"] != gold or row["capability"] != profile.capability_id:
            return None
        labels = tuple(label[1] for label in decision.semantic_candidates)
        selected.append((index, labels.index("TRUE"), labels.index("FALSE"), 1.0 if case.gold.value else -1.0))
        coordinates.append((case.case_id, case.source_family_id, case.episode_id, source_content_digest((row,)), gold))
    from bilqis_mlx.runtime.factory_candidate_components import _frame_stats
    from bilqis_mlx.runtime._atlas_resources.planning import estimate_frame_activation_bytes
    from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
    stats = tuple(_frame_stats(item.batch) for item in items)
    padded = max(item.compiled_positions for item in stats)
    # Each row's source/frame structures remain exact; count the actual shared
    # padded position geometry conservatively for the extra reverse trace.
    activation = sum(estimate_frame_activation_bytes(replace(stat, compiled_positions=padded,
                     depth_summaries=padded), len(item.plan.decisions), ModelTopologySpecV2())
                     for stat,item in zip(stats,items,strict=True))
    return EvaluationRoute(cohort, generation, tuple(coordinates), parameters, make(tuple(selected)), activation)


def make_margin_function(parameters, items, combined, execution_binding, kernel, selections,
                         source_hidden, refined_hidden, selected):
    """Exact accepted-parent inference trace, only for an autodiff transform."""
    from bilqis_mlx.runtime.backbone_identity import _execution_generation_autodiff_rebinder
    from bilqis_mlx.runtime.model_topology_v2 import ModelTopologySpecV2
    from bilqis_mlx.runtime.autodiff_trace import defer_host_tensor_validation
    from bilqis_mlx.runtime.microbatch.route_kernel import route_microbatch_trajectory
    import mlx.core as mx
    rebind = _execution_generation_autodiff_rebinder(
        execution_binding, parameters, spec=ModelTopologySpecV2(), extents=combined.extents)

    def margin(current):
        with defer_host_tensor_validation():
            producer, hidden = source_hidden(current, combined, items, rebind(current), trace=True)
            refined = refined_hidden(current, items, producer, hidden, selections)
            _, logits = route_microbatch_trajectory(current, refined, kernel)
            return mx.stack(tuple(sign * (logits[0][row, true] - logits[0][row, false])
                                  for row, true, false, sign in selected))
    return margin
