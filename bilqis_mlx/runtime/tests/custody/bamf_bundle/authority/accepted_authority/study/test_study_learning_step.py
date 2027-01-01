"""Actual native one-step paired synthetic private B.NOT learning witness."""
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.bootstrap_assets import ATLAS_BUNDLE_ID, ATLAS_RELEASE_SHA256, ATLAS_ROOT, ATLAS_SOURCE_BUNDLE_ID
from bilqis_mlx.data_plane import close_data_planes, data_plane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.factory.live_answers import live_answer_registry
from bilqis_mlx.runtime.accelerator_work_units import C08_EQUIVALENCE_ATOL
from bilqis_mlx.runtime.atlas_study_provenance import BamfStudyStepProvenance, _select_disjoint_study_rows, require_private_study_step
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.staging import _METADATA_ALLOWANCE
from bilqis_mlx.runtime.bamf_bundle.publication.study import readonly_semantic, readonly_stage, readonly_source
from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_runtime import require_private_study_runtime
from bilqis_mlx.runtime.bamf_bundle.records import canonical, sha
from bilqis_mlx.runtime.bamf_bundle.source_authority_custody import HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN
from bilqis_mlx.runtime.bamf_bundle.source_authority_custody.currentness import (
    bind_source_authority_currentness, require_source_authority_currentness,
)
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.disk import FILE_AND_DATABASE_WRITE_COPIES, assert_headroom
from bilqis_mlx.runtime.disk_budget import BOUNDED_IMAGE_ENV
from bilqis_mlx.runtime.tests.capability.factory.retention.factory_retention_live_support import live_factory_context
from bilqis_mlx.runtime.tests.capability.factory.retention.live.owner_live_generation_support import _initialize_generation
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import host_source_authority_patch
from bilqis_mlx.runtime.tests.test_atlas_revalidation import AUTHORITY
from bilqis_mlx.semantics.atlas.snapshot import AtlasArtifactSelection, load_fresh_pinned_atlas_snapshot
from . import test_study_stage
from .peer_fixture_support import establish_measured_peer, fixture_peer_host_registry
from .readonly_target_cold_fixture import PROTECTED_PEER_FIXTURE_RATE


