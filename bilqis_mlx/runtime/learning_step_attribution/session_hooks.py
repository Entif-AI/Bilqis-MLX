"""Lifecycle for one optional profile, independent of the base diagnostics."""
from . import PROFILE
from .refusal import RefusalReason


def reference_preflight(owner, attempt, preflight, paired_margin, binary):
    """Select only the already issued ordinary taught reference target."""
    if (owner is None or attempt is None or owner.attribution_profile is None
            or owner.attribution_used or attempt.attribution is not None):
        return
    try:
        import os
        from bilqis_mlx.runtime.retention.local_preflight import ProspectiveTarget
        if (type(preflight) is not ProspectiveTarget or preflight.visit.capability_id != owner.attribution_profile.capability_id
                or not preflight.teaches_reference or preflight.skip):
            return
        # Consume the first eligible visit even if its numeric evidence is
        # unavailable; never select a favorable later attempt.
        owner.attribution_used = True
        preflight.require()
        assessment = preflight.assessment
        margins = tuple(paired_margin(attempt, "parent", assessment, case.case_id, binary(result.answer))
                        for case, result in zip(assessment.cohort.cases, assessment.results, strict=True))
        from .scope import Attribution
        attempt.attribution = Attribution(preflight, margins, attempt.attribution_evaluation_routes,
                                          target=owner.attribution_profile.capability_id,
                                          row_direction_requested=os.environ.get("BILQIS_BNOT_ROW_DIRECTION") == "1")
        attempt.attribution_evaluation_routes.clear()
    except Exception:
        attempt.attribution = None
        attempt.attribution_evaluation_routes.clear()
        attempt.attribution_unavailable = True


def begin(attempt, training_batch, resource_plan, *, enabled, previous_steps):
    if attempt.attribution is not None:
        try:
            attempt.attribution.begin(training_batch, resource_plan, enabled=enabled, previous_steps=previous_steps)
        except Exception:
            attempt.attribution.reason = RefusalReason.NATIVE_BATCH_OBSERVATION_UNAVAILABLE.value


def pending(attempt):
    return attempt is not None and attempt.attribution is not None and not attempt.attribution.computed


def evaluation_pending(owner, attempt, scope):
    return (owner is not None and owner.attribution_profile is not None and not owner.attribution_used
            and attempt is not None and scope is not None and scope[0] == "parent"
            and len(scope[3]) == owner.attribution_profile.case_count
            and all(case.capability_id == owner.attribution_profile.capability_id for case in scope[3].values()))


def capture_evaluation(owner, attempt, scope, parameters, items, make):
    if not evaluation_pending(owner, attempt, scope):
        return
    try:
        from .evaluation import capture
        route = capture(scope, parameters, items, make, profile=owner.attribution_profile)
        if route is not None and len(attempt.attribution_evaluation_routes) < owner.attribution_profile.case_count:
            attempt.attribution_evaluation_routes.append(route)
    except Exception:
        attempt.attribution_evaluation_routes.clear()


def observe_optimizer(attempt, *args):
    if pending(attempt):
        try:
            source = attempt.pending_supervision
            attempt.attribution.observe_optimizer(*args, None if source is None else source.completed())
        except Exception:
            attempt.attribution.reason = RefusalReason.NATIVE_DERIVATIVE_UNAVAILABLE.value


def finish(attempt, how, pair, supervision):
    if attempt.attribution is not None:
        try:
            return {"step_attribution": attempt.attribution.finish(how, pair, supervision)}
        except Exception:
            reason = RefusalReason.RECEIPT_SCOPE_UNAVAILABLE.value
    elif attempt.attribution_unavailable:
        reason = RefusalReason.REFERENCE_PREFLIGHT_UNAVAILABLE.value
    else:
        return {}
    return {"step_attribution": {"schema": PROFILE.schema, "status": "unavailable", "reason": reason}}


def trim_optional_row_direction(attribution):
    """Drop narrower evidence before losing the original six-case attribution."""
    item = attribution.get("row_direction")
    if item is None:
        return False
    if item.get("reason") == RefusalReason.OMITTED_RECEIPT_BOUND.value:
        attribution.pop("row_direction")
    else:
        attribution["row_direction"] = {"status": "unavailable",
                                        "reason": RefusalReason.OMITTED_RECEIPT_BOUND.value}
        if "schema" in item:
            attribution["row_direction"]["schema"] = item["schema"]
    return True
