"""Exact semantic supplement to one independently bounded private study arm."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from ....records import canonical, invalid, sha
from ...clone.destination.allocation import _identity
from ...clone.staging import _copy_selected_file
from ...storage import _fsync_directory
from ..contracts import StagedPanelStudy, StudyFixedReferencePanel
from .fixed_panel import _live_fixed_panel, require_current_study_fixed_panel
from .semantic_source import _live_semantic_source


@dataclass(frozen=True)
class _PanelStageInput:
    capability: object
    numerical_capability: object
    witness: StudyFixedReferencePanel
    atlas_root: Path
    graph: bytes

    @property
    def payload_bytes(self):
        semantic = self.witness.semantic_source
        return len(self.graph) + sum(item.bytes for item in (
            *semantic.run_feature_dependencies, *semantic.atlas_dependencies))


def _panel_stage_input(capability):
    witness = require_current_study_fixed_panel(capability)
    issue = _live_fixed_panel(capability)
    semantic = _live_semantic_source(issue.semantic_capability)
    return _PanelStageInput(capability, semantic.numerical_capability, witness,
                            semantic.permitted_atlas_root, canonical(issue.source_graph))


def _feature_relative(item, semantic):
    return _feature_relative_for_source(item, semantic.source)


def _feature_relative_for_source(item, source):
    relative = Path(item.identifier)
    allowed_commitments = {f"{digest}.json" for digest in (
        source.manifest_sha256, source.parent_manifest_sha256) if digest is not None}
    if item.role != "run-file" or not relative.parts or relative.is_absolute() or ".." in relative.parts:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    if (relative.parent == Path("bamf-feature-commitments") and relative.name in allowed_commitments
            or relative.parent == Path("bamf-feature-artifacts") / source.feature_artifact_sha256
            and relative.name in {"manifest.json", "features.json"}
            or relative.parent == Path("factory-releases") and relative.name == f"{source.factory_release_sha256}.json"):
        return relative
    invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")


def _stage_panel_payload(stage, run_dir, selected, check_write):
    semantic = selected.witness.semantic_source
    active = _live_fixed_panel(selected.capability)
    active_semantic = _live_semantic_source(active.semantic_capability)
    if (active_semantic.numerical_capability is not selected.numerical_capability
            or active_semantic.permitted_atlas_root != selected.atlas_root
            or canonical(active.source_graph) != selected.graph
            or require_current_study_fixed_panel(selected.capability) != selected.witness):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    root = stage / "semantic"
    root.mkdir()
    owned, atlas = root / "run-owned", root / "atlas" / semantic.atlas_identity.bundle_id
    for item in semantic.run_feature_dependencies:
        relative = _feature_relative(item, semantic)
        check_write(item.bytes)
        _copy_selected_file(run_dir / relative, run_dir, owned / relative, item)
    source_atlas = selected.atlas_root / semantic.atlas_identity.bundle_id
    for item in semantic.atlas_dependencies:
        if item.role != "atlas-file" or Path(item.identifier).name != item.identifier:
            invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
        check_write(item.bytes)
        _copy_selected_file(source_atlas / item.identifier, source_atlas, atlas / item.identifier, item)
    check_write(len(selected.graph))
    with (root / "source-graph.json").open("xb") as stream:
        stream.write(selected.graph)
        stream.flush()
        os.fsync(stream.fileno())
    for directory, _dirs, _files in os.walk(root, topdown=False):
        _fsync_directory(Path(directory))
    if (require_current_study_fixed_panel(selected.capability) != selected.witness
            or canonical(_live_fixed_panel(selected.capability).source_graph) != selected.graph):
        invalid("BAMF_STUDY_FIXED_PANEL_SOURCE_DRIFT")
    return _identity(root)


def _completed_panel_stage(numerical, selected, root_identity):
    if _identity(numerical.root / "semantic") != root_identity:
        invalid("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED")
    return StagedPanelStudy(numerical, selected.witness, root_identity,
                            sha(selected.graph), len(selected.graph))


def prepare_private_panel_study_stage(capability, staging_parent: Path, *, allocation) -> StagedPanelStudy:
    """Stage one exact qualified synthetic numeric+semantic+fixed-panel arm.

    The existing source and physical allocation are both consumed once by the
    native stage owner. Only owner-selected immutable feature, Factory, Atlas
    and source-graph files accompany the numeric seed. No accepted checkpoint
    authority, standalone execution or external publication is installed.
    """
    from ..staging import _prepare_private_study_stage
    selected = _panel_stage_input(capability)
    return _prepare_private_study_stage(
        selected.numerical_capability, staging_parent, allocation=allocation,
        panel_input=selected)
