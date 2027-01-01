"""Frozen study C05 reference rows, using the native unchanged protection plan.

No solver, gradient, accepted execution cache, prospective cadence, ordinary
C05 decision or publication is issued. Actual source/adapter rights and
quiescent readonly export remain a separate operator gate; fixture-only today.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
import sys
from importlib.machinery import PathFinder
from pathlib import Path
import threading
import json
from weakref import WeakKeyDictionary

from bilqis_mlx.bootstrap_assets import ROOT as BOOTSTRAP_ROOT
from bilqis_mlx.data_plane import bind_existing_source_data_plane
from bilqis_mlx.factory.live_answers import live_answer_registry
from bilqis_mlx.source_adapters.school import live_source_registry
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.capability_retention import EvidenceStage
from bilqis_mlx.runtime.source_execution import SourceExecutionContext, _source_family, source_content_digest
from bilqis_mlx.runtime._factory_retention_support import C05_MAX_FRESH_DRAWS, C05_PROBE_EACH
from bilqis_mlx.runtime.retention.local_screen_support import _local_retention_seed_for_scope
from bilqis_mlx.runtime.retention.protection_plan_compiler import (
    _compile_retained_plan, _retained_plan_evidence,
)
from bilqis_mlx.runtime.retention.semantic_panel import reference_draw

from ....feature.historical_custody import load_historical_bamf_bundle
from ....records import canonical, invalid, sha
from ....source_authority_custody import resolve_source_authority_registry
from ...clone.census import capture_current_run_authority
from ...clone.source_paths import preflight_bundle_metadata_source
from ...clone.payload import _Payload
from ...factory_release import _require_initial_factory_release_identity
from ...storage import _pointer_read_lock
from ..contracts import StudyFixedPanelCapability, StudyFixedReferencePanel, StudyReferenceCohort, StudyReferenceRow
from .semantic_source import _live_semantic_source, require_current_study_semantic_source
from ..source import _live_study_source


@dataclass(frozen=True)
class _IssuedPanel:
    semantic_capability: object
    source_graph: dict
    permitted_source_root: Path
    target_capability_id: str
    max_rows: int
    witness: StudyFixedReferencePanel
    pid: int
    thread_id: int


_ISSUED = WeakKeyDictionary()
_LOCK = threading.RLock()


# First admitted synthetic fixture profile is exactly the vendored immutable
# source tree, not an arbitrary user-supplied directory or provider callbacks.
_FIXTURE_VENDOR_FILES = 195
_FIXTURE_VENDOR_BYTES = 2590267
_FIXTURE_VENDOR_CENSUS_SHA256 = "3ffd69f26088f18750967cd097220b8ed5834ce94e4b352dbbb2f8dd644207fa"


def _fixture_source_payload(root):
    expected = BOOTSTRAP_ROOT.parent.parent / "vendor" / "legacy-v16"
    if (root != expected or root.resolve() != root or root.is_symlink() or not root.is_dir()):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    payload = _Payload(_FIXTURE_VENDOR_BYTES)
    device = root.stat().st_dev
    for directory, folders, files in os.walk(root, followlinks=False):
        parent = Path(directory)
        if (parent.resolve() != parent or parent.stat().st_dev != device
                or any((parent / name).is_symlink() or (parent / name).is_mount() for name in folders)):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        for name in files:
            path = parent / name
            payload.local(root, path)
            if len(payload.entries) > _FIXTURE_VENDOR_FILES:
                invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    selected = tuple(sorted((item.identifier, item.sha256, item.bytes) for item in payload.entries.values()))
    digest = sha(canonical(selected))
    if len(selected) != _FIXTURE_VENDOR_FILES or digest != _FIXTURE_VENDOR_CENSUS_SHA256:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    payload.require_unchanged()
    return payload, digest


def _require_vendor_module_origins(root, packages):
    for name, module in tuple(sys.modules.items()):
        top = name.split(".", 1)[0]
        if top not in packages or module is None:
            continue
        package = root / top
        filename = getattr(module, "__file__", None)
        locations = tuple(getattr(module, "__path__", ()))
        if (filename is None and not locations
                or (filename is not None and not _owned_vendor_location(filename, package))
                or any(not _owned_vendor_location(location, package) for location in locations)):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")


def _owned_vendor_location(location, package):
    path = Path(location)
    return path.resolve() == path and path.is_relative_to(package)


@contextmanager
def _vendor_import_scope(root):
    """Constrain known vendored package resolution within the trusted fixture process."""
    packages = {item.name for item in root.iterdir() if item.is_dir()}
    _require_vendor_module_origins(root, packages)
    for name in packages:
        spec = PathFinder.find_spec(name, [str(root)])
        package = root / name
        if (spec is None or (spec.origin is not None and not _owned_vendor_location(spec.origin, package))
                or any(not _owned_vendor_location(location, package)
                       for location in (spec.submodule_search_locations or ()))):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    prior = list(sys.path)
    sys.path.insert(0, str(root))
    try:
        yield
        _require_vendor_module_origins(root, packages)
    finally:
        sys.path[:] = prior


def _frozen_native_context(release, graph, root, target_plan):
    # Construct from production registries only. No caller callback or
    # resume-compatible-but-different provider is eligible for this study.
    if release.semantic_graph_sha256 is None:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    release.verify_semantic_catalog(graph)
    sources, answers = live_source_registry(), live_answer_registry()
    admitted = {item.adapter_id: item for item in release.source_adapters}
    for capability in target_plan.evaluated_capability_ids:
        execution = release.execution_plan.capability_map[capability]
        binding = release.source_bindings.by_capability[capability]
        actual = sources.require(binding.generator_id, binding.oracle_id).descriptor
        if actual != admitted.get(execution.provider_id):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    if tuple(answers.require(item.kind).descriptor for item in release.answer_modalities) != release.answer_modalities:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    return SourceExecutionContext(release, graph, root, sources, answers)


def _native_plan(semantic, issue, checkpoint):
    run_dir = issue.run_dir
    preflight_bundle_metadata_source(run_dir, checkpoint)
    parent = load_historical_bamf_bundle(
        run_dir / "bamf-bundles" / checkpoint.manifest_sha256,
        expected_manifest_sha256=checkpoint.manifest_sha256)
    release = _require_initial_factory_release_identity(run_dir, checkpoint.factory_release_sha256)
    registry = resolve_source_authority_registry(run_dir, parent.correction_frontier)
    registry_digest = None if registry is None else registry.digest
    if ((sha(canonical(None)) if registry is None else registry_digest) != semantic.source.source_authority_registry_sha256
            or release.release_sha256 != semantic.factory_release_sha256):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    stage = EvidenceStage.FOUNDATION_ACQUISITION
    evidence = _retained_plan_evidence(release, parent, registry_digest, stage)
    plan = _compile_retained_plan(release, evidence, generation=checkpoint.generation,
                                  manifest_sha256=checkpoint.manifest_sha256, evidence_stage=stage)
    return release, plan


def _cohort_with_rows(context, release, source, capability, target):
    # Explicit native fallback cohort (no dynamic instruction panel/cadence).
    seed = _local_retention_seed_for_scope(source.run_id, release, capability, state={})
    draw = reference_draw(context, capability, seed, False)
    if len(draw.rows) != C05_PROBE_EACH or any(row.get("capability") != capability for row in draw.rows):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    execution = context.execution_for(capability)
    records = []
    for row in draw.rows:
        identity = row.get("id")
        family = row.get("source_family_id") or _source_family(execution)
        episode = row.get("episode_id") or identity
        gold = row.get("gold")
        if (not all(isinstance(item, str) and item for item in (identity, family, episode, gold))):
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        records.append(StudyReferenceRow(identity, family, episode, gold, source_content_digest((row,))))
    if len({row.row_id for row in records}) != len(records):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    return (StudyReferenceCohort(capability, "target" if capability == target else "protected", draw.seed,
                                 execution.provider_id, execution.provider_implementation_sha256,
                                 source_content_digest(draw.rows), tuple(records)), draw.rows)


def _cohort(context, release, source, capability, target):
    return _cohort_with_rows(context, release, source, capability, target)[0]


def _capture(semantic_capability, graph, allowed_root, target, maximum):
    semantic = require_current_study_semantic_source(semantic_capability)
    payload, source_tree_sha256 = _fixture_source_payload(allowed_root)
    issue = _live_study_source(_live_semantic_source(semantic_capability).numerical_capability)
    args = {"expected_manifest_sha256": semantic.source.manifest_sha256,
            "expected_checkpoint_sha256": semantic.source.checkpoint_sha256,
            "operator_custody": issue.operator_custody, "source_plane": issue.source_plane,
            "max_checkpoints": issue.max_checkpoints}
    with bind_existing_source_data_plane(issue.source_plane), _pointer_read_lock(issue.run_dir):
        authority = capture_current_run_authority(issue.run_dir, **args)
        release, plan = _native_plan(semantic, issue, authority.tip)
        target_plan = plan.for_target(target)
        if (type(maximum) is not int or maximum <= 0
                or len(target_plan.evaluated_capability_ids) * C05_PROBE_EACH > maximum):
            invalid("BAMF_STUDY_FIXED_PANEL_ROW_BUDGET_EXCEEDED")
        # Verify actual released provider/source behavior inside the fixed owned
        # package scope; no solver registration or caller callbacks.
        with _vendor_import_scope(allowed_root), evidence_mode(strict=True):
            context = _frozen_native_context(release, graph, allowed_root, target_plan)
            cohorts = tuple(_cohort(context, release, semantic.source, capability, target)
                            for capability in target_plan.evaluated_capability_ids)
        if capture_current_run_authority(issue.run_dir, **args) != authority:
            invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
        payload.require_unchanged()
        return StudyFixedReferencePanel(
            semantic, target, plan.digest, plan.rubric_sha256, plan.policy_epoch_sha256,
            plan.source_sha256, source_tree_sha256, C05_MAX_FRESH_DRAWS, target_plan.evaluated_capability_ids,
            target_plan.protected_capability_ids, cohorts)


@contextmanager
def qualify_study_fixed_reference_panel(semantic_capability, *, source_graph: dict,
                                        permitted_source_root: Path, target_capability_id: str,
                                        max_rows: int):
    """Bind fixed exact reference row identities and native C05 plan, fixture-only."""
    root = Path(permitted_source_root)
    if type(source_graph) is not dict:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    graph = json.loads(canonical(source_graph))
    panel = _capture(semantic_capability, graph, root, target_capability_id, max_rows)
    capability = object.__new__(StudyFixedPanelCapability)
    issue = _IssuedPanel(semantic_capability, graph, root, target_capability_id,
                         max_rows, panel, os.getpid(), threading.get_ident())
    with _LOCK:
        _ISSUED[capability] = issue
    try:
        yield panel, capability
        require_current_study_fixed_panel(capability)
    finally:
        with _LOCK:
            _ISSUED.pop(capability, None)


def _live_fixed_panel(capability) -> _IssuedPanel:
    """Internal owner access to exact live panel scope, not public source export."""
    if type(capability) is not StudyFixedPanelCapability:
        invalid("BAMF_STUDY_FIXED_PANEL_CAPABILITY_REQUIRED")
    with _LOCK:
        issue = _ISSUED.get(capability)
    if issue is None or issue.pid != os.getpid() or issue.thread_id != threading.get_ident():
        invalid("BAMF_STUDY_FIXED_PANEL_CAPABILITY_REQUIRED")
    return issue


def require_current_study_fixed_panel(capability) -> StudyFixedReferencePanel:
    """Revalidate exact source plan and ordered rows; never emit accepted authority."""
    issue = _live_fixed_panel(capability)
    witness = _capture(issue.semantic_capability, issue.source_graph, issue.permitted_source_root,
                       issue.target_capability_id, issue.max_rows)
    if witness != issue.witness:
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    return witness
