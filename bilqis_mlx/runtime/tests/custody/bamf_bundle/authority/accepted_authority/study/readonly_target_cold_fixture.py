"""Independent cold synthetic target read, substituting only unit mount geometry."""
import json
import sys
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.runtime.bamf_bundle.publication.study import qualification, readonly_qualification, readonly_target
from bilqis_mlx.runtime.bamf_bundle.publication.study.transfer_descriptor import parse_quiescent_target_stage as read_target_stage
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY


def main():
    stage = read_target_stage(sys.argv[1])
    numeric = stage.numerical_stage
    mx.set_memory_limit(11993696174)
    mx.set_cache_limit(0)
    binding = SimpleNamespace(mount_point=numeric.root.parent, write_location=numeric.root.parent,
                              image_chain=numeric.image_chain, verify_current=lambda: None)
    def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
        assert reserve_gib >= 100.
        return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)
    try:
        with host_source_authority_patch(AUTHORITY), patch.object(
                qualification, "bounded_disk_location", return_value=binding), patch.object(
                qualification, "assert_headroom", side_effect=fixture_headroom), patch.object(
                readonly_qualification, "assert_headroom", side_effect=fixture_headroom):
            if len(sys.argv)>2 and sys.argv[2]=="numeric-only":
                readonly_qualification.qualify_private_quiescent_numerical_study_seed(numeric)
                raise AssertionError("numeric-only owner admitted target semantic stage")
            if len(sys.argv)>2 and sys.argv[2]=="study-arm":
                from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_learning_step import measure_private_quiescent_learning_arm
                result=measure_private_quiescent_learning_arm(stage,each=4,steps=1,rate=float(sys.argv[3]),
                                                              memory_cap=11993696174,max_policy_rows=int(sys.argv[4]),
                                                              expected_policy_panel_sha256=sys.argv[5])
            else:
                result=readonly_target.measure_private_quiescent_target_study(stage)
            print(json.dumps({"score": asdict(result), "protected_empty": data_plane()._accepted_authority_empty()}))
    finally:
        close_data_planes()


if __name__=="__main__":
    main()
