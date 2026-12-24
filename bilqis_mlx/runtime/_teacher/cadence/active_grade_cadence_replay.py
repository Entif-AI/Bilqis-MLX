"""Durable authenticated terminal-attempt projection for #1333 cadence recovery."""
from __future__ import annotations

import logging
from pathlib import Path

from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled

from .active_grade_cadence_projection_store import (
    _LEGACY_PROJECTION_SCHEMA, _PREVIOUS_PROJECTION_SCHEMA, _PROJECTION_KEY,
    _PROJECTION_SCHEMA, _ProjectionReceipts, _pending_attempts,
    _remember_projection, _restore_legacy_projection, _restore_projection,
)
from .active_grade_cadence_replay_support import (
    _REBUILD_REQUIRED, _canonical, _current_accepted_events, _incremental_attempts, _invalid,
)


def _accepted_chain(run_dir: Path):
    from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import (
        load_accepted_generation_with_pointer_if_cached,
    )
    from bilqis_mlx.runtime.bamf_bundle.feature.acceptance import accepted_generation
    from bilqis_mlx.runtime.bamf_bundle.feature.historical_acceptance import (
        iter_accepted_bamf_history,
    )

    root = Path(run_dir)
    cached = load_accepted_generation_with_pointer_if_cached(root)
    if cached is None:
        pointer, student = accepted_generation(root / "bamf-state.json")
    else:
        pointer, student = cached
    result = {}
    for manifest, _acceptance, bundle, _binding in iter_accepted_bamf_history(
            root,
            current_manifest_sha256=pointer["manifest_sha256"],
            current_acceptance_sha256=pointer["acceptance_sha256"],
            current=student):
        result[bundle.generation] = (bundle, manifest)
    return result


def _accepted_cadence_events(chain):
    events = {}
    for generation, (student, _manifest) in chain.items():
        parent = chain.get(generation - 1)
        for event in student.outbox:
            cadence = event.get("cadence") if isinstance(event, dict) else None
            if event.get("event") != "BAMF_C16_3_ACCEPTED" or not isinstance(cadence, dict):
                continue
            if (generation < 1 or parent is None
                    or event.get("parent_generation") != generation - 1
                    or event.get("accepted_manifest_sha256") != parent[1]
                    or event.get("capability") not in cadence.get(
                        "authorized_capability_ids", ())):
                _invalid("BAMF_ACTIVE_GRADE_CADENCE_ACCEPTED_EVENT_INVALID")
            events[_canonical(event)] = (generation, event)
    return events


def _current_accepted(run_dir: Path):
    from bilqis_mlx.runtime.bamf_bundle.accepted_runtime import (
        _read_accepted,
        load_accepted_generation_with_pointer_if_cached,
    )

    root = Path(run_dir)
    cached = load_accepted_generation_with_pointer_if_cached(root)
    return cached if cached is not None else _read_accepted(root)


def _require_incremental_anchor(pointer, student, anchor):
    if anchor is None:
        if student.generation != 0:
            _invalid(_REBUILD_REQUIRED)
        return
    run_id, generation, manifest, acceptance = anchor
    if run_id != student.run_id:
        _invalid(_REBUILD_REQUIRED)
    if student.generation == generation:
        if (pointer["manifest_sha256"] != manifest
                or pointer["acceptance_sha256"] != acceptance):
            _invalid(_REBUILD_REQUIRED)
        return
    if (student.generation == generation + 1
            and student.parent_manifest_sha256 == manifest):
        return
    _invalid(_REBUILD_REQUIRED)


def authenticated_cadence_attempts(run_dir: Path):
    """Resume the durable cadence projection and authenticate only its unseen tail."""
    root = Path(run_dir).resolve()
    if not (root / "bamf-state.json").exists():
        return ()
    from .active_grade_cadence_custody import read_current_cadence
    return _authenticated_cadence_attempts(root, read_current_cadence(root))


def _authenticated_cadence_attempts(root: Path, cadence_state):
    """Project the unseen tail against the cadence tip verified by this operation."""
    if not (root / "bamf-state.json").exists():
        return ()
    from bilqis_mlx.data_plane import data_plane

    plane = data_plane()
    version = _PROJECTION_SCHEMA
    state = plane.event_projection_state(root, _PROJECTION_KEY, version)
    if state is None:
        version = _PREVIOUS_PROJECTION_SCHEMA
        state = plane.event_projection_state(root, _PROJECTION_KEY, version)
    if state is None:
        version = _LEGACY_PROJECTION_SCHEMA
        state = plane.event_projection_state(root, _PROJECTION_KEY, version)
    attempts, historical, anchor = (), (), None
    missing_historical_attempts = 0
    offset = 0
    identity = None
    pointer, student = _current_accepted(root)
    if state is not None:
        record = state["payload"]
        if not isinstance(record, dict) or record.get("schema") != version:
            _invalid(_REBUILD_REQUIRED)
        if version == _LEGACY_PROJECTION_SCHEMA:
            restored = _restore_legacy_projection(record)
            if restored is None:
                _invalid(_REBUILD_REQUIRED)
            attempts, historical, anchor = restored
        else:
            restored = _restore_projection(record)
            if restored is None:
                _invalid(_REBUILD_REQUIRED)
            attempts, historical, anchor, missing_historical_attempts = restored
            if missing_historical_attempts and strict_mode_enabled():
                _invalid(_REBUILD_REQUIRED)
        offset = state["indexed_bytes"]
        identity = state["ledger_identity"]
        del record, restored
    elif student.generation != 0 or cadence_state is not None:
        _invalid(_REBUILD_REQUIRED)
    seen = _ProjectionReceipts(
        plane, root, historical, reset=version != _PROJECTION_SCHEMA)
    del historical, state
    pending = _pending_attempts(attempts, cadence_state)
    tail = plane.indexed_event_tail(root, offset)
    if identity is not None and (
            tail["rebuilt"] or tail["ledger_identity"] != identity):
        _invalid(_REBUILD_REQUIRED)
    _require_incremental_anchor(pointer, student, anchor)
    current_accounted = (anchor is not None and anchor[1] == student.generation
                         and version != _LEGACY_PROJECTION_SCHEMA)
    if current_accounted and version == _PREVIOUS_PROJECTION_SCHEMA:
        # V3 could remove a delivered outbox key; its anchor nevertheless proves
        # the current accepted outbox has already been credited.
        for key in _current_accepted_events(student):
            seen.add(key)
    if (version == _PROJECTION_SCHEMA and current_accounted
            and not tail["events"] and tail["indexed_bytes"] == offset
            and pending == attempts):
        return pending
    projected, seen = _incremental_attempts(
        root, tail["events"], pointer, student, list(pending), seen, anchor,
        current_accounted=current_accounted)
    _remember_projection(plane, root, tail, projected, pointer, student, seen,
                         missing_historical_attempts)
    return projected


