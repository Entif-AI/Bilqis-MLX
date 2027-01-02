"""R14 native rehearsal planning, custody, and provenance contracts."""
from types import SimpleNamespace as NS
from unittest.mock import patch
import sys

import pytest

from bilqis_mlx.errors import BilqisError, ErrorBus, SCHOOL
from bilqis_mlx.runtime.atlas_training_contracts import BamfDeliveryProvenance
from bilqis_mlx.runtime.factory_training_preparation import _target_source_count
from bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal import (
    RehearsalPlan, RehearsalRows, _seed, compile_rehearsal_plan,
    materialize_rehearsal_rows,
)
from bilqis_mlx.runtime.bamf_operator.source_prefetch import (
    prepare_priority_source_packet, priority_source_request,
)
from bilqis_mlx.runtime.factory_candidate_training import FactoryDeliveryObservation
from bilqis_mlx.runtime.accepted_priority_visit import (
    execute_accepted_priority_candidate,
)
from bilqis_mlx.runtime.source_execution import source_content_digest
from bilqis_mlx.runtime.source_prefetch import thaw_source_packet
from bilqis_mlx.runtime.tests.batch.training.visit_provenance_support import (
    visit_provenance,
)
from bilqis_mlx.semantic_sampling import DEFAULT_BINARY_BALANCE
from bilqis_mlx.semantics.domains import contract_digest


def test_plan_is_grade_neutral_and_partitions_authorized_relationships():
    from bilqis_mlx.runtime.retention.protection_plan import (
        ProtectionReason,
    )
    target = NS(
        target_grade_id="GENERATED-ZETA",
        protected_capability_ids=("Z.C0", "Z.C1"),
        affected_edges=(
            NS(capability_id="Z.C0", reason=ProtectionReason.PREREQUISITE),
            NS(capability_id="Z.C1", reason=ProtectionReason.DEPENDENT),
        ),
    )
    protection = NS(digest="a" * 64)
    active = NS(
        member_capability_ids=("Z.C2",), activation_sha256="f" * 64,
        definition=NS(definition_sha256="1" * 64))
    release = NS(execution_plan=NS(capability_map={
        "Z.C2": NS(grade_id="GENERATED-ZETA")
    }))
    weakness = {
        "weakness_evidence_sha256": "b" * 64,
        "weakness_class": {
            "provider_id": "provider:z", "provider_implementation_sha256": "c" * 64,
            "classifier_id": "classifier:z", "classifier_sha256": "d" * 64,
            "structural_signature": {"shape": "novel"}, "class_sha256": "e" * 64,
        },
    }
    with patch(
            "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.require_current_retention_plan",
            return_value=(protection, target)), patch(
            "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.current_structural_weaknesses",
            return_value=({"weakness": weakness},)), patch(
                "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.current_exact_misses",
                return_value=()), patch(
            "bilqis_mlx.runtime.active_generated_grade.read_active_generated_grade",
            return_value=active):
        plan = compile_rehearsal_plan(
            "/run", object(), object(), NS(release=release),
            NS(offer=NS(capability_id="Z.C2")))

    assert plan.target_capability_id == "Z.C2"
    assert plan.target_grade_id == "GENERATED-ZETA"
    assert plan.prior_capability_ids == ("Z.C0",)
    assert plan.retention_support_capability_ids == ("Z.C1",)
    assert plan.weakness_records == (weakness,)
    assert plan.active_grade_definition_sha256 == "1" * 64
    assert plan.active_grade_activation_sha256 == "f" * 64


