"""B13-authenticated checkpoint replay for native championship adjudication."""
from __future__ import annotations

from dataclasses import fields
import hashlib
import json
from pathlib import Path

from bilqis_mlx.data_plane import DataPlaneError, SHA256_HEX_LENGTH, data_plane
from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.learning._atlas_candidate.identity_binding import (
    candidate_identity_for_canonical_consumer,
)
from bilqis_mlx.learning.capability_championship import ReplayBinding
from bilqis_mlx.learning.champions import Checkpoint
from bilqis_mlx.runtime.bamf_bundle import BamfBundleCandidate
from bilqis_mlx.runtime.bamf_bundle.codec import load_bamf_bundle
from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)
from bilqis_mlx.runtime.checkpoint_outbox import ordinary_outbox_lineage
from bilqis_mlx.runtime.capability_retention import Assessment
from bilqis_mlx.runtime.factory_complete_solver import factory_complete_solver
from bilqis_mlx.runtime.retention.championship_evidence import (
    capability_championship_instruments,
)


GENERATION_LOCATOR_ARITY = 2


def _invalid(reason):
    ErrorBus.raise_(SCHOOL.BAMF_CAPABILITY_EVIDENCE.INVALID, reason=reason)


def _native_checkpoint(candidate: BamfBundleCandidate) -> Checkpoint:
    return Checkpoint(
        candidate_identity_for_canonical_consumer(candidate.retained_state),
        f"bamf-generations/{candidate.generation}",
        candidate.retained_state.optimizer_step,
        True,
    )


def _as_candidate(student) -> BamfBundleCandidate:
    """Adapt an ancestry-proven immutable generation for source replay only."""
    return BamfBundleCandidate(**{
        field.name: getattr(student, field.name)
        for field in fields(BamfBundleCandidate)
    })


def _read_missing_checkpoint_sidecar(bundle, sidecars, name, plane):
    prefix = f"BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_{name.upper()}"
    binding = sidecars.get(name) if isinstance(sidecars, dict) else None
    if (not isinstance(binding, dict)
            or set(binding) != {"filename", "sha256", "object_sha256"}
            or not isinstance(binding.get("filename"), str)
            or Path(binding["filename"]).name != binding["filename"]):
        _invalid(prefix + "_BINDING_INVALID")
    path = bundle / binding["filename"]
    if path.is_symlink() or not path.is_file():
        _invalid(prefix + "_MISSING")
    raw = path.read_bytes()
    if (hashlib.sha256(raw).hexdigest() != binding.get("sha256")
            or binding.get("sha256") != binding.get("object_sha256")
            or plane.get_object(binding["object_sha256"]) != raw):
        _invalid(prefix + "_DRIFT")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        _invalid(prefix + "_INVALID")
    return value


def _verify_missing_checkpoint_acceptance(
        bundle, manifest, parent, checkpoint, generation, parent_digest, plane):
    outbox = _read_missing_checkpoint_sidecar(
        bundle, manifest.get("sidecars"), "outbox", plane)
    if not ordinary_outbox_lineage(
            {"run_id": parent.run_id, "generation": generation}, outbox):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_OUTBOX_LINEAGE_DRIFT")
    accepted = [event for event in outbox
                if isinstance(event.get("event"), str)
                and event["event"].endswith("_ACCEPTED")
                and event.get("accepted_manifest_sha256") == parent_digest
                and type(event.get("parent_generation")) is int
                and event.get("parent_generation") == generation - 1
                and type(event.get("optimizer_step")) is int
                and event.get("optimizer_step") == checkpoint.optimizer_step
                and isinstance(event.get("how_outcome"), dict)
                and isinstance(event["how_outcome"].get("decision"), dict)
                and event["how_outcome"]["decision"].get("candidate_generation")
                == checkpoint.sha256]
    if len(accepted) != 1:
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_ACCEPTANCE_UNAUTHENTICATED")


def _verify_missing_checkpoint_school_identity(bundle, manifest, parent, plane):
    if (manifest.get("topology") != parent.topology.to_record()
            or manifest.get("extents") != parent.extents.to_record()):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_GEOMETRY_DRIFT")
    features = _read_missing_checkpoint_sidecar(
        bundle, manifest.get("sidecars"), "compiler_features", plane)
    parent_features = dict(parent.compiler_features)
    factory_fields = (
        "factory_release_sha256", "factory_semantic_catalog_sha256",
        "factory_semantic_graph_sha256",
    )
    if (not isinstance(features, dict)
            or features.get("schema") != "bilqis.mlx.bamf-compiler-features/v1"
            or any(not isinstance(features.get(key), str)
            or len(features[key]) != SHA256_HEX_LENGTH
                   or any(char not in "0123456789abcdef" for char in features[key])
                   or features[key] != parent_features.get(key)
                   for key in factory_fields)):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_SCHOOL_IDENTITY_DRIFT")
    semantic_abi = _read_missing_checkpoint_sidecar(
        bundle, manifest.get("sidecars"), "semantic_abi", plane)
    if (not isinstance(semantic_abi, dict)
            or semantic_abi != dict(parent.semantic_abi)):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_SEMANTIC_ABI_DRIFT")
    return features["factory_semantic_graph_sha256"]


