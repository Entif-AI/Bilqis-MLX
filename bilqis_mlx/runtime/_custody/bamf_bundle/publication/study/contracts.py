"""Study-only evidence and process-local authority identity."""

from typing import Final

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


# Explicit owner research scope, not a generic C08 capability dispatch. The
# source and cold-study owners bind the native plan to this single target;
# downstream steps validate against that exact owner-issued target.
STUDY_TARGET_CAPABILITY_ID: Final[str] = "B.NOT"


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
