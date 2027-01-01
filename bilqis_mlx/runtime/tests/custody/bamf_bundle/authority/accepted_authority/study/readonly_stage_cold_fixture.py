"""Isolated synthetic cold read of only a privately transferred current seed."""
import json
import sys
from dataclasses import asdict
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import mlx.core as mx
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.runtime.bamf_bundle.publication.study import qualification, readonly_qualification
from bilqis_mlx.runtime.bamf_bundle.publication.study.transfer_descriptor import parse_quiescent_numerical_stage as read_stage
from bilqis_mlx.runtime.disk import assert_headroom
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import shape_patch


def main():
    stage = read_stage(sys.argv[1])
    mx.set_memory_limit(11993696174)
    mx.set_cache_limit(0)
    binding = SimpleNamespace(mount_point=stage.root.parent, write_location=stage.root.parent,
                              image_chain=stage.image_chain, verify_current=lambda: None)

    def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
        assert reserve_gib >= 100.
        return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)

    try:
        with ExitStack() as stack, shape_patch(), patch.object(qualification, "bounded_disk_location", return_value=binding), patch.object(
                qualification, "assert_headroom", side_effect=fixture_headroom), patch.object(
                readonly_qualification, "assert_headroom", side_effect=fixture_headroom):
            if len(sys.argv) > 2 and sys.argv[2] == "host-drift":
                original = readonly_qualification.resolve_source_authority_registry
                calls = []

                def drift(*args, **kwargs):
                    calls.append(True)
                    return original(*args, **kwargs) if len(calls) == 1 else SimpleNamespace(digest="f" * 64)

                stack.enter_context(patch.object(readonly_qualification, "resolve_source_authority_registry",
                                                 side_effect=drift))
            result = readonly_qualification.qualify_private_quiescent_numerical_study_seed(stage)
            print(json.dumps({"receipt": asdict(result.cold), "source": asdict(result.stage.source),
                              "protected_empty": data_plane()._accepted_authority_empty()}))
    finally:
        close_data_planes()


if __name__ == "__main__":
    main()
