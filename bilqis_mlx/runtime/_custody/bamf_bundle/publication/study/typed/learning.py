"""Private numerical study update identity, never accepted authority."""
from __future__ import annotations
from dataclasses import dataclass
from bilqis_mlx.semantics.domains import contract_digest
from ....records import invalid
from .numerical import NumericalStudyColdWitness
from .semantic import QuiescentStudyTargetMetadata, StudyBooleanMargin, StudyReferenceCohort

class PrivateStudyRuntimeCapability:
    """Process-live private stage learning owner, never B13 publication authority."""
    __slots__=("__weakref__",)

    def __init__(self,*args,**kwargs):
        invalid("BAMF_STUDY_RUNTIME_CALLER_CONSTRUCTION_FORBIDDEN")

    def __reduce__(self):
        invalid("BAMF_STUDY_RUNTIME_SERIALIZATION_FORBIDDEN")


@dataclass(frozen=True)
class StudyFixedPolicyPanel:
    """Source-authenticated native fixed cohort census; no retention authority."""
    source_checkpoint_sha256: str
    protection_plan_sha256: str
    rubric_sha256: str
    policy_epoch_sha256: str
    source_sha256: str
    cohorts: tuple[StudyReferenceCohort, ...]

    @property
    def digest(self) -> str:
        return contract_digest(self)

    @property
    def row_count(self) -> int:
        return sum(len(cohort.ordered_rows) for cohort in self.cohorts)


@dataclass(frozen=True)
class StudyFixedPolicyOutcome:
    """Native C05 policy observation on these exact fixed panels only."""
    panel: StudyFixedPolicyPanel
    mastery_debt_min_utility: float
    status: str
    reason: str
    blocking_capability: str | None
    blocking_scope: str | None
    policy_sha256: str
    evidence_sha256: str
    baseline_epoch_sha256: str
    measured_capabilities: tuple[str, ...]
    unmeasured_capabilities: tuple[str, ...]
    evaluated_capabilities: tuple[str, ...]
    outcome_scores: tuple[tuple[str, int, int, int], ...]
    target_assessment_sha256s: tuple[str, str]
    protected_assessment_sha256s: tuple[str, str] | None
    parent_generation_sha256: str
    candidate_generation_sha256: str
    parent_target_margins: tuple[StudyBooleanMargin, ...]
    candidate_target_margins: tuple[StudyBooleanMargin, ...]


@dataclass(frozen=True)
class StudyLearningArmWitness:
    """One nonpublishing synthetic/qualified private arm; no retained result."""
    numerical: NumericalStudyColdWitness
    study_identity: str
    target: QuiescentStudyTargetMetadata
    step_witnesses: tuple
    terminal_generation_sha256: str
    terminal_assessment_sha256: str
    terminal_margins: tuple[StudyBooleanMargin,...]
    terminal_correct: int
    terminal_total: int
    terminal_optimizer_sha256: str
    allocated_bytes: int
    fixed_policy: StudyFixedPolicyOutcome
