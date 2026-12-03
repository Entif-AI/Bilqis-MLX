"""C05-backed exact-miss replay authority and durable authority records."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from weakref import WeakValueDictionary, finalize

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.semantics.domains import contract_digest

from .identity import validate_exact_miss_record


EXACT_MISS_AUTHORITY_SCHEMA = "bilqis.bamf.exact-miss-authority/v1"
_SHA256_HEX_LENGTH = 64


def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_CURRICULUM.INVALID, reason=reason)


def _sha(value) -> bool:
    return (isinstance(value, str) and len(value) == _SHA256_HEX_LENGTH
            and all(char in "0123456789abcdef" for char in value))


@dataclass(frozen=True, init=False)
class ExactMissAuthority:
    """Process-local proof that an issued C05 evaluation minted these misses."""
    decision_evidence_sha256: str
    parent_candidate_sha256: str
    parent_generation_sha256: str
    exact_miss_sha256: tuple[str, ...]
    parent_assessment_sha256: tuple[str, ...]

    def __init__(self, *args, **kwargs):
        _invalid("BAMF_EXACT_MISS_AUTHORITY_CALLER_CONSTRUCTION_FORBIDDEN")


def _new_authority_owner():
    issued = WeakValueDictionary()
    issued_state = {}

    def issue(evaluation):
        from bilqis_mlx.runtime._factory_identity_evaluation import _require_factory_evaluation
        _require_factory_evaluation(evaluation)
        misses = tuple(evaluation.accepted_parent_exact_misses)
        if not misses:
            return None
        records = tuple(validate_exact_miss_record(item) for item in misses)
        item = object.__new__(ExactMissAuthority)
        object.__setattr__(item, "decision_evidence_sha256", evaluation.decision.evidence_sha256)
        object.__setattr__(item, "parent_candidate_sha256", evaluation.parent_candidate_sha256)
        object.__setattr__(item, "parent_generation_sha256", evaluation.decision.parent_generation)
        object.__setattr__(item, "exact_miss_sha256", tuple(
            record["exact_miss_sha256"] for record in records))
        object.__setattr__(item, "parent_assessment_sha256", tuple(sorted({
            record["parent_assessment_sha256"] for record in records})))
        identity = id(item)
        issued[identity] = item
        issued_state[identity] = (
            item.decision_evidence_sha256, item.parent_candidate_sha256,
            item.parent_generation_sha256,
            item.exact_miss_sha256, item.parent_assessment_sha256)
        finalize(item, issued_state.pop, identity, None)
        return item

    def require(value, evidence):
        state = (
            value.decision_evidence_sha256, value.parent_candidate_sha256,
            value.parent_generation_sha256,
            value.exact_miss_sha256, value.parent_assessment_sha256,
        ) if type(value) is ExactMissAuthority else None
        if (type(value) is not ExactMissAuthority
                or issued.get(id(value)) is not value
                or issued_state.get(id(value)) != state):
            _invalid("BAMF_EXACT_MISS_AUTHORITY_INVALID")
        misses = tuple(validate_exact_miss_record(item)
                       for item in evidence.get("exact_misses", ()))
        decision = evidence.get("decision")
        if (not isinstance(decision, dict)
                or decision.get("evidence_sha256") != value.decision_evidence_sha256
                or decision.get("parent_generation") != value.parent_candidate_sha256
                or tuple(item["exact_miss_sha256"] for item in misses)
                != value.exact_miss_sha256
                or tuple(sorted({item["parent_assessment_sha256"] for item in misses}))
                != value.parent_assessment_sha256
                or any(item["parent_generation_sha256"] != value.parent_generation_sha256
                       for item in misses)):
            _invalid("BAMF_EXACT_MISS_AUTHORITY_DRIFT")
        body = {
            "schema": EXACT_MISS_AUTHORITY_SCHEMA,
            "decision_evidence_sha256": value.decision_evidence_sha256,
            "parent_generation_sha256": value.parent_generation_sha256,
            "exact_miss_sha256": list(value.exact_miss_sha256),
            "parent_assessment_sha256": list(value.parent_assessment_sha256),
        }
        return {**body, "authority_sha256": contract_digest(body)}

    return issue, require


issue_exact_miss_authority, require_exact_miss_authority = _new_authority_owner()


def validate_exact_miss_authority_record(record: Mapping, misses) -> dict:
    expected = {
        "schema", "decision_evidence_sha256", "parent_generation_sha256",
        "exact_miss_sha256", "parent_assessment_sha256", "authority_sha256",
    }
    if (not isinstance(record, Mapping) or set(record) != expected
            or record.get("schema") != EXACT_MISS_AUTHORITY_SCHEMA
            or not _sha(record.get("decision_evidence_sha256"))
            or not _sha(record.get("parent_generation_sha256"))
            or not isinstance(record.get("exact_miss_sha256"), list)
            or not isinstance(record.get("parent_assessment_sha256"), list)
            or any(not _sha(value) for value in (
                *record["exact_miss_sha256"], *record["parent_assessment_sha256"]))):
        _invalid("BAMF_EXACT_MISS_AUTHORITY_INVALID")
    body = {key: value for key, value in record.items() if key != "authority_sha256"}
    if (record["authority_sha256"] != contract_digest(body)
            or record["exact_miss_sha256"]
            != [item["exact_miss_sha256"] for item in misses]
            or record["parent_assessment_sha256"] != sorted({
                item["parent_assessment_sha256"] for item in misses})
            or any(item["parent_generation_sha256"]
                   != record["parent_generation_sha256"] for item in misses)):
        _invalid("BAMF_EXACT_MISS_AUTHORITY_DRIFT")
    return dict(record)
