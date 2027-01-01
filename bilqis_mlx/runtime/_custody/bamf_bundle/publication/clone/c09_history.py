"""Read-only advanced clone census of current accepted C09 correction history.

This first advanced profile authenticates signed corrections only; other C09
record families and ordinary teacher/cadence events need their own owner proof.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.accepted_correction_ledger import _accepted_corrections_from_records
from bilqis_mlx.runtime.accepted_correction_records import (
    ACCEPTED_EVENT_TYPES, CORRECTION_EVENT, _canonical as canonical_c09,
    lineage_records_from_bytes, validate_record,
)
from bilqis_mlx.runtime.accepted_correction_storage import (
    committed_history, existing_readonly_ledger_lock, history_state, ledger_path,
    read_transaction, verify_committed_history,
)

from ...records import canonical, invalid, sha
from ...source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN, resolve_source_authority_registry
from ..storage import _pointer_read_lock
from .census import AcceptedAuthorityCloneCensus, capture_current_run_authority
from .source_paths import require_source_file


_MAX_LEDGER_BYTES = 128 * 1024**2
_MAX_METADATA_BYTES = 16 * 1024**2


@dataclass(frozen=True)
class CorrectionManifestHistory:
    manifest_sha256: str
    committed: bool
    event_ids: tuple[str, ...]
    records_sha256: str


@dataclass(frozen=True)
class AcceptedCorrectionCloneCensus:
    authority: AcceptedAuthorityCloneCensus
    ledger_sha256: str
    ledger_bytes: int
    source_registry_sha256: str
    correction_records: tuple[bytes, ...]
    histories: tuple[CorrectionManifestHistory, ...]


def _identity(detail):
    return detail.st_dev, detail.st_ino, detail.st_size, detail.st_mtime_ns, detail.st_ctime_ns


def _read_pinned(path: Path, root: Path, maximum: int, *, expected=None):
    before = require_source_file(path, root)
    if before.st_size > maximum:
        invalid("BAMF_C09_CLONE_LEDGER_BUDGET_EXCEEDED")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        opened = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    if (_identity(opened) != _identity(before) or _identity(after) != _identity(before)
            or _identity(require_source_file(path, root)) != _identity(before)
            or len(raw) != before.st_size or (expected is not None and sha(raw) != expected)):
        invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
    return raw, _identity(before)


def _strict_object(pairs):
    item = {}
    for key, value in pairs:
        if key in item:
            invalid("BAMF_C09_CLONE_LEDGER_DUPLICATE_JSON_KEY")
        item[key] = value
    return item


def _decode_record(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_strict_object,
                          parse_constant=lambda _: invalid("BAMF_C09_CLONE_LEDGER_INVALID"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        invalid("BAMF_C09_CLONE_LEDGER_INVALID")


def _exact_correction_records(raw: bytes, lineage: tuple[str, ...]):
    allowed = frozenset(lineage)
    seen = set()
    encoded_records = []
    for encoded in raw.splitlines(keepends=True):
        if not encoded.endswith(b"\n"):
            invalid("BAMF_C09_CLONE_LEDGER_INVALID")
        item = _decode_record(encoded)
        if not isinstance(item, dict):
            invalid("BAMF_C09_CLONE_LEDGER_INVALID")
        if item.get("event") not in ACCEPTED_EVENT_TYPES:
            continue  # ordinary event authority is outside this census
        if item.get("accepted_manifest_sha256") not in allowed:
            invalid("BAMF_C09_CLONE_FOREIGN_MANIFEST_EVENT")
        if item.get("event") != CORRECTION_EVENT:
            invalid("BAMF_C09_CLONE_EVENT_FAMILY_UNSUPPORTED")
        validate_record(item, item["accepted_manifest_sha256"])
        if encoded != canonical_c09(item) + b"\n" or item["event_id"] in seen:
            invalid("BAMF_C09_CLONE_NONCANONICAL_EVENT")
        seen.add(item["event_id"])
        encoded_records.append(canonical_c09(item))
    records = lineage_records_from_bytes(raw, lineage)
    if tuple(canonical_c09(item) for item in records) != tuple(encoded_records):
        invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
    return records, tuple(encoded_records)


def _logical_histories(run_dir: Path, lineage, records):
    histories = []
    for manifest in lineage:
        if read_transaction(run_dir, manifest) is not None:
            invalid("BAMF_C09_CLONE_SOURCE_TRANSACTION_PREPARED")
        subset = tuple(item for item in records if item["accepted_manifest_sha256"] == manifest)
        committed = committed_history(run_dir, manifest)
        if committed is None and subset:
            invalid("BAMF_C09_CLONE_HISTORY_COMMITMENT_REQUIRED")
        verify_committed_history(run_dir, manifest, subset)
        state = history_state(subset)
        histories.append(CorrectionManifestHistory(manifest, committed is not None,
                                                   tuple(state["event_ids"]), state["records_sha256"]))
    return tuple(histories)


def _exact_registry(run_dir: Path, authority: AcceptedAuthorityCloneCensus):
    tip = authority.tip
    bundle = run_dir / "bamf-bundles" / tip.manifest_sha256
    raw, _ = _read_pinned(bundle / "manifest.json", run_dir, _MAX_METADATA_BYTES, expected=tip.manifest_sha256)
    manifest = _decode_record(raw)
    binding = manifest["sidecars"]["correction_frontier"]
    filename = binding["filename"]
    if Path(filename).name != filename:
        invalid("BAMF_C09_CLONE_SOURCE_PATH_INVALID")
    raw, _ = _read_pinned(bundle / filename, run_dir, _MAX_METADATA_BYTES, expected=binding["sha256"])
    frontier = _decode_record(raw)
    if ("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier):
        if frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN:
            invalid("BAMF_C09_CLONE_RUN_LOCAL_TRUST_UNSUPPORTED")
    registry = resolve_source_authority_registry(run_dir, frontier)
    digest = sha(canonical(None)) if registry is None else registry.digest
    if any(checkpoint.source_authority_registry_sha256 != digest for checkpoint in authority.checkpoints):
        invalid("BAMF_C09_CLONE_SOURCE_AUTHORITY_HISTORY_UNSUPPORTED")
    return registry, digest


def capture_current_correction_history(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_checkpoints: int,
        max_ledger_bytes: int) -> AcceptedCorrectionCloneCensus:
    """Capture exact current B13 lineage, signed C09 corrections and commitments.

    No recovery, history/reference reissue, journal mutation, source lock creation
    or destination import occurs. The existing source C09 lock must be present;
    nonempty uncommitted or prepared history and unsupported families fail closed.
    """
    run_dir = Path(run_dir)
    if type(max_ledger_bytes) is not int or not 1 <= max_ledger_bytes <= _MAX_LEDGER_BYTES:
        invalid("BAMF_C09_CLONE_LEDGER_BUDGET_EXCEEDED")
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_checkpoints": max_checkpoints}
    with bind_existing_source_data_plane(source_plane):
        authority = capture_current_run_authority(run_dir, **args)
        lineage = tuple(item.manifest_sha256 for item in authority.checkpoints)
        with _pointer_read_lock(run_dir), existing_readonly_ledger_lock(run_dir):
            raw, identity = _read_pinned(ledger_path(run_dir), run_dir, max_ledger_bytes)
            records, encoded = _exact_correction_records(raw, lineage)
            histories = _logical_histories(run_dir, lineage, records)
            registry, digest = _exact_registry(run_dir, authority)
            if records:
                _accepted_corrections_from_records(records, registry)
            if (capture_current_run_authority(run_dir, **args) != authority
                    or _read_pinned(ledger_path(run_dir), run_dir, max_ledger_bytes) != (raw, identity)
                    or _logical_histories(run_dir, lineage, records) != histories
                    or _exact_registry(run_dir, authority)[1] != digest):
                invalid("BAMF_C09_CLONE_SOURCE_CHANGED")
            return AcceptedCorrectionCloneCensus(authority, sha(raw), len(raw), digest, encoded, histories)
