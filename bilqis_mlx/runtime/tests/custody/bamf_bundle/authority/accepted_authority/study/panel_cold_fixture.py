"""Separate-process synthetic record reader; no external source or training."""
import json
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.runtime.bamf_bundle.publication.clone.payload import ClonePayloadDependency
from bilqis_mlx.runtime.bamf_bundle.publication.study import qualification
from bilqis_mlx.runtime.bamf_bundle.publication.study.panel import panel_qualification
from bilqis_mlx.runtime.bamf_bundle.publication.study.contracts import (
    NumericalStudyWitness, StagedNumericalStudy, StudySemanticSourceWitness,
    StudyReferenceRow, StudyReferenceCohort, StudyFixedReferencePanel, StagedPanelStudy,
)
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY
from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactIdentity


def _numeric(record):
    args = dict(record)
    args["current_bundle_dependencies"] = tuple(ClonePayloadDependency(**part)
                                                 for part in args["current_bundle_dependencies"])
    return NumericalStudyWitness(**args)


def _panel(record):
    args = dict(record)
    semantic = args.pop("semantic_source")
    source = _numeric(semantic.pop("source"))
    identity = AtlasArtifactIdentity(**semantic.pop("atlas_identity"))
    for key in ("run_feature_dependencies", "atlas_dependencies"):
        semantic[key] = tuple(ClonePayloadDependency(**part) for part in semantic[key])
    cohorts = []
    for cohort in args.pop("cohorts"):
        rows = tuple(StudyReferenceRow(**row) for row in cohort.pop("ordered_rows"))
        cohorts.append(StudyReferenceCohort(**cohort, ordered_rows=rows))
    for key in ("evaluated_capabilities", "protected_capabilities"):
        args[key] = tuple(args[key])
    return StudyFixedReferencePanel(
        semantic_source=StudySemanticSourceWitness(source=source, atlas_identity=identity, **semantic),
        cohorts=tuple(cohorts), **args)


def read_stage(raw):
    args = json.loads(raw)
    numeric = args.pop("numerical_stage")
    source = _numeric(numeric.pop("source"))
    for key in ("root", "data_plane_path"):
        numeric[key] = Path(numeric[key])
    for key in ("root_identity", "database_identity", "mount_identity"):
        numeric[key] = tuple(numeric[key])
    numeric["image_chain"] = tuple(Path(part) for part in numeric["image_chain"])
    panel = _panel(args.pop("panel"))
    args["semantic_root_identity"] = tuple(args["semantic_root_identity"])
    return StagedPanelStudy(numerical_stage=StagedNumericalStudy(source=source, **numeric), panel=panel, **args)


def main():
    stage = read_stage(sys.argv[1])
    numeric = stage.numerical_stage
    mx.set_memory_limit(11993696174)
    mx.set_cache_limit(0)

    # Unit fixture substitutes only physical mount enumeration/reserve. The
    # separate actual guard path later calls the same cold owner without these.
    binding = SimpleNamespace(mount_point=numeric.root.parent, write_location=numeric.root.parent,
                              image_chain=numeric.image_chain, verify_current=lambda: None)
    def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
        assert reserve_gib >= 100.
        return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)

    try:
        with host_source_authority_patch(AUTHORITY), patch.object(
                qualification, "bounded_disk_location", return_value=binding), patch.object(
                qualification, "assert_headroom", side_effect=fixture_headroom):
            if len(sys.argv) > 2 and sys.argv[2] == "numeric-only":
                qualification.qualify_private_numerical_study_seed(numeric)
                raise AssertionError("numeric-only owner admitted semantic supplement")
            if len(sys.argv) > 2 and sys.argv[2] == "numeric-drift":
                original = panel_qualification._cold_fixed_panel

                def mutate(*args):
                    original(*args)
                    path = numeric.root / "numerical" / "bamf-bundles" / numeric.source.manifest_sha256 / "manifest.json"
                    before = path.read_bytes()
                    path.write_bytes(bytes([before[0] ^ 1]) + before[1:])

                with patch.object(panel_qualification, "_cold_fixed_panel", side_effect=mutate):
                    panel_qualification.qualify_private_panel_study_seed(stage)
                raise AssertionError("cold joint owner admitted post-numeric drift")
            if len(sys.argv) > 2 and sys.argv[2] == "score-target":
                measured = panel_qualification.measure_private_panel_study_target(stage)
                print(json.dumps({"receipt": asdict(measured.panel_seed), "score": asdict(measured.target),
                                  "protected_empty": data_plane()._accepted_authority_empty()}))
            else:
                witness = panel_qualification.qualify_private_panel_study_seed(stage)
                print(json.dumps({"receipt": asdict(witness), "protected_empty": data_plane()._accepted_authority_empty()}))
    finally:
        close_data_planes()


if __name__ == "__main__":
    main()
