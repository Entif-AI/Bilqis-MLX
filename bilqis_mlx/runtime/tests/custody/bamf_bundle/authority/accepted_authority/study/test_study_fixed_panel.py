"""Actual repo-pinned A01+Factory synthetic B.NOT fixed source panel parity."""
from pathlib import Path
from dataclasses import asdict
import json
import math
import subprocess
import sys
from tempfile import TemporaryDirectory
import os
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.bootstrap_assets import ATLAS_BUNDLE_ID, ATLAS_RELEASE_SHA256, ATLAS_ROOT, ATLAS_SOURCE_BUNDLE_ID
from bilqis_mlx.data_plane import DataPlane, close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.factory.live_answers import live_answer_registry
from bilqis_mlx.runtime.bamf_bundle import publish_bamf_generation, authenticate_bamf_execution_feature_context
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.study import source, readonly_semantic, readonly_stage
from bilqis_mlx.runtime.bamf_bundle.publication.study.panel import fixed_panel, semantic_source, panel_staging
from bilqis_mlx.runtime.bamf_bundle.publication.study.panel.panel_scoring import _target_observation
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_bundle.publication.study.contracts import StudyFixedPanelCapability
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom
from bilqis_mlx.runtime.bamf_bundle.publication.clone.staging import _METADATA_ALLOWANCE
from bilqis_mlx.runtime.bamf_bundle.records import canonical, sha
from bilqis_mlx.runtime.tests.custody.data_plane.inspection.test_quiescent_reader import _fingerprint
from . import test_study_stage
from bilqis_mlx.runtime.factory_retention_owner import bind_current_retention_protection_plan, bind_current_retention_source_rows
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.runtime.tests.capability.factory.retention.factory_retention_live_support import live_factory_context
from bilqis_mlx.runtime.tests.capability.factory.retention.live.owner_live_generation_support import _initialize_generation
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY
from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactSelection, load_fresh_pinned_atlas_snapshot


