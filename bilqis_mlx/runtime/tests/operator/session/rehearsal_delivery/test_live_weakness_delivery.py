"""Ordinary weakness evidence follows completed selected-option delivery."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.bamf_operator.session_parts.learning_trace import CandidateLearningTrace
from bilqis_mlx.runtime.bamf_operator.session_parts.retention import (
    _rejected_structural_weaknesses,
)
from bilqis_mlx.runtime.source_execution import SourceExecutionContext


def _row(identity, capability="B.NOT"):
    return {"id": identity, "capability": capability, "gold": "TRUE"}


class LiveWeaknessDeliveryTests(TestCase):
    def test_rejected_horizon_uses_realized_target_union_not_original_offer(self):
        offered_only, taught, later, support = map(_row, ("offer", "taught", "later", "support"))
        foreign = _row("foreign", "A.EDGE")
        selection = NS(option_id="selected", visit=NS(identity=NS(visit_id="visit")),
                       offer=NS(capability_id="B.NOT", rows=lambda: (offered_only,)))
        trace = CandidateLearningTrace(selection, generation=7,
            accepted_manifest_sha256="a" * 64, candidate_attempt_ordinal=1,
            parent_optimizer_step=10)
        trace.delivery(None, "B.NOT", 11, (taught, support, foreign),
                       option_rows=(offered_only, taught), preservation=(support,))
        trace.delivery(None, "B.NOT", 12, (taught, later), option_rows=(taught, later))
        summary = trace.summary()
        context = object.__new__(SourceExecutionContext)
        with evidence_mode(strict=False), patch(
                "bilqis_mlx.runtime.structural_weakness_replay.derive_live_rejected_weaknesses",
                return_value=("measured",)) as derive:
            records = _rejected_structural_weaknesses(
                None, context, selection, None, NS(reason="NO_MEASURABLE_TARGET_GAIN"),
                {"outcome_sha256": "f" * 64}, learning_summary=summary)
        self.assertEqual(records, ("measured",))
        self.assertEqual(derive.call_args.args[2], (taught, later))
        self.assertEqual(summary["candidate_steps"], 2)
        self.assertEqual(summary["batch_size"], 3)

    def test_selected_row_identity_is_not_fabricated_when_none_delivered(self):
        selected, support = _row("offer"), _row("support")
        selection = NS(option_id="selected", visit=NS(identity=NS(visit_id="visit")))
        trace = CandidateLearningTrace(selection, generation=7,
            accepted_manifest_sha256="a" * 64, candidate_attempt_ordinal=1,
            parent_optimizer_step=10)
        trace.delivery(None, "B.NOT", 11, (support,), option_rows=(selected,),
                       preservation=(support,))
        self.assertEqual(trace.summary()["selected_option_rows"], ())


    def test_native_packaged_boolean_provider_classifies_the_delivered_union(self):
        from pathlib import Path
        from bilqis_mlx.factory.live_answers import live_answer_registry
        from bilqis_mlx.paths import LEGACY_SOURCE, REPO_ROOT
        from bilqis_mlx.presentation.operator_cli.bamf_lifecycle_inputs import source_foundation
        from bilqis_mlx.runtime.accepted_priority_visit_contracts import _issue_result
        from bilqis_mlx.runtime.tests.teacher.priority.rejection_projection.test_structural_weakness_replay import (
            _frontier, _selection,
        )
        from bilqis_mlx.source_adapters.school import live_source_registry

        _, release, graph = source_foundation(Path(REPO_ROOT) / "bilqis_mlx/bootstrap_assets/source-run")
        context = SourceExecutionContext(release, graph, LEGACY_SOURCE,
                                         live_source_registry(), live_answer_registry())
        original = context.draw_rows(seed=624, capability="B.NOT", each=32)
        panel = context.draw_rows(seed=16259902859944003695, capability="B.NOT", each=6)
        self.assertEqual(tuple(row["gold"] for row in panel), ("TRUE",) * 3 + ("FALSE",) * 3)
        selected = _selection(capability="B.NOT")
        how = {**selected.metadata["how_context"], "grade": "B",
               "factory_release_sha256": release.release_sha256}
        offer = NS(capability_id="B.NOT", rows=lambda: original)
        with evidence_mode(strict=False):
            selected = _issue_result("TEACHER_SELECTED", "B.NOT", offer, selected.visit,
                selected.policy, {"how_context": how}, "B", (), "/fixture",
                _frontier(capability="B.NOT"))
        trace = CandidateLearningTrace(selected, generation=81,
            accepted_manifest_sha256="a" * 64, candidate_attempt_ordinal=1,
            parent_optimizer_step=12)
        trace.delivery(release, "B.NOT", 13, (panel[0], panel[3]),
                       option_rows=panel, preservation=(panel[3],))
        trace.delivery(release, "B.NOT", 14, (panel[0], panel[1], original[0]),
                       option_rows=(panel[0], panel[1]), preservation=(original[0],))
        with evidence_mode(strict=False):
            records = _rejected_structural_weaknesses(None, context, selected, None,
                NS(reason="NO_MEASURABLE_TARGET_GAIN"), {"outcome_sha256": "f" * 64},
                learning_summary=trace.summary())
        expected_ids = sorted(row["id"] for row in (panel[0], panel[1], panel[3]))
        self.assertEqual(len(records), 2)  # admitted unary depths 7 and 6
        self.assertEqual({record["weakness_class"]["signature"]["operator_depth"]
                          for record in records}, {6, 7})
        self.assertTrue(all(record["historical_source_ids"] == expected_ids for record in records))
        self.assertTrue(all(record["freshness"] == "FRESH_EQUIVALENT_REQUIRED" for record in records))


    def test_strict_weakness_replays_the_existing_protected_candidate_receipt(self):
        context = object.__new__(SourceExecutionContext)
        selection = NS()
        receipt = {"object": "protected-receipt"}
        with evidence_mode(strict=True), patch(
                "bilqis_mlx.runtime.structural_weakness_replay.derive_rejected_weaknesses",
                return_value=("strict",)) as derive:
            records = _rejected_structural_weaknesses(
                None, context, selection, receipt, NS(reason="NO_MEASURABLE_TARGET_GAIN"),
                {"outcome_sha256": "f" * 64}, learning_summary=None)
        self.assertEqual(records, ("strict",))
        self.assertIs(derive.call_args.args[3], receipt)


    def test_exact_miss_overlap_survives_actual_budget_and_packet(self):
        from bilqis_mlx.runtime.bamf_operator.session_parts.lesson_budget import budget_plan
        from bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal import (
            RehearsalPlan, materialize_rehearsal_rows,
        )
        from bilqis_mlx.runtime.bamf_operator.source_prefetch import (
            prepare_priority_source_packet, priority_source_request,
        )
        from bilqis_mlx.runtime.source_execution import source_content_digest
        from bilqis_mlx.runtime.source_prefetch import thaw_source_packet
        from bilqis_mlx.runtime.tests.operator.source_prefetch.test_bamf_source_prefetch import _fixture

        selection, context, parent = _fixture("B.NOT")
        offer = selection.offer
        rows = tuple(_row(str(i)) for i in range(32))
        offer.rows = lambda: rows
        offer.source_each = len(rows)
        offer.source_authority.content_sha256 = source_content_digest(rows)
        miss = {"case_id": "25", "exact_miss_sha256": "e" * 64}
        plan = RehearsalPlan("B.NOT", "B", (), (), (),
                             "a" * 64, "b" * 64, "c" * 64, "d" * 64,
                             exact_miss=miss, taught_reference=(0, 6, "", rows[-6:], None))
        # The overlap is outside the usual fitted prefix when 12 supplements
        # are delivered, even though the last six taught-panel rows are pinned.
        supplements = tuple(_row("e" + str(i), "A.EDGE") for i in range(12))
        limited, enrichment, _ = budget_plan(plan, rows, 1, supplements, "visit")
        self.assertEqual(len(enrichment), 12)
        with patch("bilqis_mlx.runtime.exact_miss_replay.materialize_exact_miss",
                   return_value=(rows[25], NS(), {})):
            rehearsal = materialize_rehearsal_rows(context, limited, 1, reserved_rows=rows)
        self.assertEqual(rehearsal.exact_replay_unavailable_reason,
                         "BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON")
        request = priority_source_request(selection, context, parent, 1,
            enrichment_rows=enrichment, rehearsal_plan=plan, rehearsal=rehearsal, bounded=True)
        packet = thaw_source_packet(prepare_priority_source_packet(request))
        self.assertEqual(len(packet["fresh"]) + len(packet["teaching_enrichment_rows"]), 32)
        self.assertIn(rows[25], packet["fresh"])
        self.assertEqual(packet["exact_replay"], [])
        self.assertTrue(all(row in packet["fresh"] for row in rows[:6] + rows[-6:]))
