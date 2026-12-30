"""B13 metadata projection for an Atlas proposal, not an execution authority."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from bilqis_mlx._data_plane.inspection.quiescent import QuiescentDataPlaneReader
from bilqis_mlx.runtime.atlas_revalidation import SourceAuthorityRegistry

from ...codec import _read_sidecar
from ...records import BAMF_POINTER_SCHEMA, BamfGenerationManifest, canonical, invalid, sha
from ...run_identity import BamfRunIdentity
from ...source_authority_custody import resolve_source_authority_registry
from ..accepted_authority_checkpoint import (
    AcceptedAuthorityCheckpoint, _read_protected_tip, _load_checkpoint,
)
from ..storage import ACCEPTANCE_DIR, _pointer_read_lock, _read_pointer


_MAX_METADATA_BYTES = 64 * 1024 ** 2


@dataclass(frozen=True)
class EnrollmentProposalMetadata:
    """Authenticated read-only names, not a hydrated or executable student."""

    birth: BamfRunIdentity
    checkpoint: AcceptedAuthorityCheckpoint
    registry: SourceAuthorityRegistry


def _raw(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        invalid('BAMF_ENROLLMENT_PROPOSAL_CUSTODY_INVALID')
    with path.open('rb') as stream:
        value = stream.read(_MAX_METADATA_BYTES + 1)
    if len(value) > _MAX_METADATA_BYTES:
        invalid('BAMF_ENROLLMENT_PROPOSAL_METADATA_LIMIT')
    return value


def _bound_manifest(run_dir, pointer, tip, reader):
    root = run_dir / 'bamf-bundles'
    bundle = run_dir / pointer['bundle']
    if (root.is_symlink() or bundle.is_symlink() or not bundle.is_dir()
            or bundle.parent != root):
        invalid('BAMF_ENROLLMENT_PROPOSAL_CUSTODY_INVALID')
    raw = _raw(bundle / 'manifest.json')
    if sha(raw) != tip.manifest_sha256 or reader.get_node(tip.manifest_sha256) != raw:
        invalid('BAMF_ENROLLMENT_PROPOSAL_MANIFEST_DRIFT')
    manifest = BamfGenerationManifest.from_record(json.loads(raw)).to_record()
    if (manifest['run_id'] != tip.run_id or manifest['generation'] != tip.generation
            or manifest['parent_manifest_sha256'] != pointer['parent_manifest_sha256']
            or manifest['optimizer']['step'] != tip.optimizer_step
            or manifest['provenance']['release_digest'] != tip.semantic_release_sha256):
        invalid('BAMF_ENROLLMENT_PROPOSAL_MANIFEST_DRIFT')
    return bundle, manifest


def _acceptance(run_dir, pointer, tip):
    directory = run_dir / ACCEPTANCE_DIR
    if directory.is_symlink() or not directory.is_dir():
        invalid('BAMF_ENROLLMENT_PROPOSAL_CUSTODY_INVALID')
    raw = _raw(directory / (tip.manifest_sha256 + '.json'))
    if sha(raw) != tip.acceptance_file_sha256:
        invalid('BAMF_ENROLLMENT_PROPOSAL_ACCEPTANCE_DRIFT')
    record = json.loads(raw)
    if (not isinstance(record, dict) or record.get('binding_sha256') != pointer['acceptance_sha256']
            or sha(canonical({k: v for k, v in record.items() if k != 'binding_sha256'})) != tip.acceptance_sha256
            or record.get('run_id') != tip.run_id or record.get('generation') != tip.generation
            or record.get('candidate_identity_sha256') != tip.candidate_identity_sha256):
        invalid('BAMF_ENROLLMENT_PROPOSAL_ACCEPTANCE_DRIFT')


def _proposal_tip(run_id: str, reader: QuiescentDataPlaneReader):
    """Explicit non-authoritative inspection; ordinary B13 tip API stays unchanged."""
    return _read_protected_tip(run_id, reader, lambda digest: _load_checkpoint(digest, reader))


def _read_proposal_metadata(run_dir: Path, reader):
    pointer_path = run_dir / 'bamf-state.json'
    pointer = _read_pointer(pointer_path)
    if pointer is None or pointer['schema'] != BAMF_POINTER_SCHEMA:
        invalid('BAMF_ENROLLMENT_PROPOSAL_ACCEPTED_POINTER_REQUIRED')
    tip = _proposal_tip(pointer['run_id'], reader)
    if (tip is None or tip.generation != pointer['generation']
            or tip.manifest_sha256 != pointer['manifest_sha256']
            or tip.acceptance_sha256 != pointer['acceptance_sha256']
            or tip.pointer_sha256 != sha(canonical(pointer))):
        invalid('BAMF_ENROLLMENT_PROPOSAL_ACCEPTED_TIP_DRIFT')
    bundle, manifest = _bound_manifest(run_dir, pointer, tip, reader)
    _acceptance(run_dir, pointer, tip)
    birth = BamfRunIdentity.from_record(_read_sidecar(
        bundle, manifest['sidecars'].get('run_identity'), reader=reader,
        max_bytes=_MAX_METADATA_BYTES))
    correction = _read_sidecar(bundle, manifest['sidecars']['correction_frontier'],
                               reader=reader, max_bytes=_MAX_METADATA_BYTES)
    registry = resolve_source_authority_registry(run_dir, correction, read_only=True)
    if (birth.digest != tip.run_identity_sha256 or birth.run_id != tip.run_id
            or birth.initial_release_digest != tip.semantic_release_sha256
            or registry is None or registry.digest != tip.source_authority_registry_sha256):
        invalid('BAMF_ENROLLMENT_PROPOSAL_SOURCE_AUTHORITY_DRIFT')
    if (_read_pointer(pointer_path) != pointer
            or _proposal_tip(pointer['run_id'], reader) != tip):
        invalid('BAMF_ENROLLMENT_PROPOSAL_ACCEPTED_TIP_DRIFT')
    reader.assert_current()
    return EnrollmentProposalMetadata(birth, tip, registry)


def read_enrollment_proposal_metadata(run_dir: Path, reader) -> EnrollmentProposalMetadata:
    """Use an existing shared pointer lock; never reconstruct, migrate or hydrate."""
    if type(reader) is not QuiescentDataPlaneReader:
        invalid('BAMF_ENROLLMENT_PROPOSAL_READ_ONLY_READER_REQUIRED')
    root = Path(run_dir).absolute()
    if root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root:
        invalid('BAMF_ENROLLMENT_PROPOSAL_CUSTODY_INVALID')
    with _pointer_read_lock(root):
        return _read_proposal_metadata(root, reader)
