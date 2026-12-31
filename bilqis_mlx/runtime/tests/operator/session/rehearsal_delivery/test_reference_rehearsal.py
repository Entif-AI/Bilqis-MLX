"""Experimental preservation replaces only existing support specimens."""
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from bilqis_mlx.runtime.bamf_operator.session_parts.reference_rehearsal import (
    FLAG, compile_reference_support, reference_support_row,
)
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode


def test_reference_support_is_opt_in_and_disabled_in_strict_mode(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    for strict, setting in ((False, None), (True, "1"), (False, "0")):
        if setting is not None:
            monkeypatch.setenv(FLAG, setting)
        with evidence_mode(strict=strict):
            assert compile_reference_support(None, None, None, "target", ("support",), None) is None


def test_parent_correct_reference_rows_rotate_without_new_slots(monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    rows = tuple(dict(id=str(i), gold="TRUE") for i in range(3))
    context = NS(release=object(), _accepted_feature_context=NS(selection=NS(path="atlas")),
                 draw_bound_rows=Mock(return_value=(rows, "authority")),
                 bind_authorized_subset_rows=Mock(side_effect=lambda _, selected, __: selected[0]["id"]))
    binding = Mock(side_effect=lambda _, row, authority, **kw: (row["id"], authority, kw))
    with evidence_mode(strict=False), patch(
            "bilqis_mlx.runtime.factory_retention_owner.require_current_retention_source_rows",
            return_value=(None, None, (("support", 7, rows), ("target", 8, rows)))), patch(
            "bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence._accepted_predictions",
            return_value={"0": "TRUE", "1": "FALSE", "2": "TRUE"}) as predict:
        support = compile_reference_support(context, object(), object(), "target", ("support",), binding)
    plan = NS(reference_support=support)
    assert predict.call_count == 1
    assert context.bind_authorized_subset_rows.call_count == 2
    assert tuple(reference_support_row(plan, "retention_support", "support", n)[0]["id"] for n in range(1, 5)) == ("0", "2", "0", "2")
    assert reference_support_row(plan, "retention_support", "target", 1) is None
    assert reference_support_row(plan, "prior", "support", 1) is None
    assert reference_support_row(NS(reference_support=None), "retention_support", "support", 1) is None


def test_materialization_preserves_batch_geometry_and_authority():
    from dataclasses import replace
    from bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal import (
        RehearsalPlan, _binding, materialize_rehearsal_rows,
    )
    from bilqis_mlx.runtime.tests.operator.session.test_bamf_operator_rehearsal import _BoundSourceContext
    from bilqis_mlx.semantic_sampling import DEFAULT_BINARY_BALANCE

    context = _BoundSourceContext()
    plan = RehearsalPlan("Z.C2", "GENERATED-ZETA", ("Z.C0",), ("Z.C1",), (),
                         "a" * 64, "c" * 64, "d" * 64, "b" * 64)
    before = materialize_rehearsal_rows(context, plan, 1)
    rows, authority = context.draw_bound_rows(seed=7, capability="Z.C1", each=DEFAULT_BINARY_BALANCE.minimum_total)
    selected = rows[0]
    bound = context.bind_authorized_subset_rows(rows, (selected,), authority)
    binding = _binding(context, selected, bound, role="retention_support", capability="Z.C1", seed=7, each=1)
    after = materialize_rehearsal_rows(context, replace(plan, reference_support={"Z.C1": ((selected, binding, bound),)}), 1)
    assert after.prior == before.prior
    assert after.retention_support == (selected,)
    assert len(after.by_id) == len(before.by_id)
    assert after.authorities_by_id[selected["id"]] is bound


def test_other_grade_rotation_preserves_slots_and_uses_only_correct_answers(monkeypatch):
    from bilqis_mlx.runtime.bamf_operator.session_parts import reference_rehearsal as rr

    monkeypatch.setenv(FLAG, "1")
    caps = ("A.IDENTITY", "A.EDGE", "B.IDBOOLOPS", "B.NOT", "B.AND", "C.ADD")
    target = NS(target_grade_id="A", evaluated_capability_ids=caps[:3])
    protection = NS(established_capability_ids=caps,
                    for_target=lambda cap: NS(target_grade_id=cap.split(".")[0]))
    support = caps[1:3]
    panels = {cap: (cap, i, (dict(id=cap, gold="TRUE"),)) for i, cap in enumerate(caps)}
    context = NS(release=object(), _accepted_feature_context=NS(selection=NS(path="atlas")),
                 draw_bound_rows=lambda **kw: (panels[kw["capability"]][2], kw["capability"]),
                 bind_authorized_subset_rows=lambda rows, subset, authority: authority)
    def extras(context, cache, rotations):
        assert set(rotations) == {"B.IDBOOLOPS"}
        assert set(rotations["B.IDBOOLOPS"]) == {"B.NOT", "B.AND"}
        return (panels["B.NOT"], panels["B.AND"])

    with evidence_mode(strict=False), patch.object(rr, "_extra_panels", extras), patch(
            "bilqis_mlx.runtime.factory_retention_owner.require_current_retention_source_rows",
            return_value=(protection, target, tuple(panels[c] for c in caps[:3]))), patch(
            "bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence._accepted_predictions",
            return_value={c: "FALSE" if c == "B.AND" else "TRUE" for c in caps}) as predict:
        selected = compile_reference_support(
            context, object(), object(), caps[0], support,
            lambda *args, **kw: kw["capability"], steps=4, visit_id="67")
    assert predict.call_count == 1
    assert set(selected) == set(support)
    assert [r[2] for r in selected["B.IDBOOLOPS"]] == ["B.IDBOOLOPS", "B.NOT"] * 2
    assert all(row["id"] == binding == authority
               for group in selected.values() for row, binding, authority in group)
    assert len(rr._rotation_slots(protection, target, support, 2, "67")["B.IDBOOLOPS"]) == 1
    assert rr._rotation_slots(protection, target, ("A.EDGE",), 4, "67") == {}
    assert target.evaluated_capability_ids == caps[:3]
