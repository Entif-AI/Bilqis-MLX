"""Decode private byte-stage receipts as data, never as accepted authority."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactIdentity

from ...records import invalid
from ..clone.payload import ClonePayloadDependency
from .contracts import (
    QuiescentStudySourceMetadata, QuiescentStudyTransferWitness, StagedQuiescentNumericalStudy,
    QuiescentStudyTargetMetadata, StudyReferenceCohort, StudyReferenceRow, StagedQuiescentTargetStudy,
)


def parse_quiescent_numerical_stage(raw):
    descriptor = json.loads(raw)
    source = descriptor.pop("source")
    metadata = source.pop("metadata")
    for key in ("source_database_identity", "tensor_file_identity"):
        metadata[key] = tuple(metadata[key])
    source["current_bundle_dependencies"] = tuple(ClonePayloadDependency(**item)
                                                  for item in source["current_bundle_dependencies"])
    for key in ("root", "data_plane_path"):
        descriptor[key] = Path(descriptor[key])
    for key in ("root_identity", "database_identity", "mount_identity"):
        descriptor[key] = tuple(descriptor[key])
    descriptor["image_chain"] = tuple(Path(path) for path in descriptor["image_chain"])
    return StagedQuiescentNumericalStudy(
        source=QuiescentStudyTransferWitness(metadata=QuiescentStudySourceMetadata(**metadata), **source),
        **descriptor)


def parse_quiescent_target_stage(raw):
    descriptor = json.loads(raw)
    numeric = parse_quiescent_numerical_stage(json.dumps(descriptor["numerical_stage"]))
    target = descriptor["target"]
    if target.pop("source") != json.loads(json.dumps(asdict(numeric.source.metadata))):
        invalid("BAMF_STUDY_SERIALIZED_SOURCE_METADATA_DRIFT")
    for key in ("run_feature_dependencies", "atlas_dependencies"):
        target[key] = tuple(ClonePayloadDependency(**item) for item in target[key])
    target["atlas_identity"] = AtlasArtifactIdentity(**target["atlas_identity"])
    cohort = target["cohort"]
    cohort["ordered_rows"] = tuple(StudyReferenceRow(**row) for row in cohort["ordered_rows"])
    target["cohort"] = StudyReferenceCohort(**cohort)
    return StagedQuiescentTargetStudy(
        numeric, QuiescentStudyTargetMetadata(source=numeric.source.metadata, **target),
        tuple(descriptor["semantic_root_identity"]))
