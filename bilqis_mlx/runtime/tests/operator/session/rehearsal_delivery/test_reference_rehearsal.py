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