class StudyFixedPanelTests(TestCase):
    _allocation = test_study_stage.NumericalStudyStageTests._allocation

    def _cold_panel(self, stage, *, mode=None):
        env = {**os.environ, "BILQIS_DATA_PLANE": str(stage.numerical_stage.data_plane_path)}
        env.pop(BOUNDED_IMAGE_ENV, None)
        command = [sys.executable, "-B", "-m",
                   "bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.study.panel_cold_fixture",
                   json.dumps(asdict(stage), default=str)]
        if mode is not None:
            command.append(mode)
        return subprocess.run(command, env=env, text=True, capture_output=True, timeout=90)

    def _stage_exact_panel(self, arm, numeric, semantic, graph, panel, panel_token):
        # Canonical B01 geometry is intentionally not a toy.
        # Derive the fixture's ceiling from the selected
        # native objects, with an independent finite cap.
        payload_bytes = (sum(item.bytes for item in numeric.current_bundle_dependencies)
                         + sum(item.bytes for item in (*semantic.run_feature_dependencies,
                                                      *semantic.atlas_dependencies))
                         + len(canonical(graph)))
        required = FILE_AND_DATABASE_WRITE_COPIES * payload_bytes + _METADATA_ALLOWANCE
        self.assertLessEqual(required, 4_000_000_000)
        with self._allocation(arm, ceiling=required - 1) as bounded:
            with self.assertRaises(BilqisError) as refused:
                panel_staging.prepare_private_panel_study_stage(panel_token, arm, allocation=bounded)
            self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
            self.assertEqual(bounded.consumed, [False])
            self.assertFalse(any(arm.iterdir()))
        with self._allocation(arm, ceiling=required) as bounded:
            staged = panel_staging.prepare_private_panel_study_stage(panel_token, arm, allocation=bounded)
            self.assertEqual(bounded.consumed, [True])
            self.assertEqual(staged.panel, panel)
            self.assertEqual(staged.numerical_stage.required_staging_bytes, required)
        return staged

    def _native_target_score(self, staged, parent, context, native_plan, native_rows, atlas):
        fixed = next(item for item in staged.panel.cohorts if item.capability_id == "B.NOT")
        _capability, seed, rows = next(item for item in native_rows if item[0] == "B.NOT")
        self.assertEqual(fixed.seed, seed)
        with fixed_panel._vendor_import_scope(context.source_root), evidence_mode(strict=True):
            auth = authenticate_bamf_execution_feature_context(parent, atlas.path, context.run_dir)
            return _target_observation(context, parent, atlas.path, auth, rows, fixed,
                                       native_plan, native_plan.for_target("B.NOT"))

    def _assert_cold_panel(self, staged, native_plan, native_score):
        cold = self._cold_panel(staged, mode="score-target")
        self.assertEqual(cold.returncode, 0, cold.stderr)
        observed = json.loads(cold.stdout.splitlines()[-1])
        self.assertTrue(observed["protected_empty"])
        self.assertEqual(observed["score"], json.loads(json.dumps(asdict(native_score))))
        self.assertEqual(observed["score"]["total"], 6)
        telemetry = dict(observed["score"]["launch_telemetry"])
        self.assertGreater(telemetry["shared_backbone_launches"] + telemetry["scalar_neural_launches"], 0)
        self.assertEqual(observed["receipt"]["feature_sha256"], staged.panel.semantic_source.feature_sha256)
        self.assertEqual(observed["receipt"]["panel"]["protection_plan_sha256"], native_plan.digest)
        self.assertEqual(observed["receipt"]["panel"]["cohorts"], json.loads(json.dumps(asdict(staged.panel)["cohorts"])))
        self.assertEqual(observed["receipt"]["numerical"]["raw_optimizer_snapshot_sha256"],
                         staged.numerical_stage.source.raw_optimizer_snapshot_sha256)
        refused = self._cold_panel(staged, mode="numeric-only")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("BAMF_STUDY_PUBLICATION_FORBIDDEN", refused.stderr)
        numeric_manifest = (staged.numerical_stage.root / "numerical" / "bamf-bundles"
                            / staged.numerical_stage.source.manifest_sha256 / "manifest.json")
        prior_bytes = numeric_manifest.read_bytes()
        refused = self._cold_panel(staged, mode="numeric-drift")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("BAMF_CLONE_PAYLOAD_DEPENDENCY_DRIFT", refused.stderr)
        numeric_manifest.write_bytes(prior_bytes)
        graph_path = staged.numerical_stage.root / "semantic" / "source-graph.json"
        graph_path.write_bytes(graph_path.read_bytes() + b" ")
        refused = self._cold_panel(staged)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("BAMF_STUDY_SEMANTIC_STAGE_REQUIRED", refused.stderr)

    def _assert_closed_source_target(self, run, root, source_root, tip, panel, semantic):
        # All source-model and DataPlane authority is closed before this
        # separately bound exact metadata/semantic/target-row census.
        with bamf_operator_lock(run):
            pass
        close_data_planes()
        before = _fingerprint(root)
        args = dict(atlas_root=ATLAS_ROOT, vendor_root=source_root,
                    expected_manifest_sha256=tip.manifest_sha256,
                    expected_acceptance_sha256=tip.acceptance_sha256,
                    max_checkpoints=2, max_metadata_bytes=64 * 1024**2,
                    max_tensor_file_bytes=1_000_000_000,
                    max_semantic_payload_bytes=128_000_000, max_rows=6)
        with patch.object(DataPlane, "__init__", side_effect=AssertionError("source DataPlane forbidden")):
            observed = readonly_semantic.inspect_quiescent_study_target_metadata(
                run, root / "source.sqlite3", **args)
            self.assertEqual(observed.source.checkpoint_sha256, tip.digest)
            self.assertEqual(observed.protection_plan_sha256, panel.protection_plan_sha256)
            self.assertEqual(observed.cohort, next(item for item in panel.cohorts
                                                   if item.capability_id == "B.NOT"))
            self.assertEqual(observed.atlas_identity, semantic.atlas_identity)
            self.assertEqual(observed.run_feature_dependencies, semantic.run_feature_dependencies)
            self.assertEqual(observed.atlas_dependencies, semantic.atlas_dependencies)
            with self.assertRaises(BilqisError) as refused:
                readonly_semantic.inspect_quiescent_study_target_metadata(
                    run, root / "source.sqlite3", **(args | {"max_semantic_payload_bytes": 1}))
            self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")
            with self.assertRaises(BilqisError):
                publish_bamf_generation(run, observed, reserve_gib=0.)
        self.assertEqual(_fingerprint(root), before)
        self._assert_closed_source_probe(run, root, args, observed, semantic)

    def _assert_closed_source_probe(self, run, root, args, expected, semantic):
        arm = root / "target-arm"
        arm.mkdir()
        before = {k:v for k,v in _fingerprint(root).items() if not k.startswith(arm.name + "/")}
        selected = sum(item.bytes for item in semantic.source.current_bundle_dependencies) + sum(
            item.bytes for item in expected.run_feature_dependencies)
        required = FILE_AND_DATABASE_WRITE_COPIES * selected + _METADATA_ALLOWANCE
        self.assertLessEqual(required, 4_000_000_000)

        def fixture_distinct(run_path, database, target):
            self.assertEqual((run_path, database, target), (run, root / "source.sqlite3", arm))
            self.assertFalse(target.is_relative_to(run_path))

        def fixture_headroom(path, *, required_bytes=0, reserve_gib=100.):
            self.assertGreaterEqual(reserve_gib, 100.)
            with patch.dict(os.environ):
                os.environ.pop(BOUNDED_IMAGE_ENV, None)
                return assert_headroom(path, required_bytes=required_bytes, reserve_gib=0.)

        with self._allocation(arm, ceiling=required) as bounded, patch.object(
                readonly_stage, "_require_distinct_source_paths", side_effect=fixture_distinct), patch.object(
                readonly_stage, "assert_headroom", side_effect=fixture_headroom):
            expected_deps=sha(canonical(tuple(asdict(item) for item in semantic.source.current_bundle_dependencies)))
            with self.assertRaises(BilqisError) as refused:
                readonly_stage.prepare_quiescent_private_target_study_stage(
                    run, root / "source.sqlite3", arm, allocation=bounded, **args,
                    expected_target_sha256="0"*64, expected_dependencies_sha256=expected_deps)
            self.assertEqual(refused.exception.context["reason"], "BAMF_STUDY_APPROVED_TARGET_DESCRIPTOR_DRIFT")
            self.assertEqual(bounded.consumed, [False])
            self.assertFalse(any(arm.iterdir()))
            staged = readonly_stage.prepare_quiescent_private_target_study_stage(
                run, root / "source.sqlite3", arm, allocation=bounded, **args,
                expected_target_sha256=sha(canonical(asdict(expected))), expected_dependencies_sha256=expected_deps)
            self.assertEqual(bounded.consumed, [True])
        self.assertEqual(staged.target, expected)
        self.assertEqual(staged.numerical_stage.required_staging_bytes, required)
        env = {**os.environ, "BILQIS_DATA_PLANE": str(staged.numerical_stage.data_plane_path)}
        env.pop(BOUNDED_IMAGE_ENV, None)
        call = [sys.executable, "-B", "-m", __package__ + ".readonly_target_cold_fixture",
                json.dumps(asdict(staged), default=str)]
        cold = subprocess.run(call, env=env, text=True, capture_output=True, timeout=90)
        self.assertEqual(cold.returncode, 0, cold.stderr)
        observed = json.loads(cold.stdout.splitlines()[-1])
        self.assertTrue(observed["protected_empty"])
        score = observed["score"]
        self.assertEqual(score["total"], 6)
        self.assertEqual(score["numerical"]["raw_optimizer_snapshot_sha256"], semantic.source.raw_optimizer_snapshot_sha256)
        self.assertEqual([item["case_id"] for item in score["margins"]], [item.row_id for item in expected.cohort.ordered_rows])
        self.assertEqual([item["gold"] for item in score["margins"]], [item.gold == "TRUE" for item in expected.cohort.ordered_rows])
        self.assertTrue(all(item["true_minus_false"] is not None and math.isfinite(item["true_minus_false"]) for item in score["margins"]))
        self.assertEqual(sum(item["answer"] == item["gold"] for item in score["margins"]), score["correct"])
        for item in score["margins"]:
            if item["true_minus_false"]!=0.:
                self.assertEqual(item["true_minus_false"]>0., item["answer"])
        refused = subprocess.run([*call, "numeric-only"], env=env, text=True, capture_output=True, timeout=30)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("BAMF_STUDY_SOURCE_NUMERICAL_IDENTITY_DRIFT", refused.stderr)
        self.assertEqual({k:v for k,v in _fingerprint(root).items() if not k.startswith(arm.name + "/")}, before)

    def test_b_not_native_fixed_panel_source_parity_no_scheduler_or_acceptance(self):
        repo = Path.cwd().resolve()
        source_root = repo / "vendor" / "legacy-v16"
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(root / "source.sqlite3")}), host_source_authority_patch(AUTHORITY):
                try:
                    standalone, _ = live_factory_context(repo, source_root, answer_registry=live_answer_registry(), full_boolean=True)
                    atlas = AtlasArtifactSelection(str(ATLAS_ROOT / ATLAS_BUNDLE_ID), ATLAS_BUNDLE_ID,
                                                    ATLAS_RELEASE_SHA256, ATLAS_SOURCE_BUNDLE_ID)
                    snapshot = load_fresh_pinned_atlas_snapshot(atlas)
                    run = root / "donor"
                    parent, cache, native_context = _initialize_generation(run, standalone, snapshot, atlas.path)
                    tip = read_protected_accepted_authority_tip(parent.run_id)
                    native_plan = bind_current_retention_protection_plan(native_context, parent, cache)
                    native_rows = bind_current_retention_source_rows(native_context, cache, "B.NOT")
                    pointer = (run / "bamf-state.json").read_bytes()
                    journal = (run / "events.jsonl").read_bytes()
                    self.root, self.run, self.plane = root, run, data_plane()
                    arm = root / "panel-arm"
                    arm.mkdir()
                    with bamf_operator_lock(run) as owner, source.qualify_existing_study_source(
                            run, expected_manifest_sha256=tip.manifest_sha256, expected_checkpoint_sha256=tip.digest,
                            operator_custody=owner, source_plane=data_plane(), max_checkpoints=2,
                            max_payload_bytes=1_000_000_000) as (_numeric, numeric_token):
                        with semantic_source.qualify_existing_study_semantic_source(
                                numeric_token, permitted_atlas_root=ATLAS_ROOT,
                                max_semantic_payload_bytes=128_000_000) as (semantic, semantic_token):
                            with fixed_panel.qualify_study_fixed_reference_panel(
                                    semantic_token, source_graph=standalone.graph, permitted_source_root=source_root,
                                    target_capability_id="B.NOT", max_rows=32) as (panel, panel_token):
                                self.assertEqual(panel.semantic_source, semantic)
                                self.assertEqual(panel.protection_plan_sha256, native_plan.digest)
                                target_plan = native_plan.for_target("B.NOT")
                                self.assertEqual(panel.protected_capabilities, target_plan.protected_capability_ids)
                                self.assertEqual(panel.evaluated_capabilities, target_plan.evaluated_capability_ids)
                                self.assertEqual(panel.rubric_sha256, native_plan.rubric_sha256)
                                self.assertEqual(panel.policy_epoch_sha256, native_plan.policy_epoch_sha256)
                                for actual, (capability, seed, rows) in zip(panel.cohorts, native_rows, strict=True):
                                    self.assertEqual((actual.capability_id, actual.seed), (capability, seed))
                                    self.assertEqual(actual.source_content_sha256, source_content_digest(rows))
                                    self.assertEqual(tuple(item.row_id for item in actual.ordered_rows),
                                                     tuple(row["id"] for row in rows))
                                with self.assertRaises(BilqisError):
                                    publish_bamf_generation(run, panel_token, reserve_gib=0.)
                                with self.assertRaises(BilqisError):
                                    fixed_panel.require_current_study_fixed_panel(object.__new__(StudyFixedPanelCapability))
                                staged = self._stage_exact_panel(
                                    arm, _numeric, semantic, standalone.graph, panel, panel_token)
                                with self.assertRaises(BilqisError):
                                    publish_bamf_generation(run, staged, reserve_gib=0.)
                            with self.assertRaises(BilqisError):
                                fixed_panel.require_current_study_fixed_panel(panel_token)
                            with self.assertRaises(BilqisError), fixed_panel.qualify_study_fixed_reference_panel(
                                    semantic_token, source_graph=native_context, permitted_source_root=source_root,
                                    target_capability_id="B.NOT", max_rows=32):
                                self.fail("accepted context instead of native-verified graph admitted")
                    native_score = self._native_target_score(staged, parent, native_context, native_plan, native_rows, atlas)
                    with self.assertRaises(BilqisError):
                        publish_bamf_generation(run, native_score, reserve_gib=0.)
                    self._assert_cold_panel(staged, native_plan, native_score)
                    self.assertEqual((run / "bamf-state.json").read_bytes(), pointer)
                    self.assertEqual((run / "events.jsonl").read_bytes(), journal)
                    self.assertEqual(read_protected_accepted_authority_tip(parent.run_id), tip)
                    self._assert_closed_source_target(run, root, source_root, tip, panel, semantic)
                finally:
                    close_data_planes()


    def test_foreign_cached_vendor_module_is_refused_without_import(self):
        import sys
        from types import SimpleNamespace
        root = Path.cwd().resolve() / "vendor" / "legacy-v16"
        with patch.dict(sys.modules, {"bilqis_logic": SimpleNamespace(__file__="/foreign/bilqis_logic/__init__.py")}):
            with self.assertRaises(BilqisError), fixed_panel._vendor_import_scope(root):
                self.fail("foreign vendor module admitted")
