"""Immutable C05 baseline projection of one authenticated B13 parent."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .lifecycle import BaselineLedger
from ..capability_evaluation import _invalid


_UNSUPPORTED_RECORD = object()


def _freeze_native(value):
    if value is None or type(value) in (str, int):
        return value
    if type(value) is dict:
        if any(type(key) is not str for key in value):
            return _UNSUPPORTED_RECORD
        children = {key: _freeze_native(child) for key, child in value.items()}
        if any(child is _UNSUPPORTED_RECORD for child in children.values()):
            return _UNSUPPORTED_RECORD
        return MappingProxyType(children)
    if type(value) is list:
        children = tuple(_freeze_native(child) for child in value)
        if any(child is _UNSUPPORTED_RECORD for child in children):
            return _UNSUPPORTED_RECORD
        return children
    return _UNSUPPORTED_RECORD


def _thaw_native(frozen):
    if type(frozen) is MappingProxyType:
        return {key: _thaw_native(value) for key, value in frozen.items()}
    if type(frozen) is tuple:
        return [_thaw_native(value) for value in frozen]
    return frozen


def _matches_native(value, frozen) -> bool:
    if type(frozen) is MappingProxyType:
        return (type(value) is dict and len(value) == len(frozen)
                and all(type(key) is str and key in frozen
                        and _matches_native(child, frozen[key])
                        for key, child in value.items()))
    if type(frozen) is tuple:
        return (type(value) is list and len(value) == len(frozen)
                and all(_matches_native(child, expected)
                        for child, expected in zip(value, frozen)))
    return type(value) is type(frozen) and value == frozen


@dataclass(frozen=True)
class _BaselineEvidenceSnapshot:
    ledger: BaselineLedger
    digest: str
    _record: object

    def read(self, record) -> tuple[BaselineLedger, str]:
        if _matches_native(record, self._record):
            return self.ledger, self.digest
        # Preserve validation and lawful semantic equivalence (e.g. absent
        # versus explicit empty). A changed accepted ledger cannot replace the
        # owner snapshot, even before a protection plan has been bound.
        ledger = BaselineLedger.from_optional_record(record)
        digest = ledger.digest
        if digest != self.digest:
            _invalid("BAMF_C05_RETENTION_PROTECTION_PLAN_DRIFT")
        return ledger, digest


def capture_accepted_baseline_snapshot(record) -> _BaselineEvidenceSnapshot | None:
    """Called only from original authenticated B13 hydration."""
    frozen = _freeze_native(record)
    if frozen is _UNSUPPORTED_RECORD:
        return None
    ledger = BaselineLedger.from_optional_record(_thaw_native(frozen))
    if not _matches_native(record, frozen):
        _invalid("BAMF_C05_RETENTION_PROTECTION_PLAN_DRIFT")
    return _BaselineEvidenceSnapshot(ledger, ledger.digest, frozen)


def current_baseline_evidence(cache, parent, *, include_digest=False):
    """Reuse an exact owner snapshot, otherwise preserve the ordinary parser."""
    from bilqis_mlx.runtime.bamf_bundle.accepted_execution_cache import (
        accepted_baseline_snapshot,
    )

    snapshot = accepted_baseline_snapshot(cache, parent)
    if snapshot is not None:
        return snapshot.read(parent.baseline_evidence)
    ledger = BaselineLedger.from_optional_record(parent.baseline_evidence)
    return ledger, ledger.digest if include_digest else None
