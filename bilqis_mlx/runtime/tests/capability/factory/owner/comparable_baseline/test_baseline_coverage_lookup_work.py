"""Exact baseline coverage and bounded history-dependent identity lookup."""
from dataclasses import replace

import pytest

from bilqis_mlx.runtime.baseline.currentness import baseline_coverage
from bilqis_mlx.runtime.baseline.lifecycle import (
    LEGACY_COMPARISON_SCHEMA,
    BaselineComparisonIdentity,
    BaselineLedger,
    BaselineMeasurement,
)
from bilqis_mlx.runtime.tests.capability.factory.owner.comparable_baseline.test_factory_baseline_currentness import (
    _epoch,
)


def _ledger(identities):
    return BaselineLedger(tuple(
        BaselineMeasurement(
            comparison=identity,
            run_id="coverage-fixture",
            accepted_generation=generation,
            accepted_parent_manifest_sha256="b" * 64,
            accepted_candidate_sha256="c" * 64,
            decision_evidence_sha256="d" * 64,
        )
        for generation, identity in enumerate(identities, start=1)
    ))


@pytest.mark.parametrize("history_size", (32, 128, 512))
def test_baseline_coverage_identity_work_is_linear_in_history(monkeypatch, history_size):
    epoch = _epoch()
    groups = tuple((f"A.CAP{i}", "A") for i in range(8)) + tuple(
        (f"B.CAP{i}", "B") for i in range(8))
    known = tuple(epoch.identity(capability) for capability, group in groups
                  if group == "A")
    # Repeat established identities and add unrelated historical capabilities. A
    # duplicate history row must not inflate measured capability denominators.
    history = known + known + tuple(
        epoch.identity(f"HISTORY.{i}") for i in range(history_size - len(known) * 2))
    ledger = _ledger(history)
    work = {"measurement_reads": 0, "equality": 0, "hash": 0}
    original_getattribute = BaselineMeasurement.__getattribute__
    original_eq = BaselineComparisonIdentity.__eq__
    original_hash = BaselineComparisonIdentity.__hash__

    def counted_read(measurement, name):
        if name == "comparison":
            work["measurement_reads"] += 1
        return original_getattribute(measurement, name)

    def counted_eq(left, right):
        work["equality"] += 1
        return original_eq(left, right)

    def counted_hash(identity):
        work["hash"] += 1
        return original_hash(identity)

    monkeypatch.setattr(BaselineMeasurement, "__getattribute__", counted_read)
    monkeypatch.setattr(BaselineComparisonIdentity, "__eq__", counted_eq)
    monkeypatch.setattr(BaselineComparisonIdentity, "__hash__", counted_hash)
    coverage = baseline_coverage(ledger, epoch, groups)

    assert coverage.measured_capabilities == tuple(capability for capability, _ in groups[:8])
    assert coverage.unmeasured_capabilities == tuple(capability for capability, _ in groups[8:])
    assert coverage.group_denominators == (("A", 8, 8), ("B", 0, 8))
    assert coverage.measured_denominator == 8
    assert coverage.total_capabilities == 16
    print(f"history={history_size} queries={len(groups)} identity_work={work}")
    assert work["measurement_reads"] <= history_size
    assert work["equality"] + work["hash"] <= history_size + len(groups)


def test_coverage_does_not_borrow_any_incompatible_identity():
    epoch = _epoch()
    original = epoch.identity("A.EXACT")
    # Keep capability ID fixed; vary every other comparability field in turn.
    for field, value in original.to_record().items():
        if field == "capability_id":
            continue
        changed = (LEGACY_COMPARISON_SCHEMA if field == "schema"
                   else "OTHER_STAGE" if field == "evidence_stage"
                   else "f" * 64)
        assert changed != value
        ledger = _ledger((replace(original, **{field: changed}),))
        coverage = baseline_coverage(ledger, epoch, (("A.EXACT", "A"), ("B.UNRELATED", "B")))
        assert coverage.measured_capabilities == ()
        assert coverage.unmeasured_capabilities == ("A.EXACT", "B.UNRELATED")


def test_coverage_rebuilds_from_each_exact_ledger_without_carryover():
    epoch = _epoch()
    groups = (("A.X", "A"), ("B.Y", "B"))
    prior = _ledger((epoch.identity("A.X"),))
    next_ledger = _ledger((epoch.identity("A.X"), epoch.identity("B.Y")))
    cold = BaselineLedger.from_record(next_ledger.to_record())

    assert baseline_coverage(prior, epoch, groups).measured_capabilities == ("A.X",)
    assert baseline_coverage(next_ledger, epoch, groups).measured_capabilities == ("A.X", "B.Y")
    assert baseline_coverage(prior, epoch, groups).measured_capabilities == ("A.X",)
    assert cold.digest == next_ledger.digest
    assert baseline_coverage(cold, epoch, groups).to_record() == baseline_coverage(
        next_ledger, epoch, groups).to_record()
    assert baseline_coverage(BaselineLedger.empty(), epoch, groups).measured_capabilities == ()



def test_coverage_preserves_equality_of_unhashable_nested_text():
    class UnhashableText(str):
        __hash__ = None

    epoch = _epoch()
    original = epoch.identity("A.EXACT")
    compatible = replace(
        original, rubric_sha256=UnhashableText(original.rubric_sha256),
        evidence_stage=UnhashableText(original.evidence_stage))
    groups = (("A.EXACT", "A"), ("B.OTHER", "B"))
    ledger = _ledger((compatible,))

    assert baseline_coverage(ledger, epoch, groups).measured_capabilities == ("A.EXACT",)


def test_coverage_preserves_noncanonical_capability_equality():
    class AliasCapability(str):
        def __eq__(self, other):
            return str.__eq__(self, other) or other == "A.EXACT"

        __hash__ = str.__hash__

    epoch = _epoch()
    alias = AliasCapability("A.ALIAS")
    groups = (("A.EXACT", "A"), ("B.OTHER", "B"))
    historical = _ledger((epoch.identity(alias),))
    assert baseline_coverage(historical, epoch, groups).measured_capabilities == ("A.EXACT",)

    # A noncanonical query ID can also compare equal to a different native key.
    native = _ledger((epoch.identity("A.EXACT"),))
    query_groups = ((alias, "A"), ("B.OTHER", "B"))
    coverage = baseline_coverage(native, epoch, query_groups)
    assert coverage.measured_capabilities == (alias,)
