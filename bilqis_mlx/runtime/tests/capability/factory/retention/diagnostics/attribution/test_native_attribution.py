"""Mounted native B.NOT source/route witness for a disposable uncommitted step."""
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS
import os
import math
import json
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import mlx.core as mx

from bilqis_mlx.runtime import learning_diagnostics as diag
from bilqis_mlx.runtime.trainer_resource_governor import governor_active, run_governed_command
from bilqis_mlx.runtime.memory_safety import TrainerMemoryPolicy
from bilqis_mlx.bootstrap_assets import ATLAS_MANIFEST
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_bundle.admission import derive_participation_inputs, bind_accepted_execution_cache
from bilqis_mlx.runtime.candidate.step_authority import bind_learning_first_step_authority
from bilqis_mlx.runtime.capability_retention import EvidenceKind, EvaluationCohort, case_census_digest, evaluate_capabilities
from bilqis_mlx.runtime.factory_complete_solver import factory_complete_solver, factory_evaluation_instruments
from bilqis_mlx.runtime.factory_candidate_components import _resource_plan
from bilqis_mlx.runtime.factory_candidate_microbatch import execute_factory_logical_batch
from bilqis_mlx.runtime.learning_step_attribution.scope import Attribution
from bilqis_mlx.runtime.learning_step_attribution.numerics import MAX_PROBE_SECONDS
from bilqis_mlx.runtime.learning_step_attribution.row_direction import SUM_ABS_TOLERANCE, SUM_REL_TOLERANCE
from bilqis_mlx.runtime.learning_step_attribution.refusal import RefusalReason, Unavailable
from bilqis_mlx.runtime.tests.capability.factory.retention.diagnostics.attribution.clock_fixture import native_probe_clock
from bilqis_mlx.learning._atlas_candidate.transaction import _begin_learning_first_candidate
from bilqis_mlx.learning._atlas_candidate.step import learning_first_candidate_step
from bilqis_mlx.runtime.tests.batch.factory import factory_training_bridge_support as support


