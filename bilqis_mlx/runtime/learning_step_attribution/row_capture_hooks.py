"""Optional capture at the real native B11, C08 and AdamW ownership boundaries."""

from .refusal import RefusalReason


def pending():
    from bilqis_mlx.runtime import learning_diagnostics
    attempt = learning_diagnostics._ATTEMPT.get()
    if attempt is None or attempt.attribution is None:
        return None
    probe = attempt.attribution
    if probe.computed or probe.plan is None or probe.row_capture is None:
        return None
    if probe.plan.groups != (tuple(range(len(probe.plan.logical_row_ids))),):
        probe.row_capture.refuse(RefusalReason.ROW_DIRECTION_UNSUPPORTED_GEOMETRY)
        return None
    return probe.row_capture


def confirm_group(logical, plan, prepared):
    capture = pending()
    if capture is not None:
        try:
            capture.confirm(logical, plan, prepared)
        except Exception:
            capture.refuse(RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)


def capture_clip(raw_gradients, norm, max_norm):
    capture = pending()
    if capture is not None:
        try:
            capture.capture_clip(raw_gradients, norm, max_norm)
        except Exception:
            capture.refuse(RefusalReason.ROW_DIRECTION_CLIP_UNAVAILABLE)
