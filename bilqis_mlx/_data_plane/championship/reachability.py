"""Authenticated file-object roots owned by active native championships."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..contracts import DataPlaneError, _error

_CHAMPIONSHIP_IDENTITY_SCHEMA = "bilqis.bamf.capability-championship-epoch/v1"
_CHAMPIONSHIP_IDENTITY_FIELDS = frozenset({
    "factory_release_sha256", "semantic_catalog_sha256", "curriculum_sha256",
    "capability_groups_sha256", "fixed_cohort_sha256", "rubric_sha256",
    "scope_sha256", "source_sha256", "policy_sha256", "topology_sha256",
    "extents_sha256", "semantic_abi_sha256",
})
_CHAMPIONSHIP_QUALIFICATION_DENOMINATOR = 10
_CHAMPIONSHIP_QUALIFICATION_NUMERATOR = 9


def _valid_digest(value) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(char in "0123456789abcdef" for char in value))


def _generation_locator(generation: int) -> str:
    return f"bamf-generations/{generation}"


def sidecar_raw(manifest: dict, path: Path, name: str, digest: str) -> bytes:
    sidecars = manifest.get("sidecars")
    binding = sidecars.get(name) if isinstance(sidecars, dict) else None
    if (not isinstance(binding, dict)
            or set(binding) != {"filename", "sha256", "object_sha256"}
            or not isinstance(binding.get("filename"), str)
            or not _valid_digest(binding.get("sha256"))
            or not _valid_digest(binding.get("object_sha256"))
            or binding["sha256"] != binding["object_sha256"]):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    filename = binding["filename"]
    if Path(filename).name != filename:
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_PATH_INVALID, digest))
    sidecar = path.parent / filename
    if not sidecar.is_file() or sidecar.is_symlink():
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_MISSING, digest))
    raw = sidecar.read_bytes()
    expected_digest = binding["sha256"]
    if hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    return raw


def sidecar_json(manifest: dict, path: Path, name: str, digest: str):
    raw = sidecar_raw(manifest, path, name, digest)
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest)) from None


def _fingerprint(value) -> str:
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _record_digest(record, digest: str) -> str:
    if not isinstance(record, dict) or not _valid_digest(record.get("digest")):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
    payload = {key: value for key, value in record.items() if key != "digest"}
    if _fingerprint(payload) != record["digest"]:
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, digest))
    return record["digest"]


def _validate_school_identity(identity, manifest, features, semantic_abi, digest):
    if (not isinstance(identity, dict)
            or set(identity) != {"schema", *_CHAMPIONSHIP_IDENTITY_FIELDS}
            or identity.get("schema") != _CHAMPIONSHIP_IDENTITY_SCHEMA
            or any(not _valid_digest(identity.get(key))
                   for key in _CHAMPIONSHIP_IDENTITY_FIELDS)):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    topology_sha256 = _record_digest(manifest.get("topology"), digest)
    extents_sha256 = _record_digest(manifest.get("extents"), digest)
    if (identity["topology_sha256"] != topology_sha256
            or identity["extents_sha256"] != extents_sha256
            or identity["factory_release_sha256"] != features.get("factory_release_sha256")
            or identity["semantic_catalog_sha256"]
               != features.get("factory_semantic_catalog_sha256")
            or identity["semantic_abi_sha256"] != _fingerprint(semantic_abi)):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))


def _ordinary_outbox_lineage(run_id: str, generation: int, outbox) -> bool:
    if not isinstance(outbox, list) or not outbox:
        return False
    return all(
        isinstance(event, dict)
        and isinstance(event.get("event_id"), str)
        and event["event_id"] == _fingerprint([
            "school-generation-event/v1", run_id, generation, index,
            {key: value for key, value in event.items() if key != "event_id"},
        ])
        for index, event in enumerate(outbox)
    )


def _active_roles(manifest: dict, path: Path, digest: str):
    sidecars = manifest.get("sidecars")
    if not isinstance(sidecars, dict) or "championship_state" not in sidecars:
        return None
    state = sidecar_json(manifest, path, "championship_state", digest)
    if (not isinstance(state, dict)
            or state.get("schema") not in {
                "bilqis.bamf.capability-championship-state/v1",
                "bilqis.bamf.capability-championship-state/v2",
            }
            or not isinstance(state.get("identity"), dict)
            or not isinstance(state.get("settled_matchups"), dict)
            or not isinstance(state.get("active_roles"), dict)):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    run_id = manifest.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_INVALID, digest))
    return run_id, state["active_roles"], state["identity"]


def _role_checkpoint(role: dict, capability: str, digest: str):
    if (not isinstance(capability, str) or not capability
            or not isinstance(role, dict) or role.get("capability") != capability
            or not isinstance(role.get("capability_group"), str)
            or not role["capability_group"]
            or not isinstance(role.get("checkpoint_origin_group"), str)
            or not role["checkpoint_origin_group"]):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    checkpoint = role.get("checkpoint")
    if (not isinstance(checkpoint, dict)
            or set(checkpoint) != {
                "sha256", "filename", "optimizer_step", "model_and_native_adamw"}):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    locator = checkpoint.get("filename")
    if not isinstance(locator, str) or locator.count("/") != 1:
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    suffix = locator.rsplit("/", 1)[-1]
    if (not locator.startswith("bamf-generations/") or not suffix.isdigit()
            or str(int(suffix)) != suffix):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    generation = int(suffix)
    checkpoint_sha = checkpoint.get("sha256")
    optimizer_step = checkpoint.get("optimizer_step")
    if (not _valid_digest(checkpoint_sha) or type(optimizer_step) is not int
            or optimizer_step < 0 or checkpoint.get("model_and_native_adamw") is not True):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    return generation, checkpoint_sha, optimizer_step


def _validate_role_qualification(role: dict, checkpoint_sha: str, digest: str) -> None:
    correct = role.get("championship_qualification_correct")
    total = role.get("championship_qualification_total")
    if correct is None and total is None:
        correct, total = role.get("correct"), role.get("total")
    provenance = role.get("complete_solver_provenance")
    contracts = provenance.get("solver_contracts") if isinstance(provenance, dict) else None
    source_digests_valid = all(
        _valid_digest(role.get(key))
        for key in ("source_graph_sha256", "source_oracle_sha256"))
    if (type(correct) is not int or type(total) is not int or total < 1
            or not 0 <= correct <= total
            or _CHAMPIONSHIP_QUALIFICATION_DENOMINATOR * correct
               <= _CHAMPIONSHIP_QUALIFICATION_NUMERATOR * total
            or not source_digests_valid
            or not isinstance(provenance, dict)
            or provenance.get("weight_sha256") != checkpoint_sha
            or not _valid_digest(provenance.get("generation_digest"))
            or not isinstance(contracts, (list, tuple)) or not contracts
            or any(not _valid_digest(value) for value in contracts)
            or len(set(contracts)) != len(contracts)):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))


def _generation_tensor_binding(
        manifests_by_generation, run_id: str, generation: int,
        optimizer_step: int):
    target = manifests_by_generation.get(generation)
    if target is None:
        raise ValueError(_error(
            DataPlaneError.BAMF_MANIFEST_MISSING, _generation_locator(generation)))
    target_manifest, target_path, target_digest = target
    if (target_manifest.get("run_id") != run_id
            or target_manifest.get("generation") != generation):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, target_digest))
    parent_digest = target_manifest.get("parent_manifest_sha256")
    if generation == 0:
        if parent_digest is not None:
            raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, target_digest))
    else:
        parent = manifests_by_generation.get(generation - 1)
        parent_manifest_digest = None if parent is None else parent[-1]
        if parent is None or parent_digest != parent_manifest_digest:
            raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, target_digest))

    optimizer = target_manifest.get("optimizer")
    tensors = target_manifest.get("tensors")
    if (not isinstance(optimizer, dict)
            or type(optimizer.get("step")) is not int
            or optimizer.get("step") != optimizer_step
            or not isinstance(tensors, dict)
            or type(tensors.get("optimizer_step")) is not int
            or tensors.get("optimizer_step") != optimizer_step
            or not _valid_digest(tensors.get("sha256"))
            or not _valid_digest(tensors.get("object_sha256"))
            or tensors.get("object_sha256") != tensors.get("sha256")
            or not isinstance(tensors.get("filename"), str)
            or Path(tensors["filename"]).name != tensors["filename"]):
        raise ValueError(_error(DataPlaneError.BAMF_MANIFEST_DRIFT, target_digest))
    features = sidecar_json(target_manifest, target_path, "compiler_features", target_digest)
    source_graph = (features.get("factory_semantic_graph_sha256")
                    if isinstance(features, dict) else None)
    if (not _valid_digest(source_graph)
            or not _valid_digest(features.get("factory_release_sha256"))
            or not _valid_digest(features.get("factory_semantic_catalog_sha256"))):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, target_digest))
    return (target_manifest, target_path, target_digest, parent_digest,
            tensors["object_sha256"], source_graph, features)


def _verify_generation_acceptance(
        target_manifest: dict, target_path: Path, target_digest: str,
        run_id: str, generation: int, parent_digest: str | None,
        optimizer_step: int, checkpoint_sha: str) -> None:
    outbox = sidecar_json(target_manifest, target_path, "outbox", target_digest)
    if not _ordinary_outbox_lineage(run_id, generation, outbox):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, target_digest))
    accepted = [event for event in outbox
                if isinstance(event.get("event"), str)
                and event["event"].endswith("_ACCEPTED")
                and event.get("accepted_manifest_sha256") == parent_digest
                and type(event.get("parent_generation")) is int
                and event.get("parent_generation") == generation - 1
                and type(event.get("optimizer_step")) is int
                and event.get("optimizer_step") == optimizer_step]
    if (len(accepted) != 1
            or not isinstance(accepted[0].get("how_outcome"), dict)
            or not isinstance(accepted[0]["how_outcome"].get("decision"), dict)
            or accepted[0]["how_outcome"]["decision"].get("candidate_generation")
               != checkpoint_sha):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, target_digest))


def championship_role_refs(
        manifest: dict, path: Path, digest: str,
        manifests_by_generation: dict[int, tuple[dict, Path, str]],
        file_ids: set[str], tiers: dict[str, int]) -> set[str]:
    """Resolve only live, qualified native roles to their exact tensor CAS object."""
    authority = _active_roles(manifest, path, digest)
    if authority is None:
        return set()
    run_id, roles, identity = authority
    if not roles:
        return set()
    reachable: set[str] = set()
    current_features = sidecar_json(manifest, path, "compiler_features", digest)
    current_semantic_abi = sidecar_json(manifest, path, "semantic_abi", digest)
    current_graph = (current_features.get("factory_semantic_graph_sha256")
                     if isinstance(current_features, dict) else None)
    if (not _valid_digest(current_graph)
            or not _valid_digest(current_features.get("factory_release_sha256"))
            or not _valid_digest(current_features.get("factory_semantic_catalog_sha256"))
            or not isinstance(current_semantic_abi, dict)):
        raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, digest))
    _validate_school_identity(
        identity, manifest, current_features, current_semantic_abi, digest)
    for capability, role in roles.items():
        binding = _role_checkpoint(role, capability, digest)
        if binding is None:
            continue
        generation, checkpoint_sha, optimizer_step = binding
        _validate_role_qualification(role, checkpoint_sha, digest)
        target = _generation_tensor_binding(
            manifests_by_generation, run_id, generation, optimizer_step)
        (target_manifest, target_path, target_digest, parent_digest,
         tensor_digest, target_graph, target_features) = target
        target_semantic_abi = sidecar_json(
            target_manifest, target_path, "semantic_abi", target_digest)
        if (target_graph != current_graph
                or target_features.get("factory_release_sha256")
                   != current_features.get("factory_release_sha256")
                or target_features.get("factory_semantic_catalog_sha256")
                   != current_features.get("factory_semantic_catalog_sha256")
                or target_manifest.get("topology") != manifest.get("topology")
                or target_manifest.get("extents") != manifest.get("extents")
                or target_semantic_abi != current_semantic_abi):
            raise ValueError(_error(DataPlaneError.BAMF_SIDECAR_DRIFT, target_digest))
        _verify_generation_acceptance(
            target_manifest, target_path, target_digest, run_id, generation,
            parent_digest, optimizer_step, checkpoint_sha)
        tiers["bamf_championship_roles"] += 1
        if tensor_digest in file_ids:
            reachable.add(tensor_digest)
        else:
            tiers["bamf_championship_missing"] += 1
    return reachable