class PrivateStudyLearningTests(TestCase):
    _allocation=test_study_stage.NumericalStudyStageTests._allocation

    def _prepare_closed_stage(self,root,source_root,repo,*,measured_peer=False):
        standalone,_=live_factory_context(repo,source_root,answer_registry=live_answer_registry(),full_boolean=True)
        atlas=AtlasArtifactSelection(str(ATLAS_ROOT/ATLAS_BUNDLE_ID),ATLAS_BUNDLE_ID,
                                     ATLAS_RELEASE_SHA256,ATLAS_SOURCE_BUNDLE_ID)
        snapshot=load_fresh_pinned_atlas_snapshot(atlas)
        run=root/"donor"
        parent,_cache,context=_initialize_generation(run,standalone,snapshot,atlas.path,**({"run_seed":993} if measured_peer else {}))
        if measured_peer:
            parent=establish_measured_peer(root,run,parent,context,atlas)
        tip=read_protected_accepted_authority_tip(parent.run_id)
        self.root,self.run,self.plane=root,run,data_plane()
        with bamf_operator_lock(run):
            pass
        close_data_planes()
        args=dict(atlas_root=ATLAS_ROOT,vendor_root=source_root,
                  expected_manifest_sha256=tip.manifest_sha256,expected_acceptance_sha256=tip.acceptance_sha256,
                  max_checkpoints=2,max_metadata_bytes=64*1024**2,max_tensor_file_bytes=1_000_000_000,
                  max_semantic_payload_bytes=128_000_000,max_rows=6)
        metadata_args={k:v for k,v in args.items() if k!="max_rows"}
        target,self.policy_panel=readonly_semantic.inspect_quiescent_study_fixed_policy_metadata(
            run,root/"source.sqlite3",max_policy_rows=32,**metadata_args)
        self.assertEqual(self.policy_panel.cohorts[0],target.cohort)
        self.assertLessEqual(self.policy_panel.row_count,32)
        locks={k:args[k] for k in ("expected_manifest_sha256","expected_acceptance_sha256","max_checkpoints",
                                  "max_metadata_bytes","max_tensor_file_bytes")}
        with readonly_source._locked_quiescent_study_source(run,root/"source.sqlite3",retain_payload=True,**locks) as capture:
            transfer,_=readonly_stage._current_payload(capture)
        required=FILE_AND_DATABASE_WRITE_COPIES*(sum(i.bytes for i in transfer.current_bundle_dependencies)
                   +sum(i.bytes for i in target.run_feature_dependencies))+_METADATA_ALLOWANCE
        self.assertLessEqual(required,4_000_000_000)
        arm=root/"arm";arm.mkdir()
        def unit_distinct(run_dir,database,destination):
            self.assertEqual((run_dir,database,destination),(run,root/"source.sqlite3",arm))
        def unit_headroom(path,*,required_bytes=0,reserve_gib=100.):
            self.assertGreaterEqual(reserve_gib,100.)
            with patch.dict(os.environ):
                os.environ.pop(BOUNDED_IMAGE_ENV,None)
                return assert_headroom(path,required_bytes=required_bytes,reserve_gib=0.)
        with self._allocation(arm,ceiling=required) as bounded, patch.object(
                readonly_stage,"_require_distinct_source_paths",side_effect=unit_distinct), patch.object(
                readonly_stage,"assert_headroom",side_effect=unit_headroom):
            # Exact complete fixed-policy pin is revalidated under the source
            # lock before any allocation consumption/numerical payload write.
            with patch.object(readonly_stage,"_write_payload") as write_payload:
                with self.assertRaises(BilqisError):
                    readonly_stage.prepare_quiescent_private_target_study_stage(
                        run,root/"source.sqlite3",arm,allocation=bounded,**args,
                        expected_target_sha256=sha(canonical(asdict(target))),
                        expected_dependencies_sha256=sha(canonical(tuple(asdict(i) for i in transfer.current_bundle_dependencies))),
                        max_policy_rows=self.policy_panel.row_count,expected_policy_panel_sha256="0"*64)
                write_payload.assert_not_called()
                self.assertEqual(bounded.consumed,[False])
            stage=readonly_stage.prepare_quiescent_private_target_study_stage(
                run,root/"source.sqlite3",arm,allocation=bounded,**args,
                expected_target_sha256=sha(canonical(asdict(target))),
                expected_dependencies_sha256=sha(canonical(tuple(asdict(i) for i in transfer.current_bundle_dependencies))),
                max_policy_rows=self.policy_panel.row_count,expected_policy_panel_sha256=self.policy_panel.digest)
        return stage

    def _arm(self,stage,rate,*,protected_peer=False):
        env={**os.environ,"BILQIS_DATA_PLANE":str(stage.numerical_stage.data_plane_path),"PYTHONHASHSEED":"0"}
        env.pop(BOUNDED_IMAGE_ENV,None)
        command=[sys.executable,"-B","-m",__package__+".readonly_target_cold_fixture",
                 json.dumps(asdict(stage),default=str),
                 "protected-peer-arm" if protected_peer else "study-arm",str(rate),
                 str(self.policy_panel.row_count),self.policy_panel.digest]
        cold=subprocess.run(command,env=env,text=True,capture_output=True,timeout=120)
        self.assertEqual(cold.returncode,0,cold.stderr)
        result=json.loads(cold.stdout.splitlines()[-1])
        self.assertTrue(result["protected_empty"])
        return result["score"]

    def test_native_paired_synthetic_step(self):
        repo=Path(__file__).resolve().parents[8]
        source_root=repo/"vendor/legacy-v16"
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with patch.dict(os.environ,{"BILQIS_DATA_PLANE":str(root/"source.sqlite3")}),host_source_authority_patch(AUTHORITY):
                try:
                    stage=self._prepare_closed_stage(root,source_root,repo)
                    nominal=self._arm(stage,8e-5)
                    reduced=self._arm(stage,4e-5)
                    repeat=self._arm(stage,8e-5)
                    self._assert_matched(nominal,reduced,repeat)
                finally:
                    close_data_planes()

    def test_peer_fixture_currentness_rejects_registry_replacement(self):
        frontier = {"source_authority_registry_origin": HOST_SYSTEM_SOURCE_AUTHORITY_ORIGIN,
                    "source_authority_registry": AUTHORITY.to_record(),
                    "source_authority_registry_sha256": AUTHORITY.digest}
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with fixture_peer_host_registry(root):
                witness = bind_source_authority_currentness(root, frontier, AUTHORITY)
                self.assertEqual(
                    require_source_authority_currentness(witness, root, frontier, AUTHORITY),
                    AUTHORITY)
                registry = root / "fixture-account/.entif-ai/bilqis/source-authority-registry.json"
                self.assertFalse((registry.parent / "source-authority-signer.json").exists())
                replacement = registry.with_suffix(".new")
                replacement.write_bytes(registry.read_bytes())
                replacement.chmod(0o600)
                replacement.replace(registry)
                with self.assertRaises(BilqisError) as caught:
                    require_source_authority_currentness(witness, root, frontier, AUTHORITY)
                self.assertEqual(caught.exception.context["reason"],
                                 "BAMF_C09_SOURCE_AUTHORITY_TRUST_ROOT_MISMATCH")

    def test_native_fixed_policy_protected_peer(self):
        repo=Path(__file__).resolve().parents[8]
        source_root=repo/"vendor/legacy-v16"
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with patch.dict(os.environ,{"BILQIS_DATA_PLANE":str(root/"source.sqlite3")}),fixture_peer_host_registry(root):
                try:
                    stage=self._prepare_closed_stage(root,source_root,repo,measured_peer=True)
                    self.assertIn("B.IDBOOLOPS",[cohort.capability_id for cohort in self.policy_panel.cohorts[1:]])
                    from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_runtime import _qualified_private_study_runtime
                    with self.assertRaises(BilqisError) as ordinary_refusal:
                        with _qualified_private_study_runtime(
                                stage,each=4,steps=1,rate=PROTECTED_PEER_FIXTURE_RATE,
                                memory_cap=11993696174,max_policy_rows=self.policy_panel.row_count,
                                expected_policy_panel_sha256=self.policy_panel.digest):
                            self.fail("ordinary study admitted fixture rate")
                    self.assertEqual(ordinary_refusal.exception.context["reason"],
                                     "BAMF_STUDY_RUNTIME_SCOPE_INVALID")
                    arm=self._arm(stage,PROTECTED_PEER_FIXTURE_RATE,protected_peer=True)
                    evidence=arm["fixed_policy"]
                    self.assertEqual(evidence["panel"]["source_checkpoint_sha256"],stage.target.source.checkpoint_sha256)
                    step, = arm["step_witnesses"]
                    self.assertEqual((step["actual_learning_rate"],step["update_steps"]),
                                     (PROTECTED_PEER_FIXTURE_RATE,1))
                    self.assertNotEqual(arm["numerical"]["raw_optimizer_snapshot_sha256"],
                                        arm["terminal_optimizer_sha256"])
                    self.assertNotEqual(evidence["parent_generation_sha256"],
                                        evidence["candidate_generation_sha256"])
                    self.assertIn("B.NOT",evidence["unmeasured_capabilities"])
                    target, before, after, total = evidence["outcome_scores"][0]
                    self.assertEqual((target,total),("B.NOT",6))
                    self.assertEqual(before,after)
                    self.assertEqual(len(step["supervision"]),4)
                    self.assertTrue(all(row["unmasked"] and row["positive_answer_decisions"]==1
                                        for row in step["supervision"]))
                    self.assertIn("B.IDBOOLOPS",evidence["evaluated_capabilities"],
                                  json.dumps({"evidence":evidence,"step_witnesses":arm["step_witnesses"]},sort_keys=True))
                    self.assertIn("B.IDBOOLOPS",evidence["measured_capabilities"])
                    self.assertIsNotNone(evidence["protected_assessment_sha256s"])
                    self.assertEqual(evidence["candidate_target_margins"],arm["terminal_margins"])
                    print("SYNTHETIC_NATIVE_PROTECTED_POLICY",json.dumps(evidence,sort_keys=True))
                finally:
                    close_data_planes()

    def _assert_matched(self,a,b,repeat):
        self.assertEqual(a["study_identity"],b["study_identity"])
        for result in (a,b,repeat):
            evidence=result["fixed_policy"]
            self.assertEqual(evidence["panel"],a["fixed_policy"]["panel"])
            self.assertEqual(evidence["mastery_debt_min_utility"],.05)
            self.assertEqual(evidence["candidate_target_margins"],result["terminal_margins"])
            self.assertEqual(evidence["candidate_generation_sha256"],result["terminal_generation_sha256"])
            self.assertEqual(evidence["target_assessment_sha256s"][1],result["terminal_assessment_sha256"])
            self.assertEqual(tuple(evidence["evaluated_capabilities"]),("B.NOT",))
            self.assertEqual(evidence["outcome_scores"][0][2:], [result["terminal_correct"],result["terminal_total"]])
            self.assertIsNone(evidence["protected_assessment_sha256s"])
            self.assertEqual(evidence["unmeasured_capabilities"],["B.NOT"])
        self.assertEqual(a["numerical"]["raw_optimizer_snapshot_sha256"],b["numerical"]["raw_optimizer_snapshot_sha256"])
        self.assertEqual(a["numerical"]["raw_optimizer_snapshot_sha256"],repeat["numerical"]["raw_optimizer_snapshot_sha256"])
        sa,sb,sr=(result["step_witnesses"][0] for result in (a,b,repeat))
        self.assertEqual((sa["actual_learning_rate"],sb["actual_learning_rate"]),(8e-5,4e-5))
        for key in ("ordered_row_ids","source_rows_sha256","delivered_content_sha256","input_generation_sha256",
                    "source_seed","optimizer_step_seed","supervision","plan_sha256","parent_rows_sha256","memory_cap","resource_groups"):
            self.assertEqual(sa[key],sb[key])
            self.assertEqual(sa[key],sr[key])
        self.assertTrue(all(x["unmasked"] and x["positive_answer_decisions"]==1
                            and x["logical_batch_weight"]==.25 for x in sa["supervision"]))
        self.assertEqual(sa["update_steps"],1);self.assertEqual(sb["update_steps"],1)
        print("SYNTHETIC_NATIVE_REPEAT_CENSUS",json.dumps([
            {"rate":result["step_witnesses"][0]["actual_learning_rate"],
             "loss":result["step_witnesses"][0]["mean_native_loss"],
             "raw_optimizer":result["terminal_optimizer_sha256"],
             "terminal_margins":result["terminal_margins"]} for result in (a,b,repeat)],sort_keys=True))
        self.assertNotEqual(a["terminal_optimizer_sha256"],b["terminal_optimizer_sha256"])
        # Exact starting model/AdamW and native delivery are required. Native
        # FP32 reduction can differ in low bits; as in C08 physical witness,
        # preserve both exact terminal hashes and separately bound observed
        # numerical repeatability. Do not require bitwise terminal equality.
        self.assertTrue(math.isclose(sa["mean_native_loss"],sr["mean_native_loss"],
                                     rel_tol=0.,abs_tol=C08_EQUIVALENCE_ATOL))
        for result in (a,b,repeat):
            self.assertEqual(len(result["terminal_margins"]),6)
            self.assertTrue(all(math.isfinite(x["true_minus_false"]) for x in result["terminal_margins"]))
        repetition=[];treatment=[]
        for first,lower,repeated in zip(a["terminal_margins"],b["terminal_margins"],repeat["terminal_margins"],strict=True):
            self.assertEqual((first["case_id"],first["gold"]),(lower["case_id"],lower["gold"]))
            self.assertEqual((first["case_id"],first["gold"],first["answer"]),
                             (repeated["case_id"],repeated["gold"],repeated["answer"]))
            self.assertTrue(math.isclose(first["true_minus_false"],repeated["true_minus_false"],
                                         abs_tol=2e-5,rel_tol=3e-5))
            repetition.append(abs(first["true_minus_false"]-repeated["true_minus_false"]))
            treatment.append(abs(first["true_minus_false"]-lower["true_minus_false"]))
        self.assertGreater(max(treatment),max(2e-5,10*max(repetition)))

    def test_balanced_disjoint_full_logical_batch_keeps_native_order(self):
        pool=tuple({"id":f"row{i}","gold":"TRUE" if i%2 else "FALSE","capability":"B.NOT"}
                   for i in range(42))
        episodes=tuple(f"episode{i}" for i in range(42))
        fixed=tuple(SimpleNamespace(row_id=f"different{i}",episode_id=episodes[i]) for i in range(6))
        rows=_select_disjoint_study_rows(pool, episodes, fixed, 32, target_capability_id="B.NOT")
        self.assertEqual(tuple(row["id"] for row in rows),tuple(f"row{i}" for i in range(6,38)))
        self.assertEqual(sum(row["gold"]=="TRUE" for row in rows),16)
        with self.assertRaises(BilqisError):
            _select_disjoint_study_rows(
                pool, episodes, fixed, 32, target_capability_id="B.OR")
        # Underfilled class must refuse, never shrink the study's logical batch.
        fixed=tuple(SimpleNamespace(row_id="other",episode_id=episodes[i]) for i in range(0,12,2))
        with self.assertRaises(BilqisError):
            _select_disjoint_study_rows(pool, episodes, fixed, 32, target_capability_id="B.NOT")

    def test_caller_minted_or_unscoped_study_refuses(self):
        with self.assertRaises(BilqisError):BamfStudyStepProvenance()
        forged=object.__new__(BamfStudyStepProvenance)
        with self.assertRaises(BilqisError):require_private_study_step(forged)
        with self.assertRaises(BilqisError):require_private_study_runtime(object())

    def test_private_study_refuses_ordinary_presentation_and_mixed_rows_before_binding(self):
        from bilqis_mlx.runtime import factory_candidate_microbatch, learning_diagnostics

        private = SimpleNamespace(study_provenance=object())
        ordinary = SimpleNamespace(study_provenance=None)
        cases = (
            (SimpleNamespace(compiled_rows=(private,), gradient_rows=(ordinary,)), False),
            (SimpleNamespace(compiled_rows=(private, ordinary)), False),
            (SimpleNamespace(compiled_rows=(private,)), True),
        )
        for prepared, observer_active in cases:
            with (self.subTest(prepared=prepared, observer_active=observer_active),
                  patch.object(learning_diagnostics, "active", return_value=observer_active),
                  patch.object(factory_candidate_microbatch, "_row_execution_inputs") as bind):
                with self.assertRaises(BilqisError):
                    factory_candidate_microbatch.execute_factory_logical_batch(
                        None, prepared, None, None, None, None, None)
                bind.assert_not_called()
        with patch.object(factory_candidate_microbatch, "_row_execution_inputs") as bind:
            with self.assertRaises(BilqisError):
                factory_candidate_microbatch.execute_factory_training_row(
                    None, private, None, None, None, None)
            bind.assert_not_called()

    def test_ordinary_prepared_batch_rejects_private_compiled_or_presented_rows(self):
        from bilqis_mlx.runtime import factory_training_bridge
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode

        private = SimpleNamespace(study_provenance=object())
        ordinary = SimpleNamespace(study_provenance=None)
        training = SimpleNamespace(rows=(SimpleNamespace(provenance=None),))
        with (evidence_mode(strict=False),
              patch.object(factory_training_bridge, "is_authenticated_generation_feature_context",
                           return_value=True)):
            for compiled, presented in (((private,), None), ((ordinary,), (private,))):
                with self.subTest(compiled=compiled, presented=presented):
                    with self.assertRaises(BilqisError):
                        factory_training_bridge.PreparedFactoryTrainingBatch(
                            training, compiled, (None,), object(), gradient_rows=presented)

    def test_private_delivery_requires_exact_owner_target_authority_before_binding(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_learning_step import _prepare_step

        context = SimpleNamespace(run_dir=None, require_bound_rows=lambda *_: self.fail("bound wrong target"))
        authority = SimpleNamespace(seed=17, each=1, capability_id="B.OR")
        scope = SimpleNamespace(provenance=SimpleNamespace(capability_id="B.NOT"))
        with self.assertRaises(BilqisError):
            _prepare_step(None, context, None, ({},), authority, scope, source_seed=17)

    def test_private_runtime_target_cannot_move_to_another_native_plan_target(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.study.learning.study_runtime import _require_runtime_target

        approved = SimpleNamespace(target_capability_id="B.NOT")
        other = SimpleNamespace(target_capability_id="B.OR")
        fixed = SimpleNamespace(capability_id="B.NOT")
        plan = SimpleNamespace(for_target=lambda identifier: approved if identifier == "B.NOT" else other)
        runtime = SimpleNamespace(
            plan=plan, target=approved, fixed=fixed,
            stage=SimpleNamespace(target=SimpleNamespace(cohort=fixed)),
            policy_panel=SimpleNamespace(cohorts=(fixed,)))
        _require_runtime_target(runtime)
        other_fixed = SimpleNamespace(capability_id="B.OR")
        runtime.target = other
        runtime.fixed = other_fixed
        runtime.policy_panel = SimpleNamespace(cohorts=(other_fixed,))
        with self.assertRaises(BilqisError):
            _require_runtime_target(runtime)
