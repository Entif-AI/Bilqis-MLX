"""Ephemeral binding from the actual one-group B11/C08 loss to native AdamW."""

from dataclasses import dataclass, field

from .refusal import RefusalReason, Unavailable


_ROUTE_ISSUER = object()


@dataclass(frozen=True, init=False)
class NativeLossRoute:
    parameters: object
    execution: object
    generation: str
    presented_ids: tuple[str, ...]
    multipliers: tuple[float, ...]
    function: object
    compile_state: str
    _issuer: object = field(repr=False, compare=False)

    def __init__(self, *args, **kwargs):
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)


def _issue_native_loss_route(parameters, execution, generation, presented_ids, multipliers, function, compile_state):
    """Used only at the actual finalized native B11 loss owner."""
    from bilqis_mlx.runtime.atlas_model_contracts import BamfMicrobatchGradientExecution
    if type(execution) is not BamfMicrobatchGradientExecution or not callable(function):
        raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
    execution.__post_init__()
    route = object.__new__(NativeLossRoute)
    for name, value in (("parameters", parameters), ("execution", execution), ("generation", generation),
                        ("presented_ids", presented_ids), ("multipliers", multipliers),
                        ("function", function), ("compile_state", compile_state), ("_issuer", _ROUTE_ISSUER)):
        object.__setattr__(route, name, value)
    return route


class RowDirectionCapture:
    """Only the first exact logical batch, never an independently supplied source."""

    def __init__(self):
        self.route = self.logical = self.clip_factor = None
        self.seen = False
        self.reason = RefusalReason.ROW_DIRECTION_ROUTE_UNAVAILABLE

    def refuse(self, reason):
        self.route = self.logical = self.clip_factor = None
        self.seen = True
        self.reason = reason

    def capture(self, route):
        if (self.seen or type(route) is not NativeLossRoute
                or getattr(route, "_issuer", None) is not _ROUTE_ISSUER):
            self.refuse(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
            return
        from bilqis_mlx.runtime.atlas_model_contracts import BamfMicrobatchGradientExecution
        if type(route.execution) is not BamfMicrobatchGradientExecution:
            self.refuse(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
            return
        self.seen = True
        self.route = route

    def confirm(self, logical, plan, prepared):
        if self.route is None:
            return
        from bilqis_mlx.runtime.c08_gradient_contracts import LogicalBatchGradientExecution
        route = self.route
        if (type(logical) is not LogicalBatchGradientExecution or logical.plan_digest != plan.digest
                or logical.source_digest != plan.source_digest or logical.generation_binding != route.generation
                or logical.generation_binding != plan.generation_binding
                or logical.gradient_launches != 1 or logical.vectorized_microbatches != 1
                or logical.scalar_fallback_rows != 0 or logical.distributed_metadata is not None
                or logical.gradients is not route.execution.gradients
                or logical.weighted_mean_loss is not route.execution.mean_loss
                or plan.groups != (tuple(range(len(plan.logical_row_ids))),)
                or tuple(row.provenance.row_id for row in prepared.training_batch.rows) != plan.logical_row_ids
                or len(logical.loss_executions) != len(route.execution.executions)
                or any(a is not b for a, b in zip(logical.loss_executions, route.execution.executions, strict=True))):
            self.refuse(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
            return
        self.logical = logical

    def capture_clip(self, raw_gradients, norm, max_norm):
        if self.logical is None:
            return
        if raw_gradients is not self.logical.gradients or max_norm is None or norm is None:
            self.refuse(RefusalReason.ROW_DIRECTION_CLIP_UNAVAILABLE)
            return
        import mlx.core as mx
        from bilqis_mlx.runtime.mlx_parity import gradient_clip_factor
        self.clip_factor = gradient_clip_factor(mx, norm, max_norm=max_norm)

    def require(self, before, plan, supervision):
        route = self.route
        if route is None or self.logical is None:
            raise Unavailable(self.reason)
        if self.clip_factor is None:
            raise Unavailable(RefusalReason.ROW_DIRECTION_CLIP_UNAVAILABLE)
        if (type(route) is not NativeLossRoute or getattr(route, "_issuer", None) is not _ROUTE_ISSUER
                or route.parameters is not before.parameters or plan.digest != self.logical.plan_digest
                or plan.generation_binding != route.generation or supervision is None):
            raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
        rows = supervision[1]
        if (tuple(row[0] for row in rows) != plan.logical_row_ids
                or tuple(row[1] for row in rows) != route.presented_ids
                or tuple(row[-1] for row in rows) != route.multipliers):
            raise Unavailable(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
        return route, rows, self.clip_factor
