"""Study-only evidence and process-local authority identity."""

from ...records import invalid
from .typed.numerical import (
    QuiescentStudySourceMetadata,
    QuiescentStudyTransferWitness,
    StagedQuiescentNumericalStudy,
    NumericalStudyWitness,
    StagedNumericalStudy,
    NumericalStudyColdWitness,
    NumericalStudySourceCapability,
    QualifiedQuiescentNumericalStudy,
)
from .typed.semantic import (
    StudySemanticSourceWitness,
    StudySemanticSourceCapability,
    StudyReferenceRow,
    StudyReferenceCohort,
    QuiescentStudyTargetMetadata,
    StagedQuiescentTargetStudy,
    StudyFixedReferencePanel,
    StudyFixedPanelCapability,
    StagedPanelStudy,
    StudyPanelColdWitness,
    StudyTargetScoreObservation,
    StudyPanelTargetScoreWitness,
    StudyBooleanMargin,
    QuiescentStudyTargetScoreWitness,
)
from .typed.learning import (
    PrivateStudyRuntimeCapability,
    StudyFixedPolicyPanel,
    StudyFixedPolicyOutcome,
    StudyLearningArmWitness,
)


def reject_study_publication_authority(*values) -> None:
    if any(isinstance(value, (NumericalStudySourceCapability, NumericalStudyWitness,
                              StagedNumericalStudy, NumericalStudyColdWitness,
                              StudySemanticSourceWitness, StudySemanticSourceCapability,
                              StudyFixedReferencePanel, StudyFixedPanelCapability,
                              StagedPanelStudy, StudyPanelColdWitness,
                              QuiescentStudySourceMetadata, QuiescentStudyTransferWitness, QuiescentStudyTargetMetadata,
                              StagedQuiescentNumericalStudy, StagedQuiescentTargetStudy, QualifiedQuiescentNumericalStudy, StudyTargetScoreObservation,
                              StudyPanelTargetScoreWitness, StudyBooleanMargin, QuiescentStudyTargetScoreWitness, PrivateStudyRuntimeCapability, StudyFixedPolicyPanel, StudyFixedPolicyOutcome, StudyLearningArmWitness)) for value in values):
        invalid("BAMF_STUDY_PUBLICATION_FORBIDDEN")