def test_exact_replay_currentness_drift_becomes_typed_unavailable_not_training_failure():
    target = NS(
        target_grade_id="GENERATED-ZETA", protected_capability_ids=(),
        affected_edges=())
    protection = NS(
        digest="a" * 64, factory_release_sha256="1" * 64,
        accepted_generation=7, accepted_manifest_sha256="2" * 64,
        rubric_sha256="3" * 64, source_sha256="4" * 64,
        policy_epoch_sha256="5" * 64)
    active = NS(
        member_capability_ids=("Z.C2",), activation_sha256="f" * 64,
        definition=NS(definition_sha256="6" * 64))
    release = NS(execution_plan=NS(capability_map={
        "Z.C2": NS(grade_id="GENERATED-ZETA")
    }))
    stale = {
        "factory_release_sha256": "0" * 64,
        "accepted_generation": 7,
        "accepted_manifest_sha256": "2" * 64,
        "rubric_sha256": "3" * 64,
        "source_sha256": "4" * 64,
        "retention_policy_epoch_sha256": "5" * 64,
        "exact_miss_sha256": "e" * 64,
    }
    with patch(
            "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.require_current_retention_plan",
            return_value=(protection, target)), patch(
            "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.current_structural_weaknesses",
            return_value=()), patch(
            "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal.current_exact_misses",
            return_value=(stale,)), patch(
            "bilqis_mlx.runtime.active_generated_grade.read_active_generated_grade",
            return_value=active):
        plan = compile_rehearsal_plan(
            "/run", object(), object(), NS(release=release),
            NS(offer=NS(capability_id="Z.C2")))

    assert plan.exact_miss is stale
    assert plan.exact_replay_unavailable_reason == (
        "BAMF_EXACT_MISS_REPLAY_CURRENTNESS_DRIFT")


class _BoundSourceContext:
    def execution_for(self, capability):
        return NS(
            provider_id="provider:" + capability,
            provider_implementation_sha256=contract_digest({"capability": capability}),
        )

    def draw_bound_rows(self, *, seed, capability, each):
        if each != DEFAULT_BINARY_BALANCE.minimum_total:
            from bilqis_mlx._source_evidence.live_grade_a import draw_predicates
            draw_predicates(None, {}, seed=seed, each=each)
        rows = tuple({
            "id": f"{capability}:{seed}:{index}", "capability": capability,
            "source_family_id": f"family:{capability}",
            "episode_id": f"episode:{seed}:{index}",
        } for index in range(each))
        authority = NS(
            capability_id=capability, seed=seed, each=each,
            source_family_id=rows[0]["source_family_id"],
        )
        return rows, authority

    def bind_authorized_subset_rows(self, parent_rows, selected_rows, authority):
        assert authority.each == len(parent_rows) == DEFAULT_BINARY_BALANCE.minimum_total
        assert len(selected_rows) == 1
        assert selected_rows[0] in parent_rows
        return NS(
            capability_id=authority.capability_id, seed=authority.seed, each=1,
            source_family_id=authority.source_family_id,
        )


def test_materialization_retains_one_row_source_authority_per_rehearsal_specimen():
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", ("Z.C0",), ("Z.C1",), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64)
    rows = materialize_rehearsal_rows(_BoundSourceContext(), plan, 3)

    assert tuple(row["capability"] for row in rows.prior) == ("Z.C0",)
    assert tuple(row["capability"] for row in rows.retention_support) == ("Z.C1",)
    assert set(rows.bindings_by_id) == set(rows.authorities_by_id)
    for identity, binding in rows.bindings_by_id.items():
        authority = rows.authorities_by_id[identity]
        assert binding["seed"] == authority.seed
        assert binding["each"] == authority.each == 1
        assert binding["capability"] == authority.capability_id


def test_rehearsal_specimen_selection_uses_seed_not_provider_row_zero():
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", ("Z.C0",), (), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64)
    context = _BoundSourceContext()
    ordinal = next(
        value for value in range(32)
        if _seed(plan, "prior", "Z.C0", value)
        % DEFAULT_BINARY_BALANCE.minimum_total != 0)

    rows = materialize_rehearsal_rows(context, plan, ordinal)

    row = rows.prior[0]
    expected_seed = _seed(plan, "prior", "Z.C0", ordinal)
    expected_index = expected_seed % DEFAULT_BINARY_BALANCE.minimum_total
    assert row["id"].endswith(f":{expected_index}")
    assert expected_index != 0


