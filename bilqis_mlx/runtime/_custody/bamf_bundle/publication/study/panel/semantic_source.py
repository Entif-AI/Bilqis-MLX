"""Exact current study feature and Factory source evidence, not accepted execution.

The current numeric study source owner is synthetic-fixture-only until a strict
readonly external source owner exists. External A01 content must also be pinned
by its native repository trust registry and bounded within the explicitly
operator-provided artifact root. No accepted feature context is issued here.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import threading
from weakref import WeakKeyDictionary

from bilqis_mlx.data_plane import bind_existing_source_data_plane
from bilqis_mlx.semantics.domains import contract_digest

from ....feature.checkpoint_artifact import require_checkpoint_feature_commitment
from ....feature.current_authority import _materialize_checkpoint_feature_components
from ....feature.context_validation import validate_materialized_feature_context
from ....feature.historical_custody import load_historical_bamf_bundle
from ....feature.replay_support import feature_source
from ....records import invalid
from ...clone.census import capture_current_run_authority
from ...clone.genesis_scope import _read_selected_file
from ...clone.historical_feature_factory import select_historical_feature_factory
from ...clone.payload import _Payload
from ...clone.source_paths import preflight_bundle_metadata_source, require_source_file
from ...factory_release import _require_initial_factory_release_identity
from ...storage import _pointer_read_lock
from ..contracts import StudySemanticSourceCapability, StudySemanticSourceWitness
from ..source import _live_study_source, require_current_study_source


_ATLAS_MEMBERS = frozenset({"manifest.json", "atlas.json", "concepts.jsonl", "relations.jsonl", "held.jsonl"})


@dataclass(frozen=True)
class _IssuedSemanticSource:
    numerical_capability: object
    permitted_atlas_root: Path
    max_semantic_payload_bytes: int
    witness: StudySemanticSourceWitness
    pid: int
    thread_id: int


_ISSUED = WeakKeyDictionary()
_LOCK = threading.RLock()


def _select_atlas(payload, atlas_root, bundle_id):
    if (atlas_root.resolve() != atlas_root or atlas_root.is_symlink() or not atlas_root.is_dir()):
        invalid("BAMF_STUDY_ATLAS_ARTIFACT_SCOPE_REQUIRED")
    artifact = atlas_root / bundle_id
    if (artifact.resolve() != artifact or artifact.is_symlink() or not artifact.is_dir()
            or artifact.is_mount() or artifact.stat().st_dev != atlas_root.stat().st_dev
            or {path.name for path in artifact.iterdir()} != _ATLAS_MEMBERS):
        invalid("BAMF_STUDY_ATLAS_ARTIFACT_SCOPE_REQUIRED")
    manifest = artifact / "manifest.json"
    payload.file("atlas-file", "manifest.json", manifest, artifact, expected=bundle_id)
    dependency = payload.entries[("atlas-file", "manifest.json")]
    try:
        record = json.loads(_read_selected_file(artifact, dependency))
        descriptors = record["files"]
        if set(descriptors) != _ATLAS_MEMBERS - {"manifest.json"}:
            invalid("BAMF_STUDY_ATLAS_ARTIFACT_SCOPE_REQUIRED")
        for name, item in sorted(descriptors.items()):
            path = artifact / name
            info = require_source_file(path, artifact)
            if info.st_size != item["bytes"]:
                invalid("BAMF_STUDY_ATLAS_ARTIFACT_SCOPE_REQUIRED")
            payload.file("atlas-file", name, path, artifact, expected=item["sha256"])
    except (KeyError, TypeError, ValueError):
        invalid("BAMF_STUDY_ATLAS_ARTIFACT_SCOPE_REQUIRED")
    return artifact


def _capture(numerical_capability, atlas_root, maximum):
    witness = require_current_study_source(numerical_capability)
    issue = _live_study_source(numerical_capability)
    payload = _Payload(maximum)
    run_dir = issue.run_dir
    args = {"expected_manifest_sha256": witness.manifest_sha256,
            "expected_checkpoint_sha256": witness.checkpoint_sha256,
            "operator_custody": issue.operator_custody, "source_plane": issue.source_plane,
            "max_checkpoints": issue.max_checkpoints}
    with bind_existing_source_data_plane(issue.source_plane), _pointer_read_lock(run_dir):
        authority = capture_current_run_authority(run_dir, **args)
        checkpoint = authority.tip
        preflight_bundle_metadata_source(run_dir, checkpoint)
        historical = load_historical_bamf_bundle(
            run_dir / "bamf-bundles" / checkpoint.manifest_sha256,
            expected_manifest_sha256=checkpoint.manifest_sha256)
        select_historical_feature_factory(payload, run_dir, checkpoint, historical)
        commitment, feature_path = require_checkpoint_feature_commitment(run_dir, checkpoint)
        compiler = historical.records["compiler_features"]
        artifact = _select_atlas(payload, atlas_root, feature_source(compiler)["atlas_bundle_id"])
        selection, snapshot, schema, features = _materialize_checkpoint_feature_components(
            run_id=historical.run_id, generation=historical.generation,
            parent_manifest_sha256=historical.parent_manifest_sha256,
            provenance=historical.provenance, extents=historical.extents, compiler=compiler,
            implementation_sha256=historical.manifest["implementation_sha256"],
            artifact_path=str(artifact), feature_artifact_path=feature_path, commitment=commitment, fresh_atlas=True)
        validate_materialized_feature_context(selection, snapshot, schema, features)
        release = _require_initial_factory_release_identity(run_dir, checkpoint.factory_release_sha256)
        if (capture_current_run_authority(run_dir, **args) != authority
                or require_current_study_source(numerical_capability) != witness
                or release.release_sha256 != witness.factory_release_sha256):
            invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
        payload.require_unchanged()
        selected = tuple(payload.entries[key] for key in sorted(payload.entries))
        return StudySemanticSourceWitness(
            witness, selection.identity, snapshot.active_set_sha256, features.digest,
            contract_digest(schema), release.release_sha256, release.semantic_catalog_sha256,
            release.execution_plan.digest(), tuple(item for item in selected if item.role == "run-file"),
            tuple(item for item in selected if item.role == "atlas-file"))


@contextmanager
def qualify_existing_study_semantic_source(
        numerical_capability, *, permitted_atlas_root: Path, max_semantic_payload_bytes: int):
    """Issue study-only evidence for exact B13 feature/Factory and pinned A01.

    The operator owns permission to the explicitly named canonical Atlas root.
    No source adapters, model execution, accepted context or study launch are
    admitted by this semantic census. Synthetic fixture scope remains mandatory.
    """
    root = Path(permitted_atlas_root)
    witness = _capture(numerical_capability, root, max_semantic_payload_bytes)
    capability = object.__new__(StudySemanticSourceCapability)
    issue = _IssuedSemanticSource(numerical_capability, root, max_semantic_payload_bytes,
                                  witness, os.getpid(), threading.get_ident())
    with _LOCK:
        _ISSUED[capability] = issue
    try:
        yield witness, capability
        require_current_study_semantic_source(capability)
    finally:
        with _LOCK:
            _ISSUED.pop(capability, None)


def _live_semantic_source(capability) -> _IssuedSemanticSource:
    """Resolve internal live owner identity without exposing native source handles."""
    if type(capability) is not StudySemanticSourceCapability:
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_CAPABILITY_REQUIRED")
    with _LOCK:
        issue = _ISSUED.get(capability)
    if issue is None or issue.pid != os.getpid() or issue.thread_id != threading.get_ident():
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_CAPABILITY_REQUIRED")
    return issue


def require_current_study_semantic_source(capability) -> StudySemanticSourceWitness:
    """Revalidate exact live semantic source scope, not a digest or accepted context."""
    issue = _live_semantic_source(capability)
    witness = _capture(issue.numerical_capability, issue.permitted_atlas_root, issue.max_semantic_payload_bytes)
    if witness != issue.witness:
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_DRIFT")
    return witness
