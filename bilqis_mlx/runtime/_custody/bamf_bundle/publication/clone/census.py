"""Run-scoped B13 source census for an independently staged checkpoint clone.

This owner primitive captures the protected current checkpoint chain. It neither
exports model data nor grants destination publication/resume authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bilqis_mlx.data_plane import DataPlane, bind_existing_source_data_plane
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock_covers

from ...records import BAMF_POINTER_SCHEMA, canonical, invalid, sha
from ..accepted_authority_checkpoint import (
    AcceptedAuthorityCheckpoint, _require_incremental_parent,
    require_accepted_authority_checkpoint, read_protected_accepted_authority_tip,
)
from ..genesis_trust import read_clone_genesis_trust
from ..inspection import inspect_accepted_generation
from ..storage import _pointer_read_lock, _read_pointer
from .source_paths import preflight_current_bundle_source, require_source_file


_MAX_CHECKPOINTS = 4096


@dataclass(frozen=True)
class AcceptedAuthorityCloneCensus:
    """Exact source-side evidence; intentionally not an import capability."""

    run_id: str
    checkpoints: tuple[AcceptedAuthorityCheckpoint, ...]
    genesis_trust_sha256: str

    @property
    def tip(self) -> AcceptedAuthorityCheckpoint:
        return self.checkpoints[-1]


def _checkpoint_chain(tip: AcceptedAuthorityCheckpoint, limit: int):
    chain = [tip]
    current = tip
    while current.kind == "INCREMENTAL":
        if len(chain) >= limit:
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
        # Use the same owner relation as B13 protected-tip CAS. The later
        # C05 parent candidate identity belongs to its admitted parent state;
        # it is not necessarily the earlier retained pre-publication identity.
        parent = _require_incremental_parent(current, current.parent_checkpoint_sha256)
        chain.append(parent)
        current = parent
    if current.kind != "GENESIS":
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_HISTORICAL_BOUNDARY_UNSUPPORTED")
    return tuple(reversed(chain))


def _require_tip_identity(run_dir: Path, pointer: dict, tip: AcceptedAuthorityCheckpoint,
                          source_plane: DataPlane) -> None:
    acceptance = run_dir / "bamf-acceptance" / f"{tip.manifest_sha256}.json"
    if (acceptance.parent.is_symlink() or acceptance.parent.resolve() != acceptance.parent
            or acceptance.is_symlink() or not acceptance.is_file()):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_SOURCE_PATH_INVALID")
    require_source_file(acceptance, run_dir)
    preflight_current_bundle_source(run_dir, tip, source_plane)
    inspection = inspect_accepted_generation(run_dir / "bamf-state.json")
    if (inspection.run_id != tip.run_id
            or inspection.run_identity_sha256 != tip.run_identity_sha256
            or inspection.generation != tip.generation
            or inspection.generation_manifest_sha256 != tip.manifest_sha256
            or inspection.acceptance_sha256 != tip.acceptance_sha256
            or inspection.optimizer_step != tip.optimizer_step
            or inspection.candidate_identity_sha256 != tip.candidate_identity_sha256
            or inspection.semantic_release_sha256 != tip.semantic_release_sha256
            or inspection.factory_release_sha256 != tip.factory_release_sha256
            or sha(canonical(pointer)) != tip.pointer_sha256
            or sha(acceptance.read_bytes()) != tip.acceptance_file_sha256):
        invalid("BAMF_ACCEPTED_AUTHORITY_CHECKPOINT_DRIFT")


def capture_current_run_authority(
        run_dir: Path, *, expected_manifest_sha256: str,
        expected_checkpoint_sha256: str, operator_custody,
        source_plane: DataPlane, max_checkpoints: int) -> AcceptedAuthorityCloneCensus:
    """Census only the exact current protected B13 chain under live owner custody.

    Native inspection validates the current bundle and acceptance without model
    hydration (its integrity cache may be updated in the explicitly bound, already
    opened source plane). The census never opens, creates or upgrades a database. Every predecessor is selected by authenticated content identity,
    never by scanning other runs or a caller-provided historical pointer. Audit
    backfill roots require separate historical proof and are refused here.
    """
    run_dir = Path(run_dir)
    if (run_dir.resolve() != run_dir or not run_dir.is_dir()
            or not bamf_operator_lock_covers(operator_custody, run_dir)):
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_OPERATOR_CUSTODY_REQUIRED")
    if type(max_checkpoints) is not int or not 1 <= max_checkpoints <= _MAX_CHECKPOINTS:
        invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
    pointer_path = run_dir / "bamf-state.json"
    with bind_existing_source_data_plane(source_plane), _pointer_read_lock(run_dir):
        require_source_file(pointer_path, run_dir)
        pointer = _read_pointer(pointer_path)
        if (pointer is None or pointer.get("schema") != BAMF_POINTER_SCHEMA
                or pointer.get("manifest_sha256") != expected_manifest_sha256):
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
        tip = require_accepted_authority_checkpoint(pointer["run_id"], expected_manifest_sha256)
        if tip.digest != expected_checkpoint_sha256:
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CURRENT_TIP_REQUIRED")
        if tip.generation + 1 > max_checkpoints:
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_CENSUS_LIMIT")
        _require_tip_identity(run_dir, pointer, tip, source_plane)
        chain = _checkpoint_chain(tip, max_checkpoints)
        trust_sha = sha(read_clone_genesis_trust(chain[0]))
        _require_tip_identity(run_dir, pointer, tip, source_plane)
        if (not bamf_operator_lock_covers(operator_custody, run_dir)
                or _read_pointer(pointer_path) != pointer
                or read_protected_accepted_authority_tip(tip.run_id) != tip
                or sha(read_clone_genesis_trust(chain[0])) != trust_sha):
            invalid("BAMF_ACCEPTED_AUTHORITY_CLONE_SOURCE_CHANGED")
        return AcceptedAuthorityCloneCensus(tip.run_id, chain, trust_sha)
