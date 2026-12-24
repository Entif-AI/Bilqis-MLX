"""Pool construction and process-live custody for championship advisers."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import mlx.core as mx

from bilqis_mlx.data_plane import SHA256_HEX_LENGTH
from bilqis_mlx.learning._championship.cohort_soup import (
    cohort_soup_recipe,
    partitioned_recipes,
    read_frozen_cohort_soup,
    save_frozen_cohort_soup,
    seal_frozen_cohort_soup,
    weighted_average,
)
from bilqis_mlx.learning.capability_championship_state import (
    validate_championship_state,
)
from bilqis_mlx.learning.champions import Checkpoint
from bilqis_mlx.semantics.domains import contract_digest
from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)


@dataclass(frozen=True)
class _Adviser:
    kind: str
    adviser_id: str
    weights: dict
    breadth: int
    capabilities: tuple[str, ...]
    execution_binding: object = field(repr=False, compare=False)
    soup_snapshot: dict | None = None


@dataclass(frozen=True)
class ChampionshipAdviserPool:
    accepted_manifest_sha256: str
    epoch_sha256: str
    parent: object
    source_context: object
    atlas_artifact_path: str
    direct: tuple[_Adviser, ...]
    soups: tuple[_Adviser, ...]
    eligible_roles: int
    cohort_count: int
    authenticated_feature_context: object = field(repr=False, compare=False)
    lesson_cache: dict = field(default_factory=dict, repr=False, compare=False)
    unavailable: tuple[dict, ...] = ()


def _cohort_definition(release, cohort_id, capabilities):
    return contract_digest({
        "schema": "bilqis.mlx.generated-cohort-definition/v1",
        "factory_release_sha256": release.release_sha256,
        "curriculum_sha256": release.execution_plan.curriculum_sha256,
        "cohort_id": cohort_id,
        "capabilities": tuple(capabilities),
    })


def _parent_factory_graph(parent, invalid):
    try:
        digest = dict(parent.compiler_features).get("factory_semantic_graph_sha256")
    except (AttributeError, TypeError, ValueError):
        invalid("BAMF_ADVISER_SOURCE_GRAPH_IDENTITY_INVALID")
    if (not isinstance(digest, str) or len(digest) != SHA256_HEX_LENGTH
            or any(char not in "0123456789abcdef" for char in digest)):
        invalid("BAMF_ADVISER_SOURCE_GRAPH_IDENTITY_INVALID")
    return digest


def _accepted_weights(run_dir, parent, cache, roles, *, accepted_ancestor, invalid):
    by_sha, custody_by_sha, binding_by_sha = {}, {}, {}
    unavailable_by_sha = {}
    parent_graph_sha256 = _parent_factory_graph(parent, invalid)
    role_bindings = {}
    for role in roles.values():
        sha256 = role["checkpoint"]["sha256"]
        binding = (role["checkpoint"], role["complete_solver_provenance"])
        prior = role_bindings.setdefault(sha256, binding)
        if prior != binding:
            invalid("BAMF_ADVISER_SHARED_CHECKPOINT_BINDING_DRIFT")
    for role in roles.values():
        sha256 = role["checkpoint"]["sha256"]
        if sha256 in by_sha or sha256 in unavailable_by_sha:
            continue
        try:
            student, manifest_sha256 = accepted_ancestor(
                run_dir, parent, cache, Checkpoint(**role["checkpoint"]))
        except OptionalChampionshipCheckpointUnavailable as unavailable:
            unavailable_by_sha[sha256] = unavailable
            factory_graph_sha256 = unavailable.factory_semantic_graph_sha256
            if factory_graph_sha256 != parent_graph_sha256:
                invalid("BAMF_ADVISER_SOURCE_GRAPH_IDENTITY_DRIFT")
            if (isinstance(unavailable.accepted_manifest_sha256, str)
                    and len(unavailable.accepted_manifest_sha256) == SHA256_HEX_LENGTH
                    and isinstance(factory_graph_sha256, str)
                    and len(factory_graph_sha256) == SHA256_HEX_LENGTH
                    and all(char in "0123456789abcdef"
                            for char in unavailable.accepted_manifest_sha256)
                    and all(char in "0123456789abcdef"
                            for char in factory_graph_sha256)):
                custody_by_sha[sha256] = {
                    "accepted_manifest_sha256": unavailable.accepted_manifest_sha256,
                    "source_graph_sha256": factory_graph_sha256,
                }
            continue
        if (student.topology.digest != parent.topology.digest
                or student.extents.digest != parent.extents.digest):
            invalid("BAMF_ADVISER_PARAMETER_GEOMETRY_DRIFT")
        graph_sha256 = dict(student.compiler_features).get(
            "factory_semantic_graph_sha256")
        if (not isinstance(graph_sha256, str)
                or len(graph_sha256) != SHA256_HEX_LENGTH):
            invalid("BAMF_ADVISER_SOURCE_GRAPH_IDENTITY_INVALID")
        if graph_sha256 != parent_graph_sha256:
            invalid("BAMF_ADVISER_SOURCE_GRAPH_IDENTITY_DRIFT")
        by_sha[sha256] = dict(student.retained_state.optimizer.parameters)
        from bilqis_mlx.runtime.backbone_identity import (
            issue_execution_generation_binding,
        )
        binding_by_sha[sha256] = issue_execution_generation_binding(
            by_sha[sha256], spec=student.topology, extents=student.extents)
        custody_by_sha[sha256] = {
            "accepted_manifest_sha256": manifest_sha256,
            "source_graph_sha256": graph_sha256,
        }
    return by_sha, custody_by_sha, binding_by_sha, unavailable_by_sha


def _frozen_soups(
        run_dir, parent, release, state, weights_by_sha, custody_by_sha,
        binding_by_sha, *, reserve_gib, strict_mode_enabled):
    epoch_sha256 = contract_digest(state["identity"])
    soups = []
    unavailable_ingredients = set()
    for cohort in release.execution_plan.grades:
        recipe = cohort_soup_recipe(
            state, cohort.grade_id, tuple(cohort.capabilities),
            championship_epoch_sha256=epoch_sha256,
            cohort_definition_sha256=_cohort_definition(
                release, cohort.grade_id, cohort.capabilities),
            factory_release_sha256=release.release_sha256)
        if recipe is None:
            continue
        missing = {
            member["checkpoint"]["sha256"] for member in recipe["members"]
            if member["checkpoint"]["sha256"] not in weights_by_sha
        }
        if missing - set(custody_by_sha):
            # Without authenticated graph ancestry, do not guess which partition
            # owns the missing role. Disable this logical recipe conservatively.
            unavailable_ingredients.update(missing)
            continue
        for shard in partitioned_recipes(recipe, custody_by_sha):
            shard_missing = {
                member["checkpoint"]["sha256"] for member in shard["members"]
                if member["checkpoint"]["sha256"] not in weights_by_sha
            }
            if shard_missing:
                # A frozen shard is its own exact recipe. Preserve independent
                # source-graph shards; never remove/reweight an ingredient in-place.
                unavailable_ingredients.update(shard_missing)
                continue
            ingredients = tuple(
                (member["votes"], weights_by_sha[member["checkpoint"]["sha256"]])
                for member in shard["members"])
            trusted_frozen = (
                ingredients[0][1]
                if not strict_mode_enabled() and len(ingredients) == 1
                and ingredients[0][0] == 1
                else weighted_average(mx, ingredients))
            snapshot = read_frozen_cohort_soup(
                run_dir, shard, expected_weights=trusted_frozen)
            if snapshot is None:
                snapshot = save_frozen_cohort_soup(
                    run_dir, shard, trusted_frozen, reserve_gib=reserve_gib)
                seal_frozen_cohort_soup(run_dir, snapshot)
            if len(ingredients) == 1 and trusted_frozen is ingredients[0][1]:
                member_sha256 = shard["members"][0]["checkpoint"]["sha256"]
                execution_binding = binding_by_sha[member_sha256]
            else:
                from bilqis_mlx.runtime.backbone_identity import (
                    issue_execution_generation_binding,
                )
                execution_binding = issue_execution_generation_binding(
                    trusted_frozen, spec=parent.topology, extents=parent.extents)
            soups.append(_Adviser(
                "SOUP", snapshot["recipe_sha256"], trusted_frozen,
                snapshot["vote_count"], tuple(snapshot["covered_capabilities"]),
                execution_binding, snapshot))
    return tuple(soups), unavailable_ingredients


def _direct_advisers(roles, weights_by_sha, binding_by_sha):
    role_counts = Counter(
        role["checkpoint"]["sha256"] for role in roles.values()
        if role["checkpoint"]["sha256"] in weights_by_sha)
    role_caps = {}
    for capability, role in roles.items():
        sha256 = role["checkpoint"]["sha256"]
        if sha256 in weights_by_sha:
            role_caps.setdefault(sha256, []).append(capability)
    return tuple(_Adviser(
        "DIRECT", sha256, weights_by_sha[sha256], role_counts[sha256],
        tuple(sorted(role_caps[sha256])), binding_by_sha[sha256])
        for sha256 in sorted(role_counts))


def _unavailable_records(roles, unavailable_by_sha, unavailable_ingredients):
    records = []
    for capability, role in roles.items():
        sha256 = role["checkpoint"]["sha256"]
        missing = unavailable_by_sha.get(sha256)
        if missing is None:
            continue
        records.append(missing.as_record(
            capability=capability,
            consequence="optional_championship_checkpoint_unavailable"))
        records.append(missing.as_record(
            capability=capability, consequence="direct_adviser_omitted"))
        if sha256 in unavailable_ingredients:
            records.append(missing.as_record(
                capability=capability, consequence="frozen_soup_disabled"))
    return tuple(records)


def _pool_availability_unchanged(previous):
    """Reuse verified advisers while their optional missing payloads stay absent."""
    if not previous.unavailable:
        return True
    from bilqis_mlx.data_plane import DataPlaneError, data_plane
    from bilqis_mlx.runtime.bamf_bundle.codec import _tensor_object_path_absent
    missing_reasons = {"DATA_PLANE_OBJECT_MISSING", DataPlaneError.OBJECT_MISSING.value}
    if any(record.get("reason") not in missing_reasons
           for record in previous.unavailable):
        return False
    digests = {record.get("tensor_object_sha256") for record in previous.unavailable}
    if any(not isinstance(digest, str) or len(digest) != SHA256_HEX_LENGTH
           or any(char not in "0123456789abcdef" for char in digest)
           for digest in digests):
        return False
    plane = data_plane()
    return all(_tensor_object_path_absent(plane, digest) for digest in digests)


def prepare_adviser_pool(
        run_dir: Path, parent, source_context, atlas_artifact_path: str, cache, *,
        reserve_gib: float, session, accepted_ancestor, strict_mode_enabled, invalid,
) -> ChampionshipAdviserPool | None:
    """Load frozen adviser state and rebind reusable pool custody."""
    previous = None if session is None else session.get("pool")
    state = getattr(parent, "championship_state", None)
    if not state or not state.get("active_roles"):
        if session is not None:
            session.clear()
        return None
    if (previous is not None
            and previous.parent is parent
            and previous.source_context is source_context
            and previous.accepted_manifest_sha256 == cache.accepted_manifest_sha256
            and _pool_availability_unchanged(previous)):
        return previous
    state = dict(state)
    validate_championship_state(state)
    roles = state["active_roles"]
    release = source_context.release
    if state["identity"]["factory_release_sha256"] != release.release_sha256:
        invalid("BAMF_ADVISER_FACTORY_RELEASE_DRIFT")
    capability_map = release.execution_plan.capability_map
    if any(capability not in capability_map
           or role["capability_group"] != capability_map[capability].grade_id
           for capability, role in roles.items()):
        invalid("BAMF_ADVISER_COHORT_IDENTITY_DRIFT")
    from bilqis_mlx.runtime.bamf_bundle import (
        authenticate_bamf_execution_feature_context,
    )
    authenticated = authenticate_bamf_execution_feature_context(
        parent, str(atlas_artifact_path), Path(run_dir))
    if session is not None:
        from bilqis_mlx.runtime.bamf_operator.championship import _epoch_identity
        if state["identity"] != _epoch_identity(source_context, parent, None):
            invalid("BAMF_ADVISER_SCHOOL_IDENTITY_DRIFT")
        if (previous is not None and previous.parent.run_id == parent.run_id
                and (previous.accepted_manifest_sha256 == parent.parent_manifest_sha256
                     or previous.accepted_manifest_sha256 == cache.accepted_manifest_sha256)
                and previous.parent.championship_state["active_roles"] == roles
                and previous.epoch_sha256 == contract_digest(state["identity"])
                and previous.atlas_artifact_path == str(atlas_artifact_path)
                and _pool_availability_unchanged(previous)):
            pool = replace(
                previous, parent=parent, source_context=source_context,
                accepted_manifest_sha256=cache.accepted_manifest_sha256,
                authenticated_feature_context=authenticated, lesson_cache={})
            session["pool"] = pool
            return pool
    weights_by_sha, custody_by_sha, binding_by_sha, unavailable_by_sha = _accepted_weights(
        Path(run_dir), parent, cache, roles,
        accepted_ancestor=accepted_ancestor, invalid=invalid)
    direct = _direct_advisers(roles, weights_by_sha, binding_by_sha)
    soups, unavailable_ingredients = _frozen_soups(
        Path(run_dir), parent, release, state, weights_by_sha, custody_by_sha,
        binding_by_sha, reserve_gib=reserve_gib,
        strict_mode_enabled=strict_mode_enabled)
    unavailable = _unavailable_records(roles, unavailable_by_sha, unavailable_ingredients)
    pool = ChampionshipAdviserPool(
        cache.accepted_manifest_sha256, contract_digest(state["identity"]),
        parent, source_context, str(atlas_artifact_path), direct, soups, len(roles),
        len(release.execution_plan.grades), authenticated,
        unavailable=unavailable)
    if session is not None:
        session["pool"] = pool
    return pool


__all__ = ("ChampionshipAdviserPool", "prepare_adviser_pool")
