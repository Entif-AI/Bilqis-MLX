"""Gold-blind accepted-parent exact-miss identity and mint custody."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from weakref import WeakValueDictionary, finalize

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.capability_evaluation import _answer_identity
from bilqis_mlx.runtime.capability_retention import Assessment, EvidenceStage
from bilqis_mlx.semantics.domains import contract_digest


EXACT_MISS_SCHEMA = "bilqis.bamf.exact-miss-replay/v1"
EXACT_REPLAY_ROLE = "exact_miss_replay"
_SHA256_HEX_LENGTH = 64


def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


def _sha(value) -> bool:
    return (isinstance(value, str) and len(value) == _SHA256_HEX_LENGTH
            and all(char in "0123456789abcdef" for char in value))


def _record_digest(record: Mapping) -> str:
    return contract_digest({key: value for key, value in record.items()
                            if key != "exact_miss_sha256"})


def validate_exact_miss_record(record: Mapping) -> dict:
    """Validate one replay identity without exposing evaluator-private answer gold."""
    expected = {
        "schema", "run_id", "accepted_generation", "accepted_manifest_sha256",
        "parent_generation_sha256", "parent_assessment_sha256",
        "factory_release_sha256", "case_id", "capability_id", "source_family_id",
        "episode_id", "source_seed", "source_each", "source_row_sha256",
        "source_binding_sha256", "goal_sha256", "lowerer_sha256", "rubric_sha256",
        "source_sha256", "policy_sha256", "retention_policy_epoch_sha256",
        "exact_miss_sha256",
    }
    if (not isinstance(record, Mapping) or set(record) != expected
            or record.get("schema") != EXACT_MISS_SCHEMA
            or not isinstance(record.get("run_id"), str) or not record["run_id"]
            or type(record.get("accepted_generation")) is not int
            or record["accepted_generation"] < 0
            or any(not isinstance(record.get(key), str) or not record[key]
                   for key in ("case_id", "capability_id", "source_family_id", "episode_id"))
            or type(record.get("source_seed")) is not int or record["source_seed"] < 0
            or type(record.get("source_each")) is not int or record["source_each"] < 1
            or any(not _sha(record.get(key)) for key in (
                "accepted_manifest_sha256", "parent_generation_sha256",
                "parent_assessment_sha256", "factory_release_sha256",
                "source_row_sha256", "source_binding_sha256", "goal_sha256",
                "lowerer_sha256", "rubric_sha256", "source_sha256",
                "policy_sha256", "retention_policy_epoch_sha256",
                "exact_miss_sha256"))
            or record["exact_miss_sha256"] != _record_digest(record)):
        _invalid("BAMF_EXACT_MISS_REPLAY_IDENTITY_INVALID")
    return dict(record)


def _instrument_by_case(instruments) -> dict[str, object]:
    result = {}
    for instrument in tuple(instruments):
        case = getattr(instrument, "case", None)
        case_id = getattr(case, "case_id", None)
        if not isinstance(case_id, str) or not case_id:
            _invalid("BAMF_EXACT_MISS_REPLAY_INSTRUMENT_INVALID")
        existing = result.get(case_id)
        if existing is not None:
            prior = getattr(existing, "compiled_case", None)
            current = getattr(instrument, "compiled_case", None)
            if (getattr(prior, "identity_sha256", None)
                    != getattr(current, "identity_sha256", None)
                    or getattr(existing, "source_seed", None)
                    != getattr(instrument, "source_seed", None)
                    or getattr(existing, "source_each", None)
                    != getattr(instrument, "source_each", None)):
                _invalid("BAMF_EXACT_MISS_REPLAY_DUPLICATE_DRIFT")
            continue
        result[case_id] = instrument
    return result


@dataclass(frozen=True, init=False)
class AcceptedParentExactMissCapture:
    """Process-local proof that misses came from one accepted-parent assessment."""
    records: tuple[dict, ...]
    assessment_sha256: str
    parent_generation_sha256: str

    def __init__(self, *args, **kwargs):
        _invalid("BAMF_EXACT_MISS_CAPTURE_CALLER_CONSTRUCTION_FORBIDDEN")

    def __iter__(self):
        return iter(self.records)

    def __len__(self):
        return len(self.records)

    def __getitem__(self, index):
        return self.records[index]

    def __eq__(self, other):
        if type(other) is AcceptedParentExactMissCapture:
            return self.records == other.records
        if isinstance(other, tuple):
            return self.records == other
        return NotImplemented


def _new_capture_owner():
    issued = WeakValueDictionary()
    issued_record_digests = {}

    def issue(records, assessment):
        records = tuple(validate_exact_miss_record(item) for item in records)
        assessment_sha256 = assessment.digest()
        if any(
                item["parent_assessment_sha256"] != assessment_sha256
                or item["parent_generation_sha256"] != assessment.generation_digest
                for item in records):
            _invalid("BAMF_EXACT_MISS_CAPTURE_DRIFT")
        capture = object.__new__(AcceptedParentExactMissCapture)
        object.__setattr__(capture, "records", records)
        object.__setattr__(capture, "assessment_sha256", assessment_sha256)
        object.__setattr__(capture, "parent_generation_sha256", assessment.generation_digest)
        identity = id(capture)
        issued[identity] = capture
        issued_record_digests[identity] = tuple(
            contract_digest(record) for record in records)
        finalize(capture, issued_record_digests.pop, identity, None)
        return capture

    def require(capture):
        if (type(capture) is not AcceptedParentExactMissCapture
                or issued.get(id(capture)) is not capture):
            _invalid("BAMF_C05_EXACT_MISS_CAPTURE_REQUIRED")
        records = tuple(validate_exact_miss_record(item) for item in capture.records)
        if (tuple(contract_digest(record) for record in records)
                != issued_record_digests.get(id(capture)) or any(
                item["parent_assessment_sha256"] != capture.assessment_sha256
                or item["parent_generation_sha256"] != capture.parent_generation_sha256
                for item in records)):
            _invalid("BAMF_EXACT_MISS_CAPTURE_DRIFT")
        return records

    return issue, require


_issue_capture, require_accepted_parent_exact_miss_capture = _new_capture_owner()


def capture_accepted_parent_exact_misses(
        assessment: Assessment, instruments, *, run_id: str,
        accepted_generation: int, accepted_manifest_sha256: str,
        factory_release_sha256: str,
        retention_policy_epoch_sha256: str) -> AcceptedParentExactMissCapture:
    """Mint exact misses only from independently scored accepted-parent C05 evidence."""
    if (type(assessment) is not Assessment
            or assessment.cohort.evidence_stage is not EvidenceStage.FOUNDATION_ACQUISITION
            or not isinstance(run_id, str) or not run_id
            or type(accepted_generation) is not int or accepted_generation < 0
            or not _sha(accepted_manifest_sha256)
            or not _sha(factory_release_sha256)
            or not _sha(retention_policy_epoch_sha256)):
        _invalid("BAMF_EXACT_MISS_REPLAY_ASSESSMENT_INVALID")
    assessment.__post_init__()
    by_case = _instrument_by_case(instruments)
    if not {case.case_id for case in assessment.cohort.cases} <= set(by_case):
        _invalid("BAMF_EXACT_MISS_REPLAY_INSTRUMENT_COVERAGE_INVALID")
    misses = {}
    assessment_sha = assessment.digest()
    for case, result in zip(assessment.cohort.cases, assessment.results, strict=True):
        if _answer_identity(result.answer) == _answer_identity(case.gold):
            continue
        instrument = by_case[case.case_id]
        template = getattr(getattr(instrument, "compiled_case", None), "task_template", None)
        seed = getattr(instrument, "source_seed", None)
        each = getattr(instrument, "source_each", None)
        if (template is None or type(seed) is not int or seed < 0
                or type(each) is not int or each < 1
                or getattr(template, "source_row_id", None) != case.case_id
                or not all(_sha(getattr(template, name, None)) for name in (
                    "source_row_sha256", "source_binding_sha256", "lowerer_sha256"))):
            _invalid("BAMF_EXACT_MISS_REPLAY_INSTRUMENT_INVALID")
        body = {
            "schema": EXACT_MISS_SCHEMA, "run_id": run_id,
            "accepted_generation": accepted_generation,
            "accepted_manifest_sha256": accepted_manifest_sha256,
            "parent_generation_sha256": assessment.generation_digest,
            "parent_assessment_sha256": assessment_sha,
            "factory_release_sha256": factory_release_sha256,
            "case_id": case.case_id, "capability_id": case.capability_id,
            "source_family_id": case.source_family_id, "episode_id": case.episode_id,
            "source_seed": seed, "source_each": each,
            "source_row_sha256": template.source_row_sha256,
            "source_binding_sha256": template.source_binding_sha256,
            "goal_sha256": contract_digest(case.goal),
            "lowerer_sha256": template.lowerer_sha256,
            "rubric_sha256": assessment.cohort.rubric_sha256,
            "source_sha256": assessment.cohort.source_sha256,
            "policy_sha256": assessment.cohort.policy_sha256,
            "retention_policy_epoch_sha256": retention_policy_epoch_sha256,
        }
        record = {**body, "exact_miss_sha256": contract_digest(body)}
        validate_exact_miss_record(record)
        misses[record["exact_miss_sha256"]] = record
    return _issue_capture(tuple(misses[key] for key in sorted(misses)), assessment)