def _missing_optional_checkpoint(
        run_dir, parent, checkpoint, generation, manifest_sha256, plane, error):
    prefix = f"{DataPlaneError.OBJECT_MISSING.value}:"
    message = str(error)
    if not message.startswith(prefix):
        return None
    tensor_digest = message[len(prefix):]
    if (len(tensor_digest) != SHA256_HEX_LENGTH
            or any(char not in "0123456789abcdef" for char in tensor_digest)):
        return None

    bundle = Path(run_dir) / "bamf-bundles" / manifest_sha256
    manifest_path = bundle / "manifest.json"
    if (Path(run_dir).is_symlink() or bundle.parent.is_symlink()
            or bundle.is_symlink() or manifest_path.is_symlink()
            or not manifest_path.is_file()):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_MANIFEST_UNAUTHENTICATED")
    raw = manifest_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        _invalid("BAMF_CHAMPIONSHIP_MISSING_MANIFEST_DRIFT")
    try:
        manifest = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_MANIFEST_INVALID")
    if not isinstance(manifest, dict):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_MANIFEST_INVALID")
    tensors = manifest.get("tensors")
    optimizer = manifest.get("optimizer")
    parent_digest = manifest.get("parent_manifest_sha256")
    if (manifest.get("run_id") != parent.run_id
            or type(manifest.get("generation")) is not int
            or manifest.get("generation") != generation
            or not isinstance(optimizer, dict)
            or type(optimizer.get("step")) is not int
            or optimizer.get("step") != checkpoint.optimizer_step
            or not isinstance(tensors, dict)
            or tensors.get("object_sha256") != tensor_digest
            or tensors.get("sha256") != tensor_digest
            or type(tensors.get("optimizer_step")) is not int
            or tensors.get("optimizer_step") != checkpoint.optimizer_step
            or not isinstance(parent_digest, str)
            or len(parent_digest) != SHA256_HEX_LENGTH
            or any(char not in "0123456789abcdef" for char in parent_digest)):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_BINDING_DRIFT")
    tensor_path = plane.file_object_destination(tensor_digest)
    object_root, shard = tensor_path.parent.parent, tensor_path.parent
    if (object_root.is_symlink() or not object_root.is_dir()
            or shard.is_symlink() or (shard.exists() and not shard.is_dir())):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_ABSENCE_UNVERIFIABLE")
    try:
        tensor_path.lstat()
    except FileNotFoundError:
        pass
    except OSError:
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_ABSENCE_UNVERIFIABLE")
    else:
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_AVAILABILITY_CHANGED")
    try:
        parent_manifest = json.loads(plane.get_node(parent_digest))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_PARENT_DRIFT")
    if (not isinstance(parent_manifest, dict)
            or parent_manifest.get("run_id") != parent.run_id
            or type(parent_manifest.get("generation")) is not int
            or parent_manifest.get("generation") != generation - 1):
        _invalid("BAMF_CHAMPIONSHIP_MISSING_CHECKPOINT_PARENT_DRIFT")

    _verify_missing_checkpoint_acceptance(
        bundle, manifest, parent, checkpoint, generation, parent_digest, plane)
    source_graph_sha256 = _verify_missing_checkpoint_school_identity(
        bundle, manifest, parent, plane)
    return OptionalChampionshipCheckpointUnavailable(
        checkpoint_sha256=checkpoint.sha256,
        generation_locator=checkpoint.filename,
        optimizer_step=checkpoint.optimizer_step,
        tensor_object_sha256=tensor_digest,
        accepted_manifest_sha256=manifest_sha256,
        factory_semantic_graph_sha256=source_graph_sha256,
        reason=DataPlaneError.OBJECT_MISSING.value,
    )


