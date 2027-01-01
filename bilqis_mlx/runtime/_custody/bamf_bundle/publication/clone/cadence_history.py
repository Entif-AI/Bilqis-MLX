"""Read-only native cadence closure for the first advanced clone profile.

Only the initial MAIN phase with directly explained terminal transitions is
supported. Recovery, boundary and scheduler-context changes require their own
replay authority before admission. Call under the already authenticated source
operator, pointer and journal locks; never heal source custody or write indexes.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.runtime.active_grade_cadence_contracts import (
    ActiveGradeCadenceDisposition, ActiveGradeCadencePhase,
    CADENCE_POINTER_SCHEMA, CADENCE_POLICY_EPOCH, CADENCE_SCHEMA,
    _issue_cadence_authorization, cadence_state_from_record,
)
from bilqis_mlx.runtime.active_grade_cadence_custody import _state_chain_tip
from bilqis_mlx.runtime.active_grade_cadence_policy import _phase_digest
from bilqis_mlx.runtime.active_grade_cadence_projection_store import _pending_attempts
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode

from ...records import canonical, invalid
from .c09_history import _decode_record
from .genesis_scope import _read_selected_file
from .payload import ClonePayloadDependency, _Payload


_MAX_STATES = 4096


@dataclass(frozen=True)
class CadenceTerminalWitness:
    event_id: str
    generation: int
    authorization: bytes
    capability: str
    outcome: str


@dataclass(frozen=True)
class NativeCadenceCloneCensus:
    dependencies: tuple[ClonePayloadDependency, ...]
    state_tip_sha256: str | None
    attempts: tuple[CadenceTerminalWitness, ...]
    pending: tuple[CadenceTerminalWitness, ...]

    @property
    def requires_independent_initial_authority(self) -> bool:
        """A structural nonempty cadence is not an independently authorized root."""
        return self.state_tip_sha256 is not None

    @property
    def payload_bytes(self) -> int:
        return sum(item.bytes for item in self.dependencies)


def _terminal_attempts(raw, history, rejections):
    accepted = {}
    manifests = {item.generation: item.manifest_sha256 for item in history.nodes}
    for outbox in history.outboxes:
        for encoded in outbox.event_records:
            item = _decode_record(encoded)
            accepted[item["event_id"]] = (encoded + b"\n", outbox.generation)
    verified = {item.event_id: item for item in rejections.witnesses}
    attempts = []
    for line in raw.splitlines(keepends=True):
        event = _decode_record(line)
        event_id = event.get("event_id")
        if event.get("event") == "BAMF_PERFECT_TARGET_SKIPPED":
            invalid("BAMF_CLONE_CADENCE_PERFECT_SKIP_UNSUPPORTED")
        if event.get("event") == "BAMF_C16_3_ACCEPTED":
            cadence = event.get("cadence")
            if cadence is None:
                continue
            generation = event.get("parent_generation")
            capability = event.get("capability")
            outcome = "RETAINED"
            if (type(generation) is not int or generation < 0 or accepted.get(event_id) != (line, generation + 1)
                    or manifests.get(generation) != event.get("accepted_manifest_sha256")):
                invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
        elif event.get("event") == "BAMF_CANDIDATE_REJECTED":
            evidence = event.get("evidence", {})
            cadence = evidence.get("cadence")
            if cadence is None:
                continue
            generation = event.get("generation")
            capability = evidence.get("capability")
            outcome = "REJECTED"
            witness = verified.get(event_id)
            if (witness is None or witness.generation != generation
                    or witness.visit_id != evidence.get("visit_id")):
                invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
        else:
            evidence = event.get("evidence")
            if event.get("cadence") is not None or (
                    isinstance(evidence, dict) and evidence.get("cadence") is not None):
                invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
            continue
        if not isinstance(cadence, dict) or not isinstance(capability, str):
            invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
        attempts.append(CadenceTerminalWitness(event_id, generation,
                                               canonical(cadence), capability, outcome))
    return tuple(attempts)


def _selected_record(payload, run_dir, path):
    payload.local(run_dir, path)
    dependency = payload.entries[("run-file", path.relative_to(run_dir).as_posix())]
    return _decode_record(_read_selected_file(run_dir, dependency))


def _read_state_chain(run_dir, payload, run_id):
    root = run_dir / "active-grade-cadence"
    if (root.is_symlink() or not root.is_dir() or root.resolve() != root
            or root.is_mount() or root.stat().st_dev != run_dir.stat().st_dev):
        invalid("BAMF_CLONE_CADENCE_PATH_INVALID")
    if {entry.name for entry in root.iterdir()} != {"current.json", "states"}:
        invalid("BAMF_CLONE_CADENCE_PATH_INVALID")
    states_root = root / "states"
    if (states_root.is_symlink() or not states_root.is_dir() or states_root.resolve() != states_root
            or states_root.is_mount() or states_root.stat().st_dev != run_dir.stat().st_dev):
        invalid("BAMF_CLONE_CADENCE_PATH_INVALID")
    entries = tuple(states_root.iterdir())
    if not 1 <= len(entries) <= _MAX_STATES:
        invalid("BAMF_CLONE_CADENCE_STATE_LIMIT")
    chain = []
    for path in entries:
        if path.suffix != ".json" or len(path.stem) != SHA256_HEX_LENGTH:
            invalid("BAMF_CLONE_CADENCE_PATH_INVALID")
        state = cadence_state_from_record(_selected_record(payload, run_dir, path))
        if state.cadence_sha256 != path.stem or state.run_id != run_id:
            invalid("BAMF_CLONE_CADENCE_STATE_DRIFT")
        chain.append(state)
    # The native reader authenticates canonical on-disk bytes and unique ancestry,
    # but does not heal or write the pointer (unlike read_current_cadence).
    tip = _state_chain_tip(run_dir)
    chain.sort(key=lambda state: state.revision)
    pointer = _selected_record(payload, run_dir, root / "current.json")
    if (tip != chain[-1] or pointer != {
            "schema": CADENCE_POINTER_SCHEMA, "cadence_sha256": tip.cadence_sha256}):
        invalid("BAMF_CLONE_CADENCE_POINTER_DRIFT")
    # _state_chain_tip deliberately doesn't read pointer bytes. Require the
    # owner's canonical pointer wire format, not merely JSON equivalence.
    expected = (json.dumps(pointer, sort_keys=True, indent=2, ensure_ascii=False,
                           allow_nan=False) + "\n").encode()
    dependency = payload.entries[("run-file", (root / "current.json").relative_to(run_dir).as_posix())]
    if _read_selected_file(run_dir, dependency) != expected:
        invalid("BAMF_CLONE_CADENCE_POINTER_DRIFT")
    payload.require_unchanged()
    return tuple(chain)


def _require_initial_main(chain):
    first = chain[0]
    if (first.schema != CADENCE_SCHEMA or first.policy_epoch != CADENCE_POLICY_EPOCH
            or first.cadence_epoch != 0 or first.phase is not ActiveGradeCadencePhase.MAIN
            or first.phase_round != 0 or first.revision != 0 or first.predecessor_sha256 is not None
            or first.attempted_capability_ids or not first.phase_capability_ids
            or first.recovery_attempt_counts or first.recovery_retained_counts
            or first.recovery_rejected_counts):
        invalid("BAMF_CLONE_CADENCE_PHASE_UNSUPPORTED")
    expected_phase = _phase_digest(
        activation_sha256=first.active_grade_activation_sha256,
        definition_sha256=first.active_grade_definition_sha256,
        cadence_epoch=first.cadence_epoch, member_census_sha256=first.member_census_sha256,
        phase=first.phase, phase_round=first.phase_round,
        capability_ids=first.phase_capability_ids, deficit_evidence_sha256=first.deficit_evidence_sha256)
    if first.phase_sha256 != expected_phase:
        invalid("BAMF_CLONE_CADENCE_STATE_DRIFT")


def _require_authorization(state, attempt):
    record = _decode_record(attempt.authorization)
    capabilities = record.get("authorized_capability_ids")
    if not isinstance(capabilities, list):
        invalid("BAMF_CLONE_CADENCE_AUTHORIZATION_DRIFT")
    authorization = _issue_cadence_authorization(
        state, tuple(capabilities), ActiveGradeCadenceDisposition.TEACHING)
    if (canonical(authorization.to_record()) != attempt.authorization
            or attempt.capability not in capabilities
            or set(capabilities) & set(state.attempted_capability_ids)):
        invalid("BAMF_CLONE_CADENCE_AUTHORIZATION_DRIFT")


def _explain_transitions(chain, attempts):
    _require_initial_main(chain)
    if len(attempts) not in (len(chain) - 1, len(chain)):
        invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
    for index, attempt in enumerate(attempts):
        current = chain[index]
        _require_authorization(current, attempt)
        if index + 1 < len(chain):
            successor = chain[index + 1]
            expected = current.to_record()
            # In MAIN, the native consume operation modifies only these fields.
            expected.update(revision=current.revision + 1,
                            predecessor_sha256=current.cadence_sha256,
                            cadence_sha256=successor.cadence_sha256,
                            attempted_capability_ids=[
                                *current.attempted_capability_ids, attempt.capability])
            if successor.to_record() != expected:
                invalid("BAMF_CLONE_CADENCE_PHASE_UNSUPPORTED")
    semantic = tuple((_decode_record(item.authorization), item.capability, item.outcome)
                     for item in attempts)
    pending = _pending_attempts(semantic, chain[-1])
    expected_pending = semantic[len(chain) - 1:]
    if pending != expected_pending:
        invalid("BAMF_CLONE_CADENCE_TERMINAL_AUTHORITY_DRIFT")
    return attempts[len(chain) - 1:]


def capture_cadence_history(run_dir: Path, history, raw_journal: bytes, rejections, *, maximum: int):
    """Observe exact cadence files and terminal chronology, not initial authority."""
    with evidence_mode(strict=True):
        attempts = _terminal_attempts(raw_journal, history, rejections)
        root = run_dir / "active-grade-cadence"
        if not root.exists() and not root.is_symlink():
            if attempts:
                invalid("BAMF_CLONE_CADENCE_STATE_REQUIRED")
            return NativeCadenceCloneCensus((), None, (), ())
        payload = _Payload(maximum)
        chain = _read_state_chain(run_dir, payload, history.authority.run_id)
        pending = _explain_transitions(chain, attempts)
        payload.require_unchanged()
        return NativeCadenceCloneCensus(
            tuple(payload.entries[key] for key in sorted(payload.entries)),
            chain[-1].cadence_sha256, attempts, pending)
