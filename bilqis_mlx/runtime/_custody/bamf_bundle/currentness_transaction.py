"""Visit-scoped accepted-state currentness over one already authenticated parent."""
from __future__ import annotations

from pathlib import Path

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.semantics.domains import contract_digest

from .bundle_currentness import require_bamf_bundle_currentness
from .records import CompleteStudent, canonical, invalid, sha
from .source_authority_custody import (
    bind_source_authority_currentness,
    require_source_authority_currentness,
)
from .currentness_transaction_parts.contracts import (
    AcceptedCurrentnessStep,
    AcceptedCurrentnessTransaction,
    VisitCurrentnessMetrics,
    _AcceptedCurrentnessStepOwner,
    _ISSUER,
    _STEP_ISSUER,
    _activate,
    _issue_currentness_step,
    _retained_object_guard,
    _retained_root_guard,
    _stat_identity,
)


def _pointer_snapshot(
        run_dir: Path, expected_manifest_sha256: str, *,
        expected_run_id: str, expected_generation: int):
    from .publication import _pointer_read_lock, _read_pointer

    run_dir = Path(run_dir).resolve()
    with _pointer_read_lock(run_dir):
        pointer = _read_pointer(run_dir / "bamf-state.json")
        if (not isinstance(pointer, dict)
                or pointer.get("manifest_sha256") != expected_manifest_sha256
                or pointer.get("run_id") != expected_run_id
                or pointer.get("generation") != expected_generation
                or not isinstance(pointer.get("acceptance_sha256"), str)):
            invalid("B13_CURRENTNESS_POINTER_DRIFT")
        acceptance = run_dir / "bamf-acceptance" / f"{expected_manifest_sha256}.json"
        if acceptance.is_symlink() or not acceptance.is_file():
            invalid("B13_CURRENTNESS_ACCEPTANCE_DRIFT")
        try:
            acceptance_identity = _stat_identity(acceptance)
        except OSError:
            invalid("B13_CURRENTNESS_ACCEPTANCE_DRIFT")
    return sha(canonical(pointer)), pointer["acceptance_sha256"], acceptance_identity


def bind_accepted_currentness_transaction(
        run_dir: Path, parent: CompleteStudent, cache, *,
        metrics: VisitCurrentnessMetrics | None = None,
) -> AcceptedCurrentnessTransaction:
    """Deep-authenticate B13/C09 once and issue a reusable visit witness."""
    if type(parent) is not CompleteStudent:
        invalid("B13_CURRENTNESS_PARENT_INVALID")
    candidate_identity = getattr(cache, "_candidate_identity_sha256", None)
    if (cache.run_id != parent.run_id or cache.generation != parent.generation
            or not isinstance(candidate_identity, str)
            or len(candidate_identity) != SHA256_HEX_LENGTH):
        invalid("B13_CURRENTNESS_PARENT_DRIFT")
    metrics = metrics or VisitCurrentnessMetrics()
    run_dir = Path(run_dir).resolve()
    before = _pointer_snapshot(
        run_dir, cache.accepted_manifest_sha256,
        expected_run_id=cache.run_id, expected_generation=cache.generation)
    bundle = require_bamf_bundle_currentness(cache._bundle_currentness)
    source = bind_source_authority_currentness(
        run_dir, parent.correction_frontier, cache._correction_registry)
    after = _pointer_snapshot(
        run_dir, cache.accepted_manifest_sha256,
        expected_run_id=cache.run_id, expected_generation=cache.generation)
    if before != after:
        invalid("B13_CURRENTNESS_POINTER_DRIFT")
    transaction = object.__new__(AcceptedCurrentnessTransaction)
    for name, value in (
        ("candidate_identity_sha256", candidate_identity),
        ("accepted_manifest_sha256", cache.accepted_manifest_sha256),
        ("generation_binding", cache.generation_binding),
        ("topology_digest", parent.topology.digest),
        ("extents_digest", parent.extents.digest),
        ("_run_dir", run_dir),
        ("_parent", parent),
        ("_cache", cache),
        ("_pointer_sha256", after[0]),
        ("_acceptance_sha256", after[1]),
        ("_acceptance_identity", after[2]),
        ("_bundle_currentness", bundle),
        ("_source_currentness", source),
        ("_correction_frontier_sha256", contract_digest(parent.correction_frontier)),
        ("_retained_guard", _retained_object_guard(parent)),
        ("_retained_root", _retained_root_guard(parent)),
        ("_step_owner", _AcceptedCurrentnessStepOwner()),
        ("_metrics", metrics),
        ("_issuance", _ISSUER),
    ):
        object.__setattr__(transaction, name, value)
    metrics.increment("deep_authentication_count")
    _activate(transaction)
    return transaction


