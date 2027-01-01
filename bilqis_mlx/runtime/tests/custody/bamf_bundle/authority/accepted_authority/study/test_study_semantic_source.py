"""Synthetic accepted donor, actual repo-pinned A01 and native feature/Factory proof."""
from pathlib import Path
from dataclasses import replace
from tempfile import TemporaryDirectory
import os
import pickle
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.bootstrap_assets import (
    ATLAS_BUNDLE_ID, ATLAS_RELEASE_SHA256, ATLAS_ROOT, ATLAS_SOURCE_BUNDLE_ID,
)
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import issue_initial_foundation_feature_authority, publish_bamf_generation, publish_initial_generation
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.study import source
from bilqis_mlx.runtime.bamf_bundle.publication.study.panel import semantic_source
from bilqis_mlx.runtime.bamf_bundle.publication.study.contracts import StudySemanticSourceCapability
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import genesis_preparation
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.semantics.atlas.snapshot import (
    AtlasArtifactSelection, load_fresh_pinned_atlas_snapshot, load_pinned_atlas_snapshot,
    reuse_pinned_atlas_snapshot,
)


class SemanticStudySourceTests(TestCase):
    def test_native_pinned_atlas_and_factory_census_never_issue_accepted_feature_context(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            self.addCleanup(close_data_planes)
            with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(root / "source.sqlite3")}), host_source_authority_patch():
                atlas = AtlasArtifactSelection(str(ATLAS_ROOT / ATLAS_BUNDLE_ID), ATLAS_BUNDLE_ID,
                                                ATLAS_RELEASE_SHA256, ATLAS_SOURCE_BUNDLE_ID)
                features = issue_initial_foundation_feature_authority(atlas)
                run = root / "donor"
                pointer = publish_initial_generation(
                    run, genesis_preparation(run_id="study-semantic-donor", foundation_features=features),
                    reserve_gib=0.)
                checkpoint = read_protected_accepted_authority_tip("study-semantic-donor")
                plane = data_plane()
                original_pointer = (run / "bamf-state.json").read_bytes()
                original_journal = (run / "events.jsonl").read_bytes()
                try:
                    with bamf_operator_lock(run) as owner, source.qualify_existing_study_source(
                            run, expected_manifest_sha256=pointer["manifest_sha256"],
                            expected_checkpoint_sha256=checkpoint.digest, operator_custody=owner,
                            source_plane=plane, max_checkpoints=2, max_payload_bytes=1_000_000_000) as (numeric, token):
                        cached = replace(features.snapshot, active_set_sha256="0" * 64)
                        with reuse_pinned_atlas_snapshot(atlas, cached), patch(
                                "bilqis_mlx.runtime.bamf_bundle.feature.current_authority._issue_checkpoint_feature_context",
                                side_effect=AssertionError("no accepted generation context in study")):
                            self.assertIs(load_pinned_atlas_snapshot(atlas), cached)
                            with semantic_source.qualify_existing_study_semantic_source(
                                    token, permitted_atlas_root=ATLAS_ROOT, max_semantic_payload_bytes=128_000_000) as (witness, semantic_token):
                                self.assertEqual(witness.source, numeric)
                                self.assertEqual(witness.atlas_identity, atlas.identity)
                                self.assertEqual(witness.feature_sha256, features.features.digest)
                                self.assertEqual(witness.factory_release_sha256, checkpoint.factory_release_sha256)
                                self.assertEqual(witness.active_set_sha256, features.snapshot.active_set_sha256)
                                self.assertEqual({item.identifier for item in witness.atlas_dependencies},
                                                 {"manifest.json", "atlas.json", "concepts.jsonl", "relations.jsonl", "held.jsonl"})
                                self.assertTrue(all(item.role == "run-file" for item in witness.run_feature_dependencies))
                                self.assertFalse(any("bamf-state.json" in item.identifier or "bamf-bundles" in item.identifier
                                                     for item in witness.run_feature_dependencies))
                                with self.assertRaises(BilqisError) as refusal:
                                    publish_bamf_generation(run, semantic_token, reserve_gib=0.)
                                self.assertEqual(refusal.exception.context["reason"], "BAMF_STUDY_PUBLICATION_FORBIDDEN")
                                with self.assertRaises(BilqisError):
                                    pickle.dumps(semantic_token)
                            with self.assertRaises(BilqisError):
                                semantic_source.require_current_study_semantic_source(semantic_token)
                            with self.assertRaises(BilqisError):
                                semantic_source.require_current_study_semantic_source(object.__new__(StudySemanticSourceCapability))
                            with self.assertRaises(BilqisError), semantic_source.qualify_existing_study_semantic_source(
                                    token, permitted_atlas_root=ATLAS_ROOT, max_semantic_payload_bytes=1):
                                self.fail("unbounded semantic payload admitted")
                            other = root / "other-atlas"
                            other.mkdir()
                            escaped = other / ATLAS_BUNDLE_ID
                            escaped.symlink_to(ATLAS_ROOT / ATLAS_BUNDLE_ID, target_is_directory=True)
                            with self.assertRaises(BilqisError), semantic_source.qualify_existing_study_semantic_source(
                                    token, permitted_atlas_root=other, max_semantic_payload_bytes=128_000_000):
                                self.fail("escaped Atlas pin admitted")
                    self.assertEqual((run / "bamf-state.json").read_bytes(), original_pointer)
                    self.assertEqual((run / "events.jsonl").read_bytes(), original_journal)
                    self.assertEqual(read_protected_accepted_authority_tip("study-semantic-donor"), checkpoint)
                finally:
                    close_data_planes()


    def test_fresh_pin_rejects_unregistered_in_process_snapshot(self):
        from bilqis_mlx.runtime.tests.custody.bamf_bundle.genesis_authority_fixtures import frozen_snapshot
        unregistered = AtlasArtifactSelection("/fixture/not-an-admitted-atlas", "e" * 64, "d" * 64, "f" * 64)
        cached = frozen_snapshot(unregistered)
        with reuse_pinned_atlas_snapshot(unregistered, cached):
            self.assertIs(load_pinned_atlas_snapshot(unregistered), cached)
            with self.assertRaises((BilqisError, ValueError)):
                load_fresh_pinned_atlas_snapshot(unregistered)