def test_exact_replay_unavailable_is_typed_and_keeps_selected_identity_for_backoff():
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), (), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        exact_miss={"exact_miss_sha256": "e" * 64})

    def unavailable(*_args, **_kwargs):
        ErrorBus.raise_(
            SCHOOL.BAMF_CURRICULUM.INVALID,
            reason="BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")

    with patch(
            "bilqis_mlx.runtime.exact_miss_replay.materialize_exact_miss",
            side_effect=unavailable):
        rows = materialize_rehearsal_rows(_BoundSourceContext(), plan, 1)

    assert rows.exact_replay == ()
    assert rows.exact_replay_unavailable_reason == (
        "BAMF_EXACT_MISS_REPLAY_SPECIMEN_UNAVAILABLE")
    assert rows.exact_replay_selected_sha256 == "e" * 64


def test_exact_replay_does_not_duplicate_a_reserved_primary_lesson_row():
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), (), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        exact_miss={"exact_miss_sha256": "e" * 64})
    row = {"id": "same-row", "capability": "Z.C2"}
    authority = NS()
    binding = {"row_id": "same-row", "exact_miss_sha256": "e" * 64}

    with patch(
            "bilqis_mlx.runtime.exact_miss_replay.materialize_exact_miss",
            return_value=(row, authority, binding)):
        rows = materialize_rehearsal_rows(
            _BoundSourceContext(), plan, 1, reserved_rows=(row,))

    assert rows.exact_replay == ()
    assert rows.exact_replay_unavailable_reason == (
        "BAMF_EXACT_MISS_REPLAY_ALREADY_IN_LESSON")
    assert rows.exact_replay_selected_sha256 == "e" * 64
    assert rows.exact_replay_overlap == (row["id"], source_content_digest((row,)))


@pytest.mark.parametrize("change", (
    {"gold": False}, {"source_family_id": "other-family"},
    {"episode_id": "other-episode"}, {"tokens": [2, 1]},
))
def test_exact_replay_same_id_is_not_already_in_lesson_when_source_differs(change):
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), (), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        exact_miss={"exact_miss_sha256": "e" * 64})
    row = {"id": "same-row", "capability": "Z.C2", "gold": True,
           "source_family_id": "family", "episode_id": "episode", "tokens": [1, 2]}
    with patch(
            "bilqis_mlx.runtime.exact_miss_replay.materialize_exact_miss",
            return_value=(row, NS(), {"row_id": row["id"]})):
        rows = materialize_rehearsal_rows(
            _BoundSourceContext(), plan, 1, reserved_rows=({**row, **change},))
    assert rows.exact_replay == ()
    assert rows.exact_replay_unavailable_reason == "BAMF_EXACT_MISS_REPLAY_OVERLAP_DRIFT"
    assert rows.exact_replay_overlap is None
    assert rows.exact_replay_selected_sha256 == "e" * 64


def test_active_support_rotates_source_rows_within_one_enrollment():
    from dataclasses import replace
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import enrollment_seed

    context = _BoundSourceContext()
    count = DEFAULT_BINARY_BALANCE.minimum_total
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), ("Z.C1",), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        enrolled_support=(("Z.C1", count),))
    samples = [materialize_rehearsal_rows(context, plan, i)
               for i in range(1, count + 1)]
    assert len({s.retention_support[0]["id"] for s in samples}) == count
    seed = enrollment_seed(plan.active_grade_activation_sha256, "Z.C1")
    assert {s.bindings[0]["seed"] for s in samples} == {seed}
    changed = replace(plan, active_grade_activation_sha256="f"*64)
    assert materialize_rehearsal_rows(context, changed, 1).bindings[0]["seed"] != seed


def test_repeat_slots_revisit_current_misses_after_full_support_coverage():
    context = _BoundSourceContext()
    count = DEFAULT_BINARY_BALANCE.minimum_total
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), ("Z.C1",), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        enrolled_support=(("Z.C1", count),),
        support_misses=(("Z.C1", (1, 3)),))
    indices = [
        int(materialize_rehearsal_rows(context, plan, n)
            .retention_support[0]["id"].split(":")[-1])
        for n in range(1, count + 3)]
    assert sorted(indices[:count]) == list(range(count))
    assert sorted(indices[count:]) == [1, 3]


