"""Private semantic and fixed-panel study evidence."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from pathlib import Path

from ....records import invalid
from .numerical import QuiescentStudySourceMetadata, StagedQuiescentNumericalStudy, NumericalStudyWitness, StagedNumericalStudy, NumericalStudyColdWitness
if TYPE_CHECKING:
    from ...clone.payload import ClonePayloadDependency
    from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactIdentity

@dataclass(frozen=True)
class StudySemanticSourceWitness:
    """Exact immutable feature/Factory/pinned A01 evidence, not execution authority."""
    source: NumericalStudyWitness
    atlas_identity: AtlasArtifactIdentity
    active_set_sha256: str
    feature_sha256: str
    feature_schema_sha256: str
    factory_release_sha256: str
    semantic_catalog_sha256: str
    factory_execution_plan_sha256: str
    run_feature_dependencies: tuple[ClonePayloadDependency, ...]
    atlas_dependencies: tuple[ClonePayloadDependency, ...]


class StudySemanticSourceCapability:
    """A nonpublishing, owner-issued semantic source token confined to a live scope."""
    __slots__ = ("__weakref__",)

    def __init__(self):
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_CAPABILITY_REQUIRED")

    def __reduce__(self):
        invalid("BAMF_STUDY_SEMANTIC_SOURCE_CAPABILITY_REQUIRED")


@dataclass(frozen=True)
class StudyReferenceRow:
    row_id: str
    family_id: str
    episode_id: str
    gold: str
    content_sha256: str


@dataclass(frozen=True)
class StudyReferenceCohort:
    capability_id: str
    role: str
    seed: int
    provider_id: str
    provider_implementation_sha256: str
    source_content_sha256: str
    ordered_rows: tuple[StudyReferenceRow, ...]


@dataclass(frozen=True)
class QuiescentStudyTargetMetadata:
    """Exact closed-source semantic and fixed target evidence without numerics."""
    source: QuiescentStudySourceMetadata
    atlas_identity: AtlasArtifactIdentity
    active_set_sha256: str
    feature_sha256: str
    feature_schema_sha256: str
    factory_release_sha256: str
    semantic_catalog_sha256: str
    factory_execution_plan_sha256: str
    run_feature_dependencies: tuple[ClonePayloadDependency, ...]
    atlas_dependencies: tuple[ClonePayloadDependency, ...]
    graph_sha256: str
    graph_bytes: int
    source_tree_sha256: str
    protection_plan_sha256: str
    rubric_sha256: str
    policy_epoch_sha256: str
    source_sha256: str
    cohort: StudyReferenceCohort


@dataclass(frozen=True)
class StagedQuiescentTargetStudy:
    """Current-only byte seed with exact private run-owned target semantics."""
    numerical_stage: StagedQuiescentNumericalStudy
    target: QuiescentStudyTargetMetadata
    semantic_root_identity: tuple[int, int]


@dataclass(frozen=True)
class StudyFixedReferencePanel:
    """Exact fixed C05 source rows and protection plan, no inference or veto receipt."""
    semantic_source: StudySemanticSourceWitness
    target_capability_id: str
    protection_plan_sha256: str
    rubric_sha256: str
    policy_epoch_sha256: str
    source_sha256: str
    fixture_source_tree_sha256: str
    max_draw_attempts_per_capability: int
    evaluated_capabilities: tuple[str, ...]
    protected_capabilities: tuple[str, ...]
    cohorts: tuple[StudyReferenceCohort, ...]


class StudyFixedPanelCapability:
    """Distinct live study panel evidence; cannot issue ordinary C05 acceptance."""
    __slots__ = ("__weakref__",)

    def __init__(self):
        invalid("BAMF_STUDY_FIXED_PANEL_CAPABILITY_REQUIRED")

    def __reduce__(self):
        invalid("BAMF_STUDY_FIXED_PANEL_CAPABILITY_REQUIRED")


@dataclass(frozen=True)
class StagedPanelStudy:
    """One combined bounded private B12/semantic seed, not an execution permit."""
    numerical_stage: StagedNumericalStudy
    panel: StudyFixedReferencePanel
    semantic_root_identity: tuple[int, int]
    source_graph_sha256: str
    source_graph_bytes: int


@dataclass(frozen=True)
class StudyPanelColdWitness:
    """Independent numeric, semantic and exact fixed reference-row readback only."""
    numerical: NumericalStudyColdWitness
    panel: StudyFixedReferencePanel
    feature_sha256: str
    atlas_bundle_id: str
    source_graph_sha256: str
    semantic_root_identity: tuple[int, int]
    allocated_bytes: int


@dataclass(frozen=True)
class StudyTargetScoreObservation:
    """Read-only strict native assessment, not a C05 retention decision."""
    capability_id: str
    compiled_case_sha256s: tuple[str, ...]
    case_ids: tuple[str, ...]
    case_census_sha256: str
    generation_sha256: str
    assessment_sha256: str
    result_sha256s: tuple[str, ...]
    answer_sha256s: tuple[str, ...]
    gold_sha256s: tuple[str, ...]
    routes: tuple[str, ...]
    neural_calls: tuple[int, ...]
    correct: int
    total: int
    launch_telemetry: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class StudyPanelTargetScoreWitness:
    """Independent private exact before-state scoring; no candidate or solver."""
    panel_seed: StudyPanelColdWitness
    target: StudyTargetScoreObservation


@dataclass(frozen=True)
class StudyBooleanMargin:
    case_id: str
    gold: bool
    answer: bool | None
    true_minus_false: float | None


@dataclass(frozen=True)
class QuiescentStudyTargetScoreWitness:
    """One private learning-first B.NOT observation, no candidate or retention."""
    numerical: NumericalStudyColdWitness
    target: QuiescentStudyTargetMetadata
    generation_sha256: str
    assessment_sha256: str
    margins: tuple[StudyBooleanMargin, ...]
    correct: int
    total: int
    allocated_bytes: int
