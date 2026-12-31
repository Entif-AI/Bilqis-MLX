"""Generation-local baseline projection: exact warm reuse, full drift checks."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.baseline.accepted_snapshot import (
    capture_accepted_baseline_snapshot,
    current_baseline_evidence,
)
from bilqis_mlx.runtime.baseline.lifecycle import (
    LEGACY_COMPARISON_SCHEMA,
    BaselineComparisonIdentity,
    BaselineLedger,
    BaselineMeasurement,
)
from bilqis_mlx.runtime.capability_retention import EvidenceStage


def _record(history_size):
    return BaselineLedger(tuple(
        BaselineMeasurement(
            BaselineComparisonIdentity(
                f"A.CAP{generation}", "1" * 64, "2" * 64, "3" * 64,
                "4" * 64, "5" * 64, "6" * 64, None, "7" * 64, "8" * 64,
                "9" * 64, "FOUNDATION_ACQUISITION"),
            "snapshot-fixture", generation, "a" * 64, "b" * 64, "c" * 64)
        for generation in range(1, history_size + 1)
    )).to_record()


@pytest.mark.parametrize("history_size", (32, 128, 512))
def test_exact_warm_baseline_does_not_reparse_or_hash(history_size, monkeypatch):
    record = _record(history_size)
    snapshot = capture_accepted_baseline_snapshot(record)
    expected = BaselineLedger.from_optional_record(record)
    assert snapshot.ledger == expected
    assert snapshot.digest == expected.digest
    original_parse = BaselineLedger.from_optional_record
    original_digest = BaselineLedger.digest.fget
    work = {"parse": 0, "digest": 0}

    def counted_digest(ledger):
        work["digest"] += 1
        return original_digest(ledger)

    monkeypatch.setattr(BaselineLedger, "digest", property(counted_digest))
    with patch.object(BaselineLedger, "from_optional_record", wraps=original_parse) as parse:
        for _ in range(3):
            ledger, digest = snapshot.read(deepcopy(record))
            assert ledger is snapshot.ledger
            assert digest == snapshot.digest
        work["parse"] = parse.call_count
    assert work == {"parse": 0, "digest": 0}
    print(f"history={history_size} warm_reads=3 work={work}")


def test_snapshot_rejects_each_nested_measurement_and_identity_field_drift():
    record = _record(2)
    snapshot = capture_accepted_baseline_snapshot(record)
    measurement = record["measurements"][0]
    for field, value in measurement["comparison"].items():
        changed = deepcopy(record)
        changed["measurements"][0]["comparison"][field] = (
            "A.OTHER" if field == "capability_id"
            else "OTHER_STAGE" if field == "evidence_stage"
            else LEGACY_COMPARISON_SCHEMA if field == "schema"
            else "f" * 64)
        assert changed["measurements"][0]["comparison"][field] != value
        with pytest.raises(BilqisError):
            snapshot.read(changed)
    for field in ("run_id", "accepted_parent_manifest_sha256",
                  "accepted_candidate_sha256", "decision_evidence_sha256"):
        changed = deepcopy(record)
        changed["measurements"][0][field] = (
            "other-run" if field == "run_id" else "f" * 64)
        with pytest.raises(BilqisError):
            snapshot.read(changed)
    changed = deepcopy(record)
    changed["measurements"][0]["accepted_generation"] = True
    with pytest.raises(BilqisError):
        snapshot.read(changed)
    changed = deepcopy(record)
    changed["measurements"].reverse()
    with pytest.raises(BilqisError):
        snapshot.read(changed)
    changed = deepcopy(record)
    changed["measurements"].append(deepcopy(changed["measurements"][0]))
    with pytest.raises(BilqisError):
        snapshot.read(changed)
    changed = deepcopy(record)
    del changed["measurements"][0]["comparison"]["scope_sha256"]
    with pytest.raises(BilqisError):
        snapshot.read(changed)
    changed = deepcopy(record)
    changed["measurements"][0]["comparison"]["extra"] = "unexpected"
    with pytest.raises(BilqisError):
        snapshot.read(changed)
    changed = deepcopy(record)
    changed["measurements"].pop()
    with pytest.raises(BilqisError):
        snapshot.read(changed)


def test_original_raw_record_cannot_mutate_snapshot():
    record = _record(1)
    snapshot = capture_accepted_baseline_snapshot(record)
    record["measurements"][0]["comparison"]["rubric_sha256"] = "f" * 64
    assert snapshot.ledger.measurements[0].comparison.rubric_sha256 == "3" * 64
    with pytest.raises(BilqisError):
        snapshot.read(record)
    assert snapshot.read(_record(1))[0] is snapshot.ledger


def test_semantically_equivalent_non_native_records_use_original_parser():
    record = _record(1)
    snapshot = capture_accepted_baseline_snapshot(record)
    equivalent = deepcopy(record)
    equivalent["measurements"][0]["comparison"]["evidence_stage"] = (
        EvidenceStage.FOUNDATION_ACQUISITION)
    ledger, digest = snapshot.read(equivalent)
    assert digest == snapshot.digest
    assert ledger is not snapshot.ledger
    assert ledger.measurements[0].comparison.evidence_stage is EvidenceStage.FOUNDATION_ACQUISITION
    assert capture_accepted_baseline_snapshot(equivalent) is None

    absent = capture_accepted_baseline_snapshot(None)
    explicit = capture_accepted_baseline_snapshot(BaselineLedger.empty().to_record())
    assert absent.read(BaselineLedger.empty().to_record())[1] == absent.digest
    assert explicit.read(None)[1] == explicit.digest
    assert absent.read(None)[0] is absent.ledger


def test_unowned_compatibility_path_does_not_hash_unless_requested():
    parent = SimpleNamespace(baseline_evidence=_record(1))
    cache = SimpleNamespace()
    def forbidden_digest(_ledger):
        raise AssertionError

    with patch.object(BaselineLedger, "digest", new=property(forbidden_digest)):
        ledger, digest = current_baseline_evidence(cache, parent)
        assert digest is None
        assert len(ledger.measurements) == 1
    assert current_baseline_evidence(cache, parent, include_digest=True)[1] == ledger.digest



def test_capture_freezes_one_record_before_typed_parse_and_rejects_drift():
    record = _record(1)
    original = BaselineLedger.from_optional_record

    def mutate_during_parse(private_record):
        assert private_record is not record
        record["measurements"][0]["comparison"]["rubric_sha256"] = "f" * 64
        return original(private_record)

    with patch.object(BaselineLedger, "from_optional_record", side_effect=mutate_during_parse):
        with pytest.raises(BilqisError):
            capture_accepted_baseline_snapshot(record)
