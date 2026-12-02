"""Process-live records and object guards for accepted currentness."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

from ..records import CompleteStudent, invalid


_ISSUER = object()
_STEP_ISSUER = object()


class _AcceptedCurrentnessStepOwner:
    """Private revocation clock for same-step accepted-state reuse."""

    def __init__(self):
        self.lock = Lock()
        self.epoch = 0

    def advance(self) -> int:
        with self.lock:
            self.epoch += 1
            return self.epoch

    def require(self, epoch: int) -> None:
        with self.lock:
            if epoch != self.epoch:
                invalid("B13_CURRENTNESS_STEP_STALE")


class VisitCurrentnessMetrics:
    """Observational counters for expensive currentness surfaces in one visit."""

    def __init__(self):
        self._lock = Lock()
        self._values = {
            "deep_authentication_count": 0,
            "accepted_cache_currentness_count": 0,
            "full_candidate_identity_hashes": 0,
            "bundle_tree_scans": 0,
        }

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            if name not in self._values or type(amount) is not int or amount < 0:
                invalid("BAMF_CURRENTNESS_METRICS_INVALID")
            self._values[name] += amount

    def to_record(self) -> dict:
        with self._lock:
            return dict(self._values)


def _retained_object_guard(parent: CompleteStudent) -> tuple:
    state = parent.retained_state
    optimizer = state.optimizer
    groups = []
    for group in ("parameters", "m", "v", "update_counts"):
        values = getattr(optimizer, group)
        groups.append((
            group,
            id(values),
            tuple((name, id(value)) for name, value in sorted(values.items())),
        ))
    return (
        id(state), id(optimizer), state.optimizer_step,
        id(state.policy), id(state.allocations), tuple(groups),
    )


def _retained_root_guard(parent: CompleteStudent) -> tuple:
    """Cheap structural guard after full accepted-state authentication."""
    state = parent.retained_state
    optimizer = state.optimizer
    return (
        id(state), id(optimizer), state.optimizer_step,
        id(state.policy), id(state.allocations),
        tuple((group, id(getattr(optimizer, group)))
              for group in ("parameters", "m", "v", "update_counts")),
    )


def _stat_identity(path: Path) -> tuple[int, int, int, int, int]:
    info = path.stat()
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@dataclass(frozen=True, init=False, eq=False)
class AcceptedCurrentnessTransaction:
    """One process-live proof reused while the accepted parent cannot change."""

    candidate_identity_sha256: str
    accepted_manifest_sha256: str
    generation_binding: str
    topology_digest: str
    extents_digest: str
    _run_dir: Path = field(repr=False)
    _parent: CompleteStudent = field(repr=False, compare=False)
    _cache: object = field(repr=False, compare=False)
    _pointer_sha256: str = field(repr=False)
    _acceptance_sha256: str = field(repr=False)
    _acceptance_identity: tuple = field(repr=False)
    _bundle_currentness: object = field(repr=False, compare=False)
    _source_currentness: object = field(repr=False, compare=False)
    _correction_frontier_sha256: str = field(repr=False)
    _retained_guard: tuple = field(repr=False, compare=False)
    _retained_root: tuple = field(repr=False, compare=False)
    _step_owner: object = field(repr=False, compare=False)
    _metrics: VisitCurrentnessMetrics = field(repr=False, compare=False)
    _issuance: object = field(repr=False, compare=False)

    def __init__(self, *args, **kwargs):
        invalid("B13_CURRENTNESS_CALLER_CONSTRUCTION_FORBIDDEN")


def _activate(transaction: AcceptedCurrentnessTransaction) -> None:
    object.__setattr__(transaction._cache, "_currentness_transaction", transaction)


@dataclass(frozen=True, init=False, eq=False)
class AcceptedCurrentnessStep:
    """Opaque proof that every mutable accepted edge was checked for this step."""

    _transaction: AcceptedCurrentnessTransaction = field(repr=False, compare=False)
    _parent: CompleteStudent = field(repr=False, compare=False)
    _owner: object = field(repr=False, compare=False)
    _epoch: int = field(repr=False, compare=False)
    _issuance: object = field(repr=False, compare=False)

    def __init__(self, *args, **kwargs):
        invalid("B13_CURRENTNESS_STEP_CALLER_CONSTRUCTION_FORBIDDEN")


def _issue_currentness_step(
        transaction: AcceptedCurrentnessTransaction,
        parent: CompleteStudent) -> AcceptedCurrentnessStep:
    epoch = transaction._step_owner.advance()
    step = object.__new__(AcceptedCurrentnessStep)
    for name, value in (
        ("_transaction", transaction), ("_parent", parent),
        ("_owner", transaction._step_owner), ("_epoch", epoch),
        ("_issuance", _STEP_ISSUER),
    ):
        object.__setattr__(step, name, value)
    return step


__all__ = (
    "AcceptedCurrentnessStep",
    "AcceptedCurrentnessTransaction",
    "VisitCurrentnessMetrics",
)
