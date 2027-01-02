"""Capture the existing B11 loss owner only for requested directional evidence."""

from bilqis_mlx.runtime.learning_step_attribution import row_capture_hooks
from bilqis_mlx.runtime.learning_step_attribution.refusal import RefusalReason
from bilqis_mlx.runtime.learning_step_attribution.row_capture import _issue_native_loss_route
from .compiled_route import exact_compiled_route_kernel


def capture_native_loss_route(backend, parameters, result, batch, row_batches, plans,
                              targets, masks, generation, snapshot, rebind, kernel,
                              refinement, salience, multipliers, compiled, compile_state):
    capture = row_capture_hooks.pending()
    if capture is None:
        return
    try:
        if salience is not None or any(item is not None for item in refinement):
            capture.refuse(RefusalReason.ROW_DIRECTION_UNSUPPORTED_OBJECTIVE)
            return
        actual_kernel = kernel if compiled is None else exact_compiled_route_kernel(compiled)
        if actual_kernel is None:
            capture.refuse(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)
            return
        # Coupled pair contrast is a different attribution domain; avoid
        # claiming individual row influence for a coupled objective.
        if actual_kernel.has_salience or actual_kernel.boolean_pairs:
            capture.refuse(RefusalReason.ROW_DIRECTION_UNSUPPORTED_OBJECTIVE)
            return
        from ..atlas_model_microbatch import _microbatch_objective
        holder = {}
        objective = _microbatch_objective(
            backend, batch, row_batches, plans, targets, masks, None,
            generation, snapshot, rebind, True, None, refinement, actual_kernel,
            None, holder, multipliers, compiled_route=None,
            compact_learning_first=True, return_row_losses=True)

        def row_losses(current):
            try:
                return objective(current)[0]
            finally:
                holder.clear()

        capture.capture(_issue_native_loss_route(
            parameters, result, generation,
            tuple(row.sources[0].source_row["id"] for row in row_batches),
            multipliers, row_losses, compile_state))
    except Exception:
        capture.refuse(RefusalReason.ROW_DIRECTION_ROUTE_UNAVAILABLE)
