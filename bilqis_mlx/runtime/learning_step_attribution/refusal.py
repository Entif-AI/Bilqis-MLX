"""Typed unavailable evidence for this optional, non-operator-failing observation."""
from enum import Enum


class RefusalReason(str, Enum):
    DIAGNOSTIC_TIME_BUDGET = "diagnostic_time_budget"
    INSUFFICIENT_HEADROOM = "insufficient_diagnostic_headroom"
    NATIVE_DERIVATIVE_SHAPE = "native_derivative_shape"
    NATIVE_GOVERNOR_REQUIRED = "native_memory_governor_required"
    NATIVE_TAUGHT_MARGIN_DRIFT = "native_taught_margin_drift"
    NONFINITE_PROJECTION = "nonfinite_projection"
    OPTIMIZER_PARTICIPATION_DRIFT = "optimizer_participation_drift"
    PROCESS_MEMORY_UNAVAILABLE = "process_memory_unavailable"
    UNEXPECTED_INACTIVE_DISPLACEMENT = "unexpected_inactive_parameter_displacement"
    UNSUPPORTED_PROJECTION_SCOPE = "unsupported_projection_scope"
    FIRST_STEP_AUTHORITY_DRIFT = "native_first_step_authority_drift"
    PARENT_EVALUATION_GEOMETRY_UNAVAILABLE = "native_parent_evaluation_geometry_unavailable"
    PARENT_IDENTITY_DRIFT = "native_parent_identity_drift"
    REFERENCE_SUPERVISION_DRIFT = "native_reference_supervision_drift"
    SUPERVISION_ROW_DRIFT = "native_supervision_row_drift"
    SUPERVISION_UNAVAILABLE = "native_supervision_unavailable"
    REFERENCE_PANEL_UNAVAILABLE = "reference_panel_unavailable"
    FIRST_STEP_AUTHORITY_UNAVAILABLE = "native_first_step_authority_unavailable"
    LOCAL_STEP_UNAVAILABLE = "native_local_step_unavailable"
    FIRST_STEP_RETRIED = "first_step_retried"
    ORDINARY_LOCAL_BATCH_REQUIRED = "ordinary_local_batch_required"
    EXACT_LOGICAL_BATCH_REQUIRED = "exact_logical_batch_required"
    ROW_METADATA_REQUIRED = "native_row_metadata_required"
    TAUGHT_REFERENCE_ROW_DRIFT = "taught_reference_native_row_drift"
    EFFECTIVE_RATE_DRIFT = "effective_rate_drift"
    STEP_IDENTITY_DRIFT = "step_identity_drift"
    COMPLETED_REFERENCE_SCOPE_UNVERIFIED = "completed_reference_scope_not_verified"
    COMPLETED_SUPERVISION_UNVERIFIED = "completed_supervision_not_verified"
    NATIVE_BATCH_OBSERVATION_UNAVAILABLE = "native_batch_observation_unavailable"
    NATIVE_DERIVATIVE_UNAVAILABLE = "native_derivative_unavailable"
    RECEIPT_SCOPE_UNAVAILABLE = "receipt_scope_unavailable"
    REFERENCE_PREFLIGHT_UNAVAILABLE = "native_reference_preflight_unavailable"
    OMITTED_RECEIPT_BOUND = "omitted_receipt_bound"
    ROW_DIRECTION_ROUTE_UNAVAILABLE = "row_direction_native_loss_route_unavailable"
    ROW_DIRECTION_AUTHORITY_DRIFT = "row_direction_native_loss_authority_drift"
    ROW_DIRECTION_UNSUPPORTED_OBJECTIVE = "row_direction_unsupported_objective"
    ROW_DIRECTION_UNSUPPORTED_GEOMETRY = "row_direction_unsupported_geometry"
    ROW_DIRECTION_CLIP_UNAVAILABLE = "row_direction_native_clip_unavailable"
    ROW_DIRECTION_PRIMAL_DRIFT = "row_direction_native_mean_loss_drift"
    ROW_DIRECTION_SUM_DRIFT = "row_direction_native_current_moment_drift"
    ROW_DIRECTION_NATIVE_UNAVAILABLE = "row_direction_native_jvp_unavailable"
    ROW_DIRECTION_NO_FRAGILE_CORRECT = "row_direction_no_fragile_correct_case"


class Unavailable(ValueError):
    """Diagnostic refusal, never an error changing the underlying candidate."""

    def __init__(self, reason: RefusalReason):
        self.reason = reason
        super().__init__(reason.value)
