"""Command-local BAMF counters, independent of bounded terminal row history."""
from __future__ import annotations


_ACCEPTED = "BAMF_C16_3_ACCEPTED"
_REJECTED = "BAMF_CANDIDATE_REJECTED"
_STOPPED = "BAMF_RUN_STOPPED"
_COUNTER_FIELDS = ("visits", "retained_visits", "attempted_steps", "retained_steps")


def begin_bamf_command_accounting(board, *, run_dir=None) -> None:
    """Start one operator-command counter epoch."""
    from .reference_growth import ReferenceGrowth
    board._bamf_grad_baseline = board._bamf_grad_stamps = None
    if run_dir is not None:
        from .dashboard_summary import _refresh_graduation_metadata
        _refresh_graduation_metadata(board, run_dir)
    board._bamf_reference_growth = ReferenceGrowth()
    board._bamf_session_visit_baseline = None
    board._bamf_terminal_projection_token = None
    board.state.update(grew=None, _bamf_growth_partial=False)
    board._bamf_command_accounting = {
        "active": True, "seen": set(),
        "visits": 0, "retained_visits": 0,
        "attempted_steps": 0, "retained_steps": 0, "stopped": False,
    }
    board.state.update(
        visits=0, retained_visits=0, attempted_steps=0, retained_steps=0,
        _rate_sample_eligible=True, _bamf_rate_elapsed_seconds=None)


def bamf_command_accounting_active(board) -> bool:
    state = getattr(board, "_bamf_command_accounting", None)
    return isinstance(state, dict) and state.get("active") is True


def _nonnegative_int(value) -> int:
    return value if type(value) is int and value >= 0 else 0


def _terminal_payload(event: dict):
    kind = event.get("event")
    if kind == _ACCEPTED:
        envelope = event
        accepted = True
    elif kind == _REJECTED:
        envelope = event.get("evidence")
        accepted = False
    else:
        return None
    if not isinstance(envelope, dict):
        return None
    how = envelope.get("how_outcome")
    if not isinstance(how, dict):
        return None
    visit_id = event.get("visit_id") or envelope.get("visit_id")
    event_id = event.get("event_id")
    if isinstance(event_id, str) and event_id:
        key = ("event", event_id)
    elif isinstance(visit_id, str) and visit_id:
        key = ("visit", visit_id)
    else:
        key = (
            "shape", kind, event.get("capability") or envelope.get("capability"),
            event.get("optimizer_step") or envelope.get("candidate_optimizer_step"),
            event.get("candidate_attempt_ordinal")
            or envelope.get("rejection_attempt_ordinal"),
        )
    return key, accepted, _nonnegative_int(how.get("attempted_steps")), _nonnegative_int(
        how.get("retained_steps"))


def _record_stop(board, visits, accepted, elapsed):
    accounting = board._bamf_command_accounting
    accounting.update(visits=visits, retained_visits=accepted, stopped=True)
    board.state.update(
        visits=visits, retained_visits=accepted,
        attempted_steps=accounting["attempted_steps"], _rate_sample_eligible=True)
    if isinstance(elapsed, (int, float)) and elapsed > 0:
        board.state["_bamf_rate_elapsed_seconds"] = elapsed


def _apply_stop_receipt(board, event: dict) -> bool:
    receipt = event.get("run_stop_receipt")
    if not isinstance(receipt, dict):
        return False
    visits = receipt.get("visits")
    accepted = receipt.get("accepted_visits")
    if type(visits) is not int or visits < 0 or type(accepted) is not int or accepted < 0:
        return False
    _record_stop(board, visits, accepted, receipt.get("elapsed_seconds"))
    return True


def ingest_bamf_command_event(board, event: dict) -> bool:
    """Consume one durable BAMF event into command counters exactly once."""
    if not bamf_command_accounting_active(board):
        return False
    if event.get("event") == _STOPPED:
        return _apply_stop_receipt(board, event)
    payload = _terminal_payload(event)
    if payload is None:
        return False
    key, accepted, attempted, retained = payload
    accounting = board._bamf_command_accounting
    seen = accounting["seen"]
    if key in seen:
        return True
    seen.add(key)
    accounting["visits"] += 1
    accounting["retained_visits"] += 1 if accepted else 0
    accounting["attempted_steps"] += attempted
    accounting["retained_steps"] += retained
    from .source import _durable_visit
    growth = board._bamf_reference_growth
    terminal = _durable_visit(event, getattr(board, "_bamf_terminal_observed_run_id", ""))
    live = accounting.get("live_visit")
    if (live is not None and live[1] is not None and terminal is not None
            and live[1] == terminal.get("visit_id")):
        accounting["closed_observation"] = live[0]
    growth.observe(terminal)
    growth.publish(board)
    board.state.update(
        visits=accounting["visits"],
        retained_visits=accounting["retained_visits"],
        attempted_steps=accounting["attempted_steps"],
        retained_steps=accounting["retained_steps"],
        _rate_sample_eligible=True,
    )
    return True


def finalize_bamf_command_accounting(board, result: dict) -> None:
    """Make the returned operator result the final command-count authority."""
    if not bamf_command_accounting_active(board):
        return
    visits = result.get("visits")
    accepted = result.get("accepted")
    if type(visits) is not int or visits < 0 or type(accepted) is not int or accepted < 0:
        return
    _record_stop(board, visits, accepted, result.get("elapsed_seconds"))


def transfer_bamf_command_accounting(source, target) -> None:
    """Carry one command epoch across the final dashboard rebuild."""
    accounting = getattr(source, "_bamf_command_accounting", None)
    if not isinstance(accounting, dict) or accounting.get("active") is not True:
        return
    target._bamf_command_accounting = {
        "active": True,
        "stopped": accounting.get("stopped", False),
        "seen": set(accounting.get("seen", ())),
        **{field: _nonnegative_int(accounting.get(field)) for field in _COUNTER_FIELDS},
    }
    for field in _COUNTER_FIELDS:
        target.state[field] = target._bamf_command_accounting[field]
    target.state["_rate_sample_eligible"] = True
    target.state["_bamf_rate_elapsed_seconds"] = source.state.get("_bamf_rate_elapsed_seconds")
    if hasattr(source, "_bamf_reference_growth"):
        target._bamf_reference_growth = source._bamf_reference_growth
        target._bamf_reference_growth.publish(target)
    for field in ("started", "_rate_step", "_rate_time", "_steps_per_min", "_bamf_grad_baseline"):
        if hasattr(source, field):
            setattr(target, field, getattr(source, field))


__all__ = (
    "bamf_command_accounting_active", "begin_bamf_command_accounting",
    "finalize_bamf_command_accounting", "ingest_bamf_command_event",
    "transfer_bamf_command_accounting",
)