def _require_live_mutable_edges(
        transaction: AcceptedCurrentnessTransaction,
        parent: CompleteStudent) -> None:
    """Recheck cheap mutable B13/C09 edges without repeating deep authentication."""
    pointer_sha256, acceptance_sha256, acceptance_identity = _pointer_snapshot(
        transaction._run_dir, transaction.accepted_manifest_sha256,
        expected_run_id=transaction._cache.run_id,
        expected_generation=transaction._cache.generation)
    if (pointer_sha256 != transaction._pointer_sha256
            or acceptance_sha256 != transaction._acceptance_sha256
            or acceptance_identity != transaction._acceptance_identity
            or contract_digest(parent.correction_frontier)
               != transaction._correction_frontier_sha256):
        invalid("B13_CURRENTNESS_TRANSACTION_DRIFT")
    require_bamf_bundle_currentness(transaction._bundle_currentness)
    require_source_authority_currentness(
        transaction._source_currentness, transaction._run_dir,
        parent.correction_frontier, transaction._cache._correction_registry)


def require_accepted_currentness_step(
        step, transaction: AcceptedCurrentnessTransaction,
        parent: CompleteStudent) -> AcceptedCurrentnessStep:
    """Require the latest process-local step proof without repeating owner I/O."""
    if (type(step) is not AcceptedCurrentnessStep
            or getattr(step, "_issuance", None) is not _STEP_ISSUER
            or step._transaction is not transaction
            or step._parent is not parent
            or step._owner is not transaction._step_owner
            or transaction._parent is not parent
            or getattr(transaction._cache, "_currentness_transaction", None)
               is not transaction
            or transaction._cache.accepted_manifest_sha256
               != transaction.accepted_manifest_sha256
            or transaction._cache.generation_binding != transaction.generation_binding
            or getattr(transaction._cache, "_candidate_identity_sha256", None)
               != transaction.candidate_identity_sha256
            or parent.topology.digest != transaction.topology_digest
            or parent.extents.digest != transaction.extents_digest
            or _retained_root_guard(parent) != transaction._retained_root):
        invalid("B13_CURRENTNESS_STEP_DRIFT")
    step._owner.require(step._epoch)
    return step


def require_live_accepted_currentness_step(
        step, transaction: AcceptedCurrentnessTransaction,
        parent: CompleteStudent) -> AcceptedCurrentnessStep:
    """Fence the final pre-neural boundary against live B13/C09 drift."""
    require_accepted_currentness_step(step, transaction, parent)
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_mode_enabled,
    )
    if strict_mode_enabled():
        _require_live_mutable_edges(transaction, parent)
    step._owner.require(step._epoch)
    return step


def require_accepted_currentness(transaction, cache=None, parent=None):
    """O(1) process-local proof used by downstream consumers inside a boundary."""
    if (type(transaction) is not AcceptedCurrentnessTransaction
            or getattr(transaction, "_issuance", None) is not _ISSUER
            or (cache is not None and transaction._cache is not cache)
            or (parent is not None and transaction._parent is not parent)
            or getattr(transaction._cache, "_currentness_transaction", None)
            is not transaction
            or transaction._cache.accepted_manifest_sha256
            != transaction.accepted_manifest_sha256
            or transaction._cache.generation_binding != transaction.generation_binding
            or transaction._parent.topology.digest != transaction.topology_digest
            or transaction._parent.extents.digest != transaction.extents_digest
            or _retained_object_guard(transaction._parent) != transaction._retained_guard):
        invalid("B13_CURRENTNESS_TRANSACTION_DRIFT")
    return transaction


def refresh_accepted_currentness(transaction, parent: CompleteStudent):
    """Check all mutable accepted-state edges once before the next neural step."""
    require_accepted_currentness(transaction, transaction._cache, parent)
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
        strict_mode_enabled,
    )
    if strict_mode_enabled():
        _require_live_mutable_edges(transaction, parent)
        transaction._metrics.increment("accepted_cache_currentness_count")
    _activate(transaction)
    return _issue_currentness_step(transaction, parent)


def retire_accepted_currentness(transaction, cache) -> None:
    """Revoke one superseded generation's process-live currentness ownership."""
    if (type(transaction) is not AcceptedCurrentnessTransaction
            or transaction._cache is not cache
            or getattr(cache, "_currentness_transaction", None) is not transaction):
        invalid("B13_CURRENTNESS_TRANSACTION_DRIFT")
    transaction._step_owner.advance()
    object.__setattr__(cache, "_currentness_transaction", None)


def accepted_currentness_identity(transaction, parent: CompleteStudent):
    """Return the already paid-for accepted parent identity without tensor hashing."""
    require_accepted_currentness(transaction, transaction._cache, parent)
    from .accepted_runtime import AcceptedGenerationIdentity
    return AcceptedGenerationIdentity(
        run_id=parent.run_id,
        generation=parent.generation,
        manifest_sha256=transaction.accepted_manifest_sha256,
        topology_digest=transaction.topology_digest,
        extents_digest=transaction.extents_digest,
        optimizer_step=parent.retained_state.optimizer_step,
        candidate_identity_sha256=transaction.candidate_identity_sha256,
    )


def currentness_metrics(transaction) -> dict:
    require_accepted_currentness(transaction)
    return transaction._metrics.to_record()


__all__ = (
    "AcceptedCurrentnessStep",
    "AcceptedCurrentnessTransaction",
    "VisitCurrentnessMetrics",
    "accepted_currentness_identity",
    "bind_accepted_currentness_transaction",
    "currentness_metrics",
    "refresh_accepted_currentness",
    "retire_accepted_currentness",
    "require_accepted_currentness",
    "require_accepted_currentness_step",
    "require_live_accepted_currentness_step",
)
