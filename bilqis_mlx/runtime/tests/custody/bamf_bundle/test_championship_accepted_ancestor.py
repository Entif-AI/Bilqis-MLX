"""Real B13 custody proof for native championship incumbent ancestry."""
from __future__ import annotations

import json
import hashlib
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bilqis_mlx.data_plane import data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.learning._atlas_candidate.identity_binding import (
    candidate_identity_for_canonical_consumer,
)
from bilqis_mlx.learning.champions import Checkpoint
from bilqis_mlx.runtime.bamf_bundle import load_bamf_bundle, load_bamf_generation
from bilqis_mlx.runtime.bamf_operator.championship import _accepted_ancestor
from bilqis_mlx.runtime.championship.checkpoint import (
    OptionalChampionshipCheckpointUnavailable,
)
from bilqis_mlx.runtime.tests.custody.bamf_bundle.cold_resume_probe import (
    continue_generation,
)
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import (
    candidate, parent_state, publish_candidate, shape_patch,
)
import bilqis_mlx.runtime.mlx_checkpoint as mlx_checkpoint


def _factory_bound_candidate(state):
    bundle = candidate(state)
    graph = {"fixture": "championship-accepted-ancestor"}
    graph_sha256 = hashlib.sha256(json.dumps(
        graph, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False).encode()).hexdigest()
    features = dict(bundle.compiler_features)
    features.update({
        "factory_release_sha256": "8" * 64,
        "factory_semantic_catalog_sha256": "9" * 64,
        "factory_semantic_graph_sha256": graph_sha256,
        "factory_semantic_catalog": graph,
        "factory_grade_ids": ["A"],
    })
    return replace(bundle, compiler_features=features)


class ChampionshipAcceptedAncestorTests(unittest.TestCase):
    def _published_chain(self, run):
        with shape_patch(), patch.object(mlx_checkpoint, "assert_headroom"):
            publish_candidate(run, _factory_bound_candidate(parent_state()))
        first = continue_generation(run)
        with shape_patch():
            generation_one = load_bamf_generation(run / "bamf-state.json")
        first_manifest = first["published"]["manifest_sha256"]
        second = continue_generation(run)
        second_manifest = second["published"]["manifest_sha256"]
        third = continue_generation(run)
        with shape_patch():
            generation_three = load_bamf_generation(run / "bamf-state.json")
        pointer = json.loads((run / "bamf-state.json").read_text())
        self.assertEqual(pointer["manifest_sha256"], third["published"]["manifest_sha256"])
        return generation_one, generation_three, first_manifest, second_manifest, pointer

    def _checkpoint_context(self, generation_one, pointer):
        checkpoint = Checkpoint(
            candidate_identity_for_canonical_consumer(generation_one.retained_state),
            "bamf-generations/1",
            generation_one.retained_state.optimizer_step,
            True,
        )
        cache = type("Cache", (), {
            "accepted_manifest_sha256": pointer["manifest_sha256"],
        })()
        return checkpoint, cache

    def _assert_optional_absence(self, run, generation_three, cache, checkpoint,
                                 first_manifest, tensor_digest):
        plane = data_plane()
        plane.require_file_object(tensor_digest).unlink()
        with shape_patch(), self.assertRaises(BilqisError):
            load_bamf_bundle(
                run / "bamf-bundles" / first_manifest,
                expected_manifest_sha256=first_manifest)
        with shape_patch(), self.assertRaises(
                OptionalChampionshipCheckpointUnavailable) as raised:
            _accepted_ancestor(run, generation_three, cache, checkpoint)
        unavailable = raised.exception
        self.assertEqual(unavailable.checkpoint_sha256, checkpoint.sha256)
        self.assertEqual(unavailable.generation_locator, checkpoint.filename)
        self.assertEqual(unavailable.optimizer_step, checkpoint.optimizer_step)
        self.assertEqual(unavailable.tensor_object_sha256, tensor_digest)
        self.assertEqual(unavailable.accepted_manifest_sha256, first_manifest)
        self.assertEqual(len(unavailable.factory_semantic_graph_sha256), 64)

    def _assert_identity_mismatches_fail_closed(self, run, generation_three,
                                                cache, checkpoint):
        incompatible_extents = replace(
            generation_three.extents, factor_map_digest="5" * 64)
        with shape_patch(), self.assertRaises(BilqisError):
            _accepted_ancestor(
                run, replace(generation_three, extents=incompatible_extents),
                cache, checkpoint)

        incompatible_features = dict(generation_three.compiler_features)
        incompatible_features["factory_release_sha256"] = "6" * 64
        with shape_patch(), self.assertRaises(BilqisError):
            _accepted_ancestor(
                run, replace(generation_three, compiler_features=incompatible_features),
                cache, checkpoint)

    def _assert_present_invalid_and_bad_locator_fail_closed(
            self, tmp, run, generation_three, cache, checkpoint, tensor_digest):
        tensor_path = data_plane().file_object_destination(tensor_digest)
        tensor_path.write_bytes(b"corrupt tensor payload")
        with shape_patch(), self.assertRaises(BilqisError):
            _accepted_ancestor(run, generation_three, cache, checkpoint)
        tensor_path.unlink()

        symlink_target = Path(tmp) / "not-the-tensor.safetensors"
        symlink_target.write_bytes(b"not the tensor")
        tensor_path.symlink_to(symlink_target)
        with shape_patch(), self.assertRaises(BilqisError):
            _accepted_ancestor(run, generation_three, cache, checkpoint)
        tensor_path.unlink()

        for locator in ("bamf-generations/99", "bamf-generations/01"):
            tampered = Checkpoint(
                checkpoint.sha256, locator, checkpoint.optimizer_step, True)
            with shape_patch(), self.assertRaises(BilqisError):
                _accepted_ancestor(run, generation_three, cache, tampered)

    def test_cold_b13_chain_reopens_exact_historical_championship_checkpoint(self):
        with TemporaryDirectory() as tmp, patch.dict(
                os.environ, {"BILQIS_DATA_PLANE": str(Path(tmp) / "plane.sqlite3")}):
            run = Path(tmp) / "run"
            (generation_one, generation_three, first_manifest,
             second_manifest, pointer) = self._published_chain(run)
            # Retired intermediate tensor bytes are not a prerequisite for
            # reopening the still-owned championship checkpoint.
            plane = data_plane()
            manifests = [json.loads(plane.get_node(digest)) for digest in (
                first_manifest, second_manifest, pointer["manifest_sha256"])]
            tensors = [manifest["tensors"]["object_sha256"] for manifest in manifests]
            self.assertNotIn(tensors[1], (tensors[0], tensors[2]))
            plane.require_file_object(tensors[1]).unlink()

            checkpoint, cache = self._checkpoint_context(generation_one, pointer)
            with shape_patch():
                reopened, manifest_sha256 = _accepted_ancestor(
                    run, generation_three, cache, checkpoint)
            self.assertEqual(reopened.generation, 1)
            self.assertEqual(manifest_sha256, first_manifest)
            self.assertEqual(
                candidate_identity_for_canonical_consumer(reopened.retained_state),
                checkpoint.sha256)

            self._assert_optional_absence(
                run, generation_three, cache, checkpoint, first_manifest, tensors[0])
            self._assert_identity_mismatches_fail_closed(
                run, generation_three, cache, checkpoint)
            self._assert_present_invalid_and_bad_locator_fail_closed(
                tmp, run, generation_three, cache, checkpoint, tensors[0])


if __name__ == "__main__":
    unittest.main()
