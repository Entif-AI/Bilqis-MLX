"""Bounded, regime-qualified target-gain and retention observations."""
from types import MappingProxyType

from bilqis_mlx.learning.readout_regime import readout_regime_id


_HISTORY_HEALTH = MappingProxyType({
    "PRODUCTIVE": "HIST PROD", "LOW-YIELD": "HIST LOW",
    "UNCERTAIN": "HIST UNC", "EXHAUSTED": "HIST EXH",
})
_SCOPE_FIELDS = ("regime", "effective_policy", "capability", "phase", "curriculum",
                 "factory_release", "rubric")


def historical_health(value):
    """Pre-outcome teacher credit can span regimes; retain it as historical evidence."""
    return _HISTORY_HEALTH.get(value, value)


def outcome_scope(how, capability, target):
    """Project the terminal HOW receipt only; never infer an old regime from today's code."""
    regime = readout_regime_id(how.get("readout_regime"))
    context = how.get("context")
    if not isinstance(context, dict):
        return None
    scope = {
        "regime": regime, "effective_policy": how.get("effective_policy_key"),
        "capability": capability, "phase": context.get("phase"),
        "curriculum": context.get("curriculum_scope"),
        "factory_release": context.get("factory_release_sha256"),
        "rubric": context.get("rubric_sha256"),
    }
    if any(not isinstance(value, str) or not value for value in scope.values()):
        return None
    if any(len(scope[key]) != 64 or any(char not in "0123456789abcdef" for char in scope[key])
           for key in ("factory_release", "rubric")):
        return None
    return {**scope, "target": target}


def terminal_teacher_fields(envelope, how, capability, target):
    """Project selection provenance and authenticated outcome scope together."""
    selected, realized = (how.get("selected_policy"), how.get("realized_action"))
    return {
        "selected_policy": selected if isinstance(selected, dict) else None,
        "realized_action": realized if isinstance(realized, dict) else None,
        **{key: envelope.get(key) for key in ("teacher_selection_reason", "teacher_selection_policy",
             "teacher_policy_evidence_before", "vnext_canary", "actual_authority_changed")},
        "teacher_outcome_scope": outcome_scope(how, capability, target),
    }


def regime_outcomes(visit, history):
    """Accumulate once per already-deduplicated terminal visit in the display window."""
    scope = visit.get("teacher_outcome_scope")
    outcome = visit.get("outcome")
    if (history is None or not visit.get("_durable_terminal_history")
            or outcome not in {"ACCEPTED", "REJECTED"} or not isinstance(scope, dict)
            or any(not isinstance(scope.get(key), str) or not scope[key] for key in _SCOPE_FIELDS)):
        return "N/M"
    key = tuple(scope[field] for field in _SCOPE_FIELDS)
    record = history.setdefault(key, {"visits": 0, "retained": 0, "measured": 0, "gains": 0})
    record["visits"] += 1
    record["retained"] += outcome == "ACCEPTED"
    target = scope.get("target")
    if isinstance(target, dict):
        before, after, total = (target.get(field) for field in ("before", "after", "total"))
        if (all(type(value) is int for value in (before, after, total))
                and total > 0 and 0 <= before <= total and 0 <= after <= total):
            record["measured"] += 1
            record["gains"] += after > before
    gain = (f"{record['gains']}/{record['measured']}" if record["measured"] else "N/M")
    retention = f"{record['retained']}/{record['visits']}"
    return f"{scope['regime'][:8]} G{gain} R{retention}"