def test_target_practice_respects_the_primary_lesson():
    context = _BoundSourceContext()
    plan = RehearsalPlan(
        "Z.C2", "GENERATED-ZETA", (), (), (),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64,
        enrolled_support=(("Z.C2", DEFAULT_BINARY_BALANCE.minimum_total),))
    first = materialize_rehearsal_rows(context, plan, 1)
    assert len(first.retention_support) == 1
    assert first.retention_support[0]["capability"] == plan.target_capability_id
    duplicate = materialize_rehearsal_rows(
        context, plan, 1, reserved_rows=first.retention_support)
    assert not duplicate.retention_support
    assert not duplicate.authorities


def test_single_pass_skips_unused_support_predictions():
    target = NS(target_grade_id="Z", protected_capability_ids=("Z.C1",),
                affected_edges=())
    active = NS(member_capability_ids=("Z.C1", "Z.C2"), activation_sha256="f" * 64,
                definition=NS(definition_sha256="6" * 64))
    context = NS(release=NS(execution_plan=NS(capability_map={"Z.C2": NS(grade_id="Z")})),
                 execution_for=lambda _: NS(exam_item_count=12))
    module = "bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal"
    with patch(module + ".require_current_retention_plan",
               return_value=(NS(digest="a" * 64), target)), patch(
            module + ".current_structural_weaknesses", return_value=()), patch(
            module + ".current_exact_misses", return_value=()), patch(
            "bilqis_mlx.runtime.active_generated_grade.read_active_generated_grade",
            return_value=active), patch(
            "bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence.enrollment_misses",
            return_value=(("Z.C1", (3,)),)) as score:
        args = ("/run", object(), object(), context, NS(offer=NS(capability_id="Z.C2")))
        plan = compile_rehearsal_plan(*args, steps_per_visit=12)
        score.assert_not_called()
        assert plan.enrolled_support == (("Z.C1", 12),)
        assert plan.support_misses == ()
        repeated = compile_rehearsal_plan(*args, steps_per_visit=13)
        score.assert_called_once()
        assert repeated.support_misses == (("Z.C1", (3,)),)



def test_reference_panel_does_not_expand_rehearsal():
    context = _BoundSourceContext()
    capability = "Z.C2"
    each = DEFAULT_BINARY_BALANCE.minimum_total
    panel, authority = context.draw_bound_rows(seed=27, capability=capability, each=each)
    plan = RehearsalPlan(
        capability, "GENERATED-ZETA", (), (), (), "a"*64, "c"*64, "d"*64, "b"*64,
        taught_reference=(27, each, "e"*64, panel, authority))
    for ordinal in (1, 2, 16):
        assert not materialize_rehearsal_rows(context, plan, ordinal).retention_support


def test_unavailable_weakness_skips_only_that_optional_row(caplog):
    from bilqis_mlx.runtime.bamf_operator.session_parts import rehearsal_materialization as rehearsal
    plan = RehearsalPlan(
        "B.COMPOSITE", "B", ("A.EDGE",), ("B.NOT",),
        ({"weakness_class": "rare"}, {"weakness_class": "available"}),
        "a" * 64, "c" * 64, "d" * 64, "b" * 64)
    context = _BoundSourceContext()
    with patch("bilqis_mlx.runtime.structural_weakness_capture._provider_for_context",
               return_value=(None, None, None)), patch.object(
            rehearsal.WeaknessClassId, "from_record", side_effect=lambda s: NS(class_sha256=s)), patch.object(
            rehearsal, "classify_weakness", return_value=NS(class_sha256="available")):
        rows = materialize_rehearsal_rows(context, plan, 1)
    assert "BAMF_REHEARSAL_WEAKNESS_SPECIMEN_UNAVAILABLE" in caplog.text
    assert len(rows.prior) == len(rows.retention_support) == len(rows.preservation) == 1
    assert len(rows.bindings) == len(rows.authorities) == 3
    assert set(rows.by_id) == set(rows.authorities_by_id) == set(rows.bindings_by_id)
