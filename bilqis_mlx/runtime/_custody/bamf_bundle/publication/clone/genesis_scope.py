"""Narrow same-host genesis profile before a clone may stage destination custody."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.checkpoint_outbox import ordinary_outbox_lineage
from bilqis_mlx.runtime.state import _canonical as canonical_event
from bilqis_mlx.runtime.accepted_correction_storage import (
    committed_history, read_transaction,
)

from ...records import canonical, invalid, sha
from ...source_authority_custody import (
    HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN, resolve_source_authority_registry,
)
from .payload import ClonePayloadDependency, GenesisClonePayloadCensus, _Payload, capture_genesis_clone_payload
from .source_paths import require_source_file


@dataclass(frozen=True)
class GenesisCloneSourceScope:
    payload: GenesisClonePayloadCensus
    events: ClonePayloadDependency
    source_registry_sha256: str

    @property
    def payload_bytes(self) -> int:
        return self.payload.payload_bytes + self.events.bytes


def _require_fresh_genesis_layout(run_dir: Path, tip, payload: GenesisClonePayloadCensus) -> None:
    # This first scope cannot erase accepted/rejected history or live operator
    # state. Never add new directories to this list without an owner contract.
    expected_dirs = {
        "bamf-bundles": {tip.manifest_sha256},
        "bamf-acceptance": {f"{tip.manifest_sha256}.json"},
        "bamf-feature-commitments": {f"{tip.manifest_sha256}.json"},
        "bamf-feature-artifacts": {tip.feature_artifact_sha256},
        "factory-releases": {f"{tip.factory_release_sha256}.json"},
    }
    staging = run_dir / ".bamf-staging"
    if staging.exists() or staging.is_symlink():
        expected_dirs[".bamf-staging"] = set()
    allowed_files = {"bamf-state.json", "events.jsonl", ".bamf-pointer.lock", ".bamf-operator.lock"}
    if {entry.name for entry in run_dir.iterdir()} - (set(expected_dirs) | allowed_files):
        invalid("BAMF_CLONE_GENESIS_ADDITIONAL_RUN_STATE_UNSUPPORTED")
    for directory, names in expected_dirs.items():
        root = run_dir / directory
        if (root.is_symlink() or not root.is_dir() or root.resolve() != root
                or root.stat().st_dev != run_dir.stat().st_dev or root.is_mount()
                or {entry.name for entry in root.iterdir()} != names):
            invalid("BAMF_CLONE_GENESIS_ADDITIONAL_RUN_STATE_UNSUPPORTED")
    bundle = run_dir / "bamf-bundles" / tip.manifest_sha256
    files = {Path(item.identifier).name for item in payload.dependencies
             if item.role == "run-file" and (run_dir / item.identifier).parent == bundle}
    if {entry.name for entry in bundle.iterdir()} != files:
        invalid("BAMF_CLONE_GENESIS_ADDITIONAL_RUN_STATE_UNSUPPORTED")


def _require_host_registry(run_dir: Path, tip, frontier: dict) -> str:
    if ("source_authority_registry" in frontier or "source_authority_registry_sha256" in frontier):
        if frontier.get("source_authority_registry_origin") != HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN:
            invalid("BAMF_CLONE_GENESIS_RUN_LOCAL_TRUST_UNSUPPORTED")
    trusted = resolve_source_authority_registry(run_dir, frontier)
    result = sha(canonical(None)) if trusted is None else trusted.digest
    if result != tip.source_authority_registry_sha256:
        invalid("BAMF_CLONE_GENESIS_SOURCE_AUTHORITY_DRIFT")
    return result


def _require_no_correction_history(run_dir: Path, tip, frontier) -> None:
    if (frontier.get("frontier") not in (None, []) or committed_history(run_dir, tip.manifest_sha256) is not None
            or read_transaction(run_dir, tip.manifest_sha256) is not None):
        invalid("BAMF_CLONE_GENESIS_CORRECTION_HISTORY_UNSUPPORTED")


def _read_exact_sidecar(run_dir: Path, tip, payload: GenesisClonePayloadCensus, filename: str):
    relative = f"bamf-bundles/{tip.manifest_sha256}/{filename}"
    expected = next((item for item in payload.dependencies
                     if item.role == "run-file" and item.identifier == relative), None)
    if expected is None:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    return json.loads(_read_selected_file(run_dir, expected))


def _read_selected_file(run_dir: Path, expected: ClonePayloadDependency) -> bytes:
    path = run_dir / expected.identifier
    before = require_source_file(path, run_dir)
    if before.st_size != expected.bytes:
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
        detail = os.fstat(stream.fileno())
        raw = stream.read(expected.bytes + 1)
    if ((detail.st_dev, detail.st_ino, detail.st_size) != (before.st_dev, before.st_ino, before.st_size)
            or len(raw) != expected.bytes or sha(raw) != expected.sha256):
        invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
    return raw


def qualify_genesis_clone_source_scope(
        run_dir: Path, *, expected_manifest_sha256: str, expected_checkpoint_sha256: str,
        operator_custody, source_plane: DataPlane, max_payload_bytes: int) -> GenesisCloneSourceScope:
    """Require exact genesis-only event evidence and independent same-host C09 trust.

    The source authority registry itself is not exported; the destination must
    independently resolve the exact same protected host-system root. Any
    correction history, extra state or non-genesis terminal event is refused.
    """
    run_dir = Path(run_dir)
    args = {"expected_manifest_sha256": expected_manifest_sha256,
            "expected_checkpoint_sha256": expected_checkpoint_sha256, "operator_custody": operator_custody,
            "source_plane": source_plane, "max_payload_bytes": max_payload_bytes}
    with bind_existing_source_data_plane(source_plane):
        payload = capture_genesis_clone_payload(run_dir, **args)
        tip = payload.authority.tip
        _require_fresh_genesis_layout(run_dir, tip, payload)
        frontier = _read_exact_sidecar(run_dir, tip, payload, "correction-frontier.json")
        registry = _require_host_registry(run_dir, tip, frontier)
        _require_no_correction_history(run_dir, tip, frontier)
        outbox = _read_exact_sidecar(run_dir, tip, payload, "outbox.json")
        if not ordinary_outbox_lineage({"run_id": tip.run_id, "generation": 0}, outbox):
            invalid("BAMF_CLONE_GENESIS_EVENT_LINEAGE_INVALID")
        remaining = max_payload_bytes - payload.payload_bytes
        if remaining <= 0:
            invalid("BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
        event_payload = _Payload(remaining)
        path = run_dir / "events.jsonl"
        event_payload.local(run_dir, path)
        entry = event_payload.entries[("run-file", "events.jsonl")]
        # The native emitter writes precisely these canonical JSONL bytes. A
        # decoded Python equality would hide boolean/numeric or duplicate-key drift.
        expected_journal = b"".join((canonical_event(event) + "\n").encode("utf-8") for event in outbox)
        if _read_selected_file(run_dir, entry) != expected_journal:
            invalid("BAMF_CLONE_GENESIS_ADDITIONAL_RUN_HISTORY_UNSUPPORTED")
        # Current B12/B13 payload and independently trusted registry must remain
        # the exact same before the source-only profile becomes usable by staging.
        if capture_genesis_clone_payload(run_dir, **args) != payload:
            invalid("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT")
        _require_fresh_genesis_layout(run_dir, tip, payload)
        _require_no_correction_history(run_dir, tip, frontier)
        if _require_host_registry(run_dir, tip, frontier) != registry:
            invalid("BAMF_CLONE_GENESIS_SOURCE_AUTHORITY_DRIFT")
        event_payload.require_unchanged()
        return GenesisCloneSourceScope(payload, entry, registry)