def rebuild_authenticated_cadence_attempts(run_dir: Path):
    """Explicitly rebuild the durable projection by replaying accepted history."""
    root = Path(run_dir).resolve()
    if not (root / "bamf-state.json").exists():
        return ()
    from bilqis_mlx.data_plane import data_plane
    from .priority_rejection_replay import (
        HistoricalLegacyRejectionUnavailable, authenticated_rejection_event,
    )
    from bilqis_mlx.runtime.bamf_bundle.publication.preflight import (
        EVENT, PERFECT_TARGET_SKIPPED, HistoricalPerfectSkipUnavailable,
        authenticate_perfect_target_skip,
    )

    plane = data_plane()
    tail = plane.indexed_event_tail(root, 0)
    chain = _accepted_chain(root)
    accepted = _accepted_cadence_events(chain)
    seen = set()
    attempts = []
    missing_historical_attempts = 0
    tip_generation = max(chain, default=-1)
    allow_degraded_history = not strict_mode_enabled()
    for event in tail["events"]:
        if not isinstance(event, dict):
            continue
        if event.get("event") == "BAMF_C16_3_ACCEPTED" and isinstance(
                event.get("cadence"), dict):
            key = _canonical(event)
            if key not in accepted:
                _invalid("BAMF_ACTIVE_GRADE_CADENCE_ACCEPTED_EVENT_INVALID")
            if key not in seen:
                seen.add(key)
                attempts.append((
                    event["cadence"], event["capability"], "RETAINED"))
            continue
        evidence = event.get("evidence")
        cadence = evidence.get("cadence") if isinstance(evidence, dict) else None
        if event.get("event") not in {"BAMF_CANDIDATE_REJECTED", EVENT} or not isinstance(
                cadence, dict):
            continue
        parent = chain.get(event.get("generation"))
        if parent is None:
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_REJECTION_GENERATION_INVALID")
        capability = evidence.get("capability")
        if capability not in cadence.get("authorized_capability_ids", ()):
            _invalid("BAMF_ACTIVE_GRADE_CADENCE_REJECTION_EVENT_INVALID")
        allow_missing = allow_degraded_history and event["generation"] < tip_generation
        try:
            if event.get("event") == EVENT:
                authenticate_perfect_target_skip(
                    event, parent[0], parent[1], allow_missing_historical_witness=allow_missing)
                outcome = PERFECT_TARGET_SKIPPED
            else:
                if not authenticated_rejection_event(
                        event, parent[0], parent[1], allow_missing_legacy_history=allow_missing):
                    _invalid("BAMF_ACTIVE_GRADE_CADENCE_REJECTION_EVENT_INVALID")
                outcome = "REJECTED"
        except (HistoricalLegacyRejectionUnavailable, HistoricalPerfectSkipUnavailable):
            # Never count unproved historical attempts as terminal exposure.
            missing_historical_attempts += 1
            continue
        attempts.append((cadence, capability, outcome))
    for key, (generation, event) in sorted(
            accepted.items(), key=lambda item: item[1][0]):
        if key not in seen:
            seen.add(key)
            attempts.append((
                event["cadence"], event["capability"], "RETAINED"))
    pointer, student = _current_accepted(root)
    current = chain.get(student.generation)
    if (current is None or current[1] != pointer["manifest_sha256"]
            or current[0].run_id != student.run_id):
        _invalid(_REBUILD_REQUIRED)
    projected = tuple(attempts)
    _remember_projection(plane, root, tail, projected, pointer, student,
                         _ProjectionReceipts(plane, root, seen, reset=True),
                         missing_historical_attempts)
    if missing_historical_attempts:
        logging.getLogger(__name__).warning(
            "CADENCE HISTORY DEGRADED: omitted %d historical terminal attempt(s) "
            "with unavailable CAS witnesses; accepted custody and current "
            "rejection verification preserved. Strict replay requires original evidence.",
            missing_historical_attempts)
    return projected


__all__ = (
    "authenticated_cadence_attempts", "rebuild_authenticated_cadence_attempts",
)
