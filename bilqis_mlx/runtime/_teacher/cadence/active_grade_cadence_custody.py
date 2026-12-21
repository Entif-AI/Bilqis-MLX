"""Crash-idempotent run custody for #1333 active-grade cadence projections."""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.state import _durable_json

from .active_grade_cadence_contracts import (
    ActiveGradeCadenceState,
    CADENCE_POINTER_SCHEMA,
    cadence_state_from_record,
)


def _invalid(reason: str):
    ErrorBus.Raise(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


def _root(run_dir: Path) -> Path:
    root = Path(run_dir) / "active-grade-cadence"
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CUSTODY_UNSAFE")
    return root


def _states_root(run_dir: Path) -> Path:
    states = _root(run_dir) / "states"
    if states.is_symlink() or (states.exists() and not states.is_dir()):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CUSTODY_UNSAFE")
    return states


def _json(path: Path, reason: str) -> dict:
    if path.is_symlink() or not path.is_file():
        _invalid(reason)
    try:
        raw = path.read_text(encoding="utf-8")
        value = json.loads(raw)
    except (OSError, json.JSONDecodeError):
        _invalid(reason)
    canonical = json.dumps(
        value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if not isinstance(value, dict) or raw != canonical:
        _invalid(reason)
    return value


def _write_pointer(run_dir: Path, cadence_sha256: str) -> None:
    _durable_json(
        _root(run_dir) / "current.json",
        {"schema": CADENCE_POINTER_SCHEMA, "cadence_sha256": cadence_sha256},
        replace_existing=True,
    )


def _writer_temp(path: Path) -> bool:
    parts = path.name.split(".")
    return (
        len(parts) == 5
        and parts[0] == ""
        and len(parts[1]) == 64
        and all(char in "0123456789abcdef" for char in parts[1])
        and parts[2] == "json"
        and len(parts[3]) == 32
        and all(char in "0123456789abcdef" for char in parts[3])
        and parts[4] == "tmp"
    )


# One single-writer session owns one validated tip. No historical records,
# learners or tensors survive the session. Outside it, always audit the chain.
_TIP = ContextVar("cadence_tip", default=None)


@contextmanager
def cadence_session():
    token = _TIP.set(())
    try:
        yield
    finally:
        _TIP.reset(token)


def _stamp(states):
    if not states.exists():
        return None
    info = states.stat()
    return (states.absolute(), info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns)


def _ordinary_session():
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled
    return _TIP.get() is not None and not strict_mode_enabled()


def _read_tip(states, digest):
    state = cadence_state_from_record(_json(
        states / f"{digest}.json", "BAMF_ACTIVE_GRADE_CADENCE_RECORD_INVALID"))
    if state.cadence_sha256 != digest:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_RECORD_INVALID")
    return state


def persist_cadence_state(run_dir: Path, state: ActiveGradeCadenceState) -> None:
    states = _states_root(run_dir)
    ordinary = _ordinary_session()
    if ordinary:
        previous = read_current_cadence(run_dir)
        if previous is not None and previous.cadence_sha256 == state.cadence_sha256:
            return
        state.verify()
        if (state.predecessor_sha256 != (previous.cadence_sha256 if previous else None)
                or state.revision != (previous.revision + 1 if previous else 0)):
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
        _TIP.set(())  # A failed publication must force reconstruction.
    states.mkdir(parents=True, exist_ok=True)
    path = states / f"{state.cadence_sha256}.json"
    record = state.to_record()
    if path.exists():
        if _json(path, "BAMF_ACTIVE_GRADE_CADENCE_STATE_COLLISION") != record:
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_STATE_COLLISION")
    else:
        _durable_json(path, record)
    _write_pointer(run_dir, state.cadence_sha256)
    if ordinary:
        _TIP.set((_stamp(states), state.cadence_sha256))


def _state_chain_tip(run_dir: Path) -> ActiveGradeCadenceState | None:
    states_root = _states_root(run_dir)
    if not states_root.exists():
        return None
    entries = tuple(states_root.iterdir())
    if any(item.is_symlink() or not item.is_file() for item in entries):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CUSTODY_UNSAFE")
    entries = tuple(item for item in entries if not _writer_temp(item))
    if any(item.suffix != ".json" for item in entries):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CUSTODY_UNSAFE")
    if not entries:
        return None
    states = {}
    predecessors = set()
    for path in entries:
        state = cadence_state_from_record(_json(
            path, "BAMF_ACTIVE_GRADE_CADENCE_RECORD_INVALID"))
        if path.stem != state.cadence_sha256 or state.cadence_sha256 in states:
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_RECORD_INVALID")
        states[state.cadence_sha256] = state
        if state.predecessor_sha256 is not None:
            predecessors.add(state.predecessor_sha256)
    if not predecessors <= set(states):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
    tips = set(states) - predecessors
    if len(tips) != 1:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_FORK")
    tip = states[tips.pop()]
    visited = set()
    cursor = tip
    while cursor.predecessor_sha256 is not None:
        if cursor.cadence_sha256 in visited:
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
        visited.add(cursor.cadence_sha256)
        predecessor = states[cursor.predecessor_sha256]
        if predecessor.revision + 1 != cursor.revision:
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
        cursor = predecessor
    if cursor.revision != 0 or len(visited) + 1 != len(states):
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
    return tip


def boundary_predecessor(run_dir, state):
    """Read the phase immediately preceding a verified boundary tip."""
    state.verify()
    digest = state.predecessor_sha256
    if digest is None:
        return None
    previous = cadence_state_from_record(_json(
        _states_root(run_dir) / f"{digest}.json",
        "BAMF_ACTIVE_GRADE_CADENCE_RECORD_INVALID"))
    if previous.cadence_sha256 != digest or previous.revision + 1 != state.revision:
        _invalid("BAMF_ACTIVE_GRADE_CADENCE_CHAIN_DRIFT")
    return previous


def read_current_cadence(run_dir: Path) -> ActiveGradeCadenceState | None:
    """Read the unique chain tip and heal a missing/stale current pointer."""
    root = _root(run_dir)
    pointer = root / "current.json"
    ordinary = _ordinary_session()
    if ordinary:
        states = _states_root(run_dir)
        cached = _TIP.get()
        if cached and cached[0] == _stamp(states) and pointer.exists():
            record = _json(pointer, "BAMF_ACTIVE_GRADE_CADENCE_POINTER_INVALID")
            if record == {"schema": CADENCE_POINTER_SCHEMA, "cadence_sha256": cached[1]}:
                return _read_tip(states, cached[1])
        _TIP.set(())
    tip = _state_chain_tip(run_dir)
    if tip is None:
        if pointer.exists() or pointer.is_symlink():
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_POINTER_INVALID")
        return None
    pointed = None
    if pointer.exists() or pointer.is_symlink():
        record = _json(pointer, "BAMF_ACTIVE_GRADE_CADENCE_POINTER_INVALID")
        if (set(record) != {"schema", "cadence_sha256"}
                or record.get("schema") != CADENCE_POINTER_SCHEMA):
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_POINTER_INVALID")
        pointed = record["cadence_sha256"]
        if not (_states_root(run_dir) / f"{pointed}.json").is_file():
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_POINTER_DRIFT")
    if pointed != tip.cadence_sha256:
        _write_pointer(run_dir, tip.cadence_sha256)
    if ordinary:
        _TIP.set((_stamp(states), tip.cadence_sha256))
    return tip


__all__ = ("cadence_session", "persist_cadence_state", "read_current_cadence")