class NativeAttributionFixture(support.FactoryTrainingBridgeFixture):
    requires_accepted_training_parent = True

    def setUp(self):
        if not governor_active():
            return  # The actual child native fixture owns a real external governor.
        assert ATLAS_MANIFEST.is_file()
        self.enterContext(patch.dict(os.environ, {"BILQIS_A01_ATLAS_BUNDLE": str(ATLAS_MANIFEST.parent)}))
        # Native full Boolean Factory profile, not a user checkpoint or source.
        self.enterContext(patch.object(support, "live_factory_context", partial(support.live_factory_context, full_boolean=True)))
        super().setUp()

    def test_actual_native_route_and_optimizer_unchanged_with_attribution(self):
        if not governor_active():
            with TemporaryDirectory(prefix="native-attribution-") as root:
                env = {**os.environ, "TMPDIR": root, "BILQIS_TRAINER_MEMORY_CEILING_GIB": "11"}
                result = run_governed_command([sys.executable, "-B", "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", str(Path(__file__).resolve())],
                    policy=TrainerMemoryPolicy.from_environment(11., default_sample_ms=500), env=env)
                self.assertEqual((result.status, result.returncode), ("EXITED", 0))
            return
        with evidence_mode(strict=False):
            cache = bind_accepted_execution_cache(Path(self.training_root.name))
            self.generation = bind_learning_first_step_authority(cache, self.candidate, None, self.context)
            rows, prepared = self.prepare("B.NOT", 37129, 6)
            plan, _ = _resource_plan(prepared, self.candidate, None)
            self.assertEqual(plan.groups, (tuple(range(6)),))
            instruments = factory_evaluation_instruments(self.context, self.candidate, str(self.artifact), rows,
                                                        seed=37129, each=6, authenticated=self.feature_context)
            cases = tuple(item.case for item in instruments)
            groups = tuple(sorted({(case.capability_id, case.group_id) for case in cases}))
            cohort = EvaluationCohort(EvidenceKind.FRESH_TARGET, cases, groups, "a"*64, "b"*64,
                                      self.context.release.release_sha256, "c"*64, (), (), case_census_digest(cases))
            solver, generation = factory_complete_solver(self.context, self.candidate, str(self.artifact), instruments,
                                                         authenticated=self.feature_context, execution_cache=cache)
            with patch.dict(os.environ, {"BILQIS_BNOT_STEP_ATTRIBUTION":"1"}), diag.session(Path(self.training_root.name), enabled=True), diag.candidate():
                with diag.target("parent", cohort, generation):
                    assessment = evaluate_capabilities(solver, cohort, generation)
                parent_margins = tuple(diag._paired_margin(diag._ATTEMPT.get(), "parent", assessment,
                                       case.case_id, diag._binary(result.answer)) for case,result in zip(cases, assessment.results, strict=True))
                self.assertTrue(all(value is not None for value in parent_margins), parent_margins)
                # Fixture-only numerical binding; production admission requires the
                # separately issued prospective reference owner and actual HOW.
                attempt = diag._ATTEMPT.get()
                binding = (cache.run_id, cache.generation, self.candidate.retained_state.optimizer_step,
                           cache.accepted_manifest_sha256, cache.generation_binding, self.context.release.release_sha256)
                self.assertNotEqual(self.generation, generation)
                self.assertTrue(attempt.attribution_evaluation_routes)
                probe = Attribution(NS(assessment=assessment, rows=rows, binding=binding,
                                    visit=NS(visit_id="fixture", accepted_manifest_sha256=cache.accepted_manifest_sha256,
                                             student_sha256=cache._candidate_identity_sha256)),
                                    parent_margins, attempt.attribution_evaluation_routes,
                                    row_direction_requested=True)
                attempt.attribution_evaluation_routes.clear()
                if os.environ.get("BILQIS_TEST_ROW_DIRECTION_COMPILED") == "1":
                    self._warm_actual_route(prepared, plan)
                attempt.attribution = probe
                diag.begin_supervision(prepared.training_batch, resource_plan=plan)
                gradient, _, _ = execute_factory_logical_batch(self.candidate.retained_state.optimizer.parameters,
                      prepared, self.context, prepared.semantic_context.snapshot, self.generation, None, plan)
                self.assertIsNotNone(probe.plan, probe.reason)
                self.assertEqual(gradient.vectorized_microbatches, 1)
                parent = _begin_learning_first_candidate(self.candidate.retained_state, "e"*64)
                coordinates = tuple((row.provenance.capability_id, row.provenance.source_family_id,
                                     row.provenance.episode_id) for row in prepared.training_batch.rows)
                primary = tuple((*coord, row.provenance.row_id, row.provenance.source_row_content_sha256)
                                for coord,row in zip(coordinates, prepared.training_batch.rows, strict=True))
                groups, _ = derive_participation_inputs(self.candidate)
                def update():
                    return learning_first_candidate_step(parent, gradient.gradients, gradient.loss_executions, groups,
                        self.candidate.optimizer_hyperparameters, primary_delivery=primary,
                        training_source_coordinates=coordinates, spec=self.candidate.topology,
                        extents=self.candidate.extents, max_norm=1.0)
                capture = probe.row_capture
                baseline, observed, clock_mode = self._observe_test_step(attempt, probe, update)
                self.assertEqual(len(probe.result["rows"]), 6)
                self._assert_native_row_direction(probe, prepared)
                self._assert_row_source_refusal(capture, parent.optimizer, plan, attempt.pending_supervision.completed())
                self.assertLess(probe.result["projection_materializations"],
                                6 * probe.result["participating_parameter_count"])
                self.assertEqual(observed.update_steps, baseline.update_steps)
                for field in ("parameters", "m", "v", "update_counts"):
                    before_mapping, after_mapping = getattr(baseline.optimizer,field), getattr(observed.optimizer,field)
                    self.assertTrue(all(bool(mx.array_equal(before_mapping[name],after_mapping[name]).item()) for name in before_mapping), field)
                self.assertEqual(probe.routes, ())
                self.assertIsNone(probe.parameters)
                self._assert_joined_receipt(cache, cases, cohort, instruments, assessment, observed)
                print(f"NATIVE_BNOT_ATTRIBUTION_WITNESS clock={clock_mode} budget_clock_elapsed={probe.result['wall_seconds']:.6f}s "
                      f"peak_footprint_samples={probe.result['physical_footprint_max_bytes']} "
                      f"reads={probe.result['projection_materializations']} partitions={probe.result['actual_evaluation_partition_count']}")

    def _warm_actual_route(self, prepared, plan):
        # One genuine native gradient-only first draw populates the ordinary
        # stable compile owner; no optimizer update or attribution is made.
        execute_factory_logical_batch(self.candidate.retained_state.optimizer.parameters,
            prepared, self.context, prepared.semantic_context.snapshot, self.generation, None, plan)

    def _assert_native_row_direction(self, probe, prepared):
        row = probe.result["row_direction"]
        self.assertEqual(row["status"], "observed", row)
        fragile = min((item for item in probe.result["rows"] if item["parent_gold_signed_margin"] > 0),
                       key=lambda item:item["parent_gold_signed_margin"])
        self.assertEqual(row["case_id"], fragile["case_id"])
        self.assertEqual(len(row["rows"]), len(probe.case_ids))
        self.assertTrue(all(item[3] == "direct_reference" for item in row["rows"]))
        self.assertEqual(row["actual_current_first_moment"], fragile["current_first_moment"])
        self.assertEqual([item[0] for item in row["rows"]],
                         [item.provenance.row_id for item in prepared.training_batch.rows])
        self.assertTrue(math.isclose(row["row_share_sum"], fragile["current_first_moment"],
                       rel_tol=SUM_REL_TOLERANCE, abs_tol=SUM_ABS_TOLERANCE), row)
        if os.environ.get("BILQIS_TEST_ROW_DIRECTION_COMPILED") == "1":
            self.assertIn(row["native_compile_state"], ("hit","miss"))
        print(f"NATIVE_BNOT_ROW_DIRECTION_WITNESS compile={row['native_compile_state']} "
              f"rows={len(row['rows'])} actual_current={row['actual_current_first_moment']:.9g} "
              f"sum={row['row_share_sum']:.9g} residual={row['sum_residual']:.9g} "
              f"elapsed={row['wall_seconds']:.6f}s")

    def _assert_row_source_refusal(self, capture, parent, plan, supervision):
        # A real native capture with a changed presentation ID cannot be
        # interpreted as the actual source even when the row count is right.
        route, facts, _clip = capture.require(parent, plan, supervision)
        self.assertEqual(route.presented_ids, tuple(fact[1] for fact in facts))
        forged = ((facts[0][0], "foreign-presented-id", *facts[0][2:]), *facts[1:])
        with self.assertRaises(Unavailable) as refusal:
            capture.require(parent, plan, (supervision[0], forged))
        self.assertIs(refusal.exception.reason, RefusalReason.ROW_DIRECTION_AUTHORITY_DRIFT)

    def _observe_test_step(self, attempt, probe, update):
        attempt.attribution = None
        started=time.monotonic(); baseline=update(); baseline_seconds=time.monotonic()-started
        attempt.attribution = probe
        # Numerical parity is independent of host scheduling speed. The
        # same full witness can additionally use the real production
        # clock on a qualified local machine; no production flag.
        real_clock = os.environ.get("BILQIS_TEST_NATIVE_ATTRIBUTION_REAL_CLOCK") == "1"
        with native_probe_clock(real_clock=real_clock) as elapsed:
            started=time.monotonic(); observed=update(); actual_seconds=time.monotonic()-started
        clock_mode = "real" if real_clock else "controlled"
        print(f"NATIVE_BNOT_ATTRIBUTION_TIMING clock={clock_mode} "
              f"actual_probe={elapsed['probe']:.6f}s actual_reverse={elapsed['reverse']:.6f}s "
              f"actual_projection={elapsed['projection']:.6f}s "
              f"baseline_step={baseline_seconds:.6f}s observed_step={actual_seconds:.6f}s")
        self.assertIsNotNone(probe.result, probe.reason)
        self.assertLess(probe.result["wall_seconds"], MAX_PROBE_SECONDS)
        return baseline, observed, clock_mode

    def _assert_joined_receipt(self, cache, cases, cohort, instruments, assessment, observed):
        # Actual native same-step candidate assessment, with no retained
        # publication; fixture HOW only exercises diagnostic join, not C05 acceptance.
        diag.observe_applied_rate(self.candidate.optimizer_hyperparameters.learning_rate, 0, 1)
        successor_solver, successor_generation = factory_complete_solver(
            self.context, self.candidate, str(self.artifact), instruments,
            authenticated=self.feature_context, parameters=observed.optimizer.parameters)
        with diag.target("candidate", cohort, successor_generation):
            candidate_assessment = evaluate_capabilities(successor_solver, cohort, successor_generation)
        diag.observe_target_pair(assessment, candidate_assessment)
        how = {"attempt_id":"fixture", "outcome_sha256":"f"*64,
               "teacher_visit":{"visit_id":"fixture", "accepted_manifest_sha256":cache.accepted_manifest_sha256,
                                "student_sha256":cache._candidate_identity_sha256,"capability_id":"B.NOT"},
               "target_panel":{"case_ids":[case.case_id for case in cases], "cohort_sha256":cohort.expected_case_digest,
                               "requested":True, "kind":"reference", "reason":"reference", "capability":"B.NOT"},
               "context":{}, "decision":{"decision":"fixture"}, "attempted_steps":1,"retained_steps":0}
        diag.finish(how)
        run = Path(self.training_root.name)
        receipt_path, = (run.parent / ".trainer-learning-diagnostics").glob(f"{run.name}-{os.getpid()}-*.jsonl")
        receipt = json.loads(receipt_path.read_text())
        self.assertEqual(receipt["step_attribution"]["status"], "observed")
        self.assertEqual(receipt["step_attribution"]["row_direction"]["status"], "observed")
        self.assertEqual(receipt["step_attribution"]["row_manifest_sha256"], receipt["supervision"]["steps"][0]["row_manifest_sha256"])
        self.assertEqual(receipt["step_attribution"]["case_ids"], [case.case_id for case in cases])
        self.assertNotEqual(receipt["step_attribution"]["training_execution_token"], receipt["step_attribution"]["parent_execution_generation"])