def _accepted_ancestor(run_dir, parent, cache, checkpoint):
    parts = checkpoint.filename.split("/")
    if (len(parts) != GENERATION_LOCATOR_ARITY
            or parts[0] != "bamf-generations" or not parts[1].isdigit()
            or str(int(parts[1])) != parts[1]):
        _invalid("BAMF_CHAMPIONSHIP_NATIVE_CHECKPOINT_LOCATOR_INVALID")
    target_generation = int(parts[1])
    if target_generation > parent.generation:
        _invalid("BAMF_CHAMPIONSHIP_CHECKPOINT_NOT_ACCEPTED_ANCESTOR")
    current = parent
    manifest_sha256 = cache.accepted_manifest_sha256
    if target_generation < parent.generation:
        # The authenticated current parent anchors immutable CAS manifest links.
        # Intermediate checkpoints need not retain executable tensor custody.
        generation = parent.generation
        manifest_sha256 = parent.parent_manifest_sha256
        plane = data_plane()
        while generation > target_generation:
            if manifest_sha256 is None:
                _invalid("BAMF_CHAMPIONSHIP_ACCEPTED_ANCESTRY_INCOMPLETE")
            try:
                prior = json.loads(plane.get_node(manifest_sha256))
            except (ValueError, TypeError):
                _invalid("BAMF_CHAMPIONSHIP_ACCEPTED_ANCESTRY_DRIFT")
            generation -= 1
            if (not isinstance(prior, dict) or prior.get("run_id") != parent.run_id
                    or prior.get("generation") != generation):
                _invalid("BAMF_CHAMPIONSHIP_ACCEPTED_ANCESTRY_DRIFT")
            if generation > target_generation:
                manifest_sha256 = prior.get("parent_manifest_sha256")
        try:
            current = load_bamf_bundle(
                Path(run_dir) / "bamf-bundles" / manifest_sha256,
                expected_manifest_sha256=manifest_sha256,
                preserve_missing_tensor_error=True)
        except ValueError as exc:
            unavailable = _missing_optional_checkpoint(
                run_dir, parent, checkpoint, target_generation,
                manifest_sha256, plane, exc)
            if unavailable is not None:
                raise unavailable from None
            raise
        if current.run_id != parent.run_id:
            _invalid("BAMF_CHAMPIONSHIP_ACCEPTED_ANCESTRY_DRIFT")
    if (current.generation != target_generation
            or candidate_identity_for_canonical_consumer(current.retained_state)
            != checkpoint.sha256
            or current.retained_state.optimizer_step != checkpoint.optimizer_step):
        _invalid("BAMF_CHAMPIONSHIP_CHECKPOINT_IDENTITY_DRIFT")
    return current, manifest_sha256


def _solver_binding(
        source_context, artifact_path, run_dir, release, parent, cache,
        candidate, cohort, checkpoint_origin_group, *,
        expected_checkpoint=None, expected_generation=None, solver_contracts=None):
    if len(cohort.capability_groups) != 1:
        _invalid("BAMF_CHAMPIONSHIP_CAPABILITY_PANEL_REQUIRED")
    capability = cohort.capability_groups[0][0]
    instruments, _contract = capability_championship_instruments(
        source_context, candidate, artifact_path, cache, capability)
    if tuple(item.case for item in instruments) != cohort.cases:
        _invalid("BAMF_CHAMPIONSHIP_CAPABILITY_PANEL_DRIFT")
    solver, generation = factory_complete_solver(
        source_context, candidate, artifact_path, instruments)
    checkpoint = _native_checkpoint(candidate)
    if ((expected_checkpoint is not None and checkpoint != expected_checkpoint)
            or (expected_generation is not None and generation != expected_generation)):
        _invalid("BAMF_CHAMPIONSHIP_REPLAY_IDENTITY_DRIFT")
    contracts = tuple(sorted(set(solver_contracts or ())))
    if not contracts:
        _invalid("BAMF_CHAMPIONSHIP_SOLVER_CONTRACTS_REQUIRED")

    def verify_generation(requested_generation, requested_checkpoint):
        return requested_generation == generation and requested_checkpoint == checkpoint

    return ReplayBinding(
        solver, generation, checkpoint, checkpoint_origin_group,
        contracts, verify_generation,
    )


def _current_binding(
        source_context, artifact_path, run_dir, release, parent, cache,
        successor, cohort, assessment, checkpoint_origin_group):
    if type(assessment) is not Assessment or assessment.cohort != cohort:
        _invalid("BAMF_CHAMPIONSHIP_ACCEPTED_ASSESSMENT_REQUIRED")
    return _solver_binding(
        source_context, artifact_path, run_dir, release, parent, cache,
        successor, cohort, checkpoint_origin_group,
        expected_generation=assessment.generation_digest,
        solver_contracts=tuple(sorted(set(assessment.solver_contracts))),
    )


def _incumbent_binding(
        source_context, artifact_path, run_dir, release, parent, cache,
        cohort, role):
    pointer = Checkpoint(**role["checkpoint"])
    student, _ = _accepted_ancestor(run_dir, parent, cache, pointer)
    provenance = role.get("complete_solver_provenance")
    if (not isinstance(provenance, dict)
            or provenance.get("weight_sha256") != pointer.sha256
            or not isinstance(provenance.get("generation_digest"), str)
            or not isinstance(provenance.get("solver_contracts"), (tuple, list))):
        _invalid("BAMF_CHAMPIONSHIP_ROLE_REPLAY_PROVENANCE_INVALID")
    origin = role.get("checkpoint_origin_group")
    if not isinstance(origin, str) or not origin:
        _invalid("BAMF_CHAMPIONSHIP_ROLE_ORIGIN_PROVENANCE_INVALID")
    return _solver_binding(
        source_context, artifact_path, run_dir, release, parent, cache,
        _as_candidate(student), cohort, origin,
        expected_checkpoint=pointer,
        expected_generation=provenance["generation_digest"],
        solver_contracts=tuple(provenance["solver_contracts"]),
    )


__all__ = ("_accepted_ancestor", "_current_binding", "_incumbent_binding")
