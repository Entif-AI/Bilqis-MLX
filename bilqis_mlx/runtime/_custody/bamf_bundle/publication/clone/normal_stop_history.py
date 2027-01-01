"""Source-only native normal-stop observations, never an accepted event or resume grant."""
from __future__ import annotations

from dataclasses import dataclass
import math

from bilqis_mlx.runtime.bamf_operator.session_parts.stop_receipt import (
    RUN_STOP_EVENT, RUN_STOP_POLICY_VERSION, _decode_run_stop_receipt, _resume_state,
)

from ...records import invalid, sha
from ..accepted_authority_checkpoint import AcceptedAuthorityCheckpoint


NORMAL_STOP_OBSERVATION_FAMILY = "NATIVE_RUN_STOP_OBSERVATION"
_HEADER_FIELDS = frozenset({
    "event", "generation", "accepted_manifest_sha256", "optimizer_step",
    "stop_reason", "visits_this_command", "safe_resume_available",
    "resume_disposition", "receipt_sha256", "run_stop_receipt",
})
_RECEIPT_FIELDS = frozenset({
    "schema", "policy_version", "run_id", "accepted_manifest_sha256",
    "accepted_generation", "checkpoint_identity_sha256", "optimizer_step",
    "stop_reason", "configured", "elapsed_seconds", "visits", "accepted_visits",
    "rejected_visits", "skipped_visits", "admission_status", "admission_advances",
    "resource_witness", "safe_resume_available", "resume_disposition",
    "normal_stop", "receipt_sha256",
})
_CONFIG_FIELDS = frozenset({
    "minutes", "max_visits", "steps_per_visit", "logical_batch_size",
    "reserve_gib", "source_prefetch_workers",
})


@dataclass(frozen=True)
class JournalStopObservationWitness:
    """Line occurrence identity is separate from native unique event identity."""
    line_ordinal: int
    generation: int
    receipt_sha256: str
    accepted_checkpoint_sha256: str
    line_sha256: str
    family: str = NORMAL_STOP_OBSERVATION_FAMILY


def _nonnegative_number(value):
    return (type(value) is int and value >= 0
            or type(value) is float and math.isfinite(value) and value >= 0)


def _require_receipt_shape(receipt):
    if set(receipt) != _RECEIPT_FIELDS:
        invalid("BAMF_CLONE_STOP_OBSERVATION_DRIFT")
    configured, resource = receipt["configured"], receipt["resource_witness"]
    if (receipt["policy_version"] != RUN_STOP_POLICY_VERSION
            or receipt["normal_stop"] is not True
            or not isinstance(receipt["stop_reason"], str) or not receipt["stop_reason"]
            or not isinstance(configured, dict) or set(configured) != _CONFIG_FIELDS
            or not isinstance(resource, dict) or type(resource.get("sufficient")) is not bool):
        invalid("BAMF_CLONE_STOP_OBSERVATION_DRIFT")
    counts = (receipt["visits"], receipt["accepted_visits"], receipt["rejected_visits"],
              receipt["skipped_visits"], receipt["admission_advances"],
              configured["max_visits"], configured["steps_per_visit"],
              configured["logical_batch_size"], configured["source_prefetch_workers"])
    if (any(type(count) is not int or count < 0 for count in counts)
            or not _nonnegative_number(receipt["elapsed_seconds"])
            or not _nonnegative_number(configured["minutes"])
            or not _nonnegative_number(configured["reserve_gib"])
            or (receipt["admission_status"] is not None and not isinstance(receipt["admission_status"], str))):
        invalid("BAMF_CLONE_STOP_OBSERVATION_DRIFT")


def _require_parent_and_header(event, receipt, checkpoint):
    safe_resume, disposition = _resume_state(receipt["stop_reason"])
    if (type(receipt["accepted_generation"]) is not int or type(receipt["optimizer_step"]) is not int
            or type(event["generation"]) is not int or type(event["optimizer_step"]) is not int
            or type(event["visits_this_command"]) is not int
            or type(event["safe_resume_available"]) is not bool
            or type(receipt["safe_resume_available"]) is not bool
            or receipt["run_id"] != checkpoint.run_id
            or receipt["accepted_generation"] != checkpoint.generation
            or receipt["accepted_manifest_sha256"] != checkpoint.manifest_sha256
            or receipt["optimizer_step"] != checkpoint.optimizer_step
            or receipt["checkpoint_identity_sha256"] != checkpoint.candidate_identity_sha256
            or event["generation"] != receipt["accepted_generation"]
            or event["visits_this_command"] != receipt["visits"]
            or receipt["safe_resume_available"] != safe_resume
            or receipt["resume_disposition"] != disposition
            or any(event[key] != receipt[key] for key in (
                "accepted_manifest_sha256", "optimizer_step", "stop_reason",
                "safe_resume_available", "resume_disposition"))):
        invalid("BAMF_CLONE_STOP_OBSERVATION_DRIFT")


def observe_native_run_stop(event, line: bytes, ordinal: int,
                            checkpoint: AcceptedAuthorityCheckpoint) -> JournalStopObservationWitness:
    """Bind a historic observation to the caller's authenticated accepted parent.

    The caller verifies the exact canonical line and complete-outbox chronology.
    Historical resource and resume fields are not evaluated for new execution.
    """
    if (type(checkpoint) is not AcceptedAuthorityCheckpoint or checkpoint.generation < 1
            or type(ordinal) is not int or ordinal < 1
            or set(event) != _HEADER_FIELDS or event["event"] != RUN_STOP_EVENT):
        invalid("BAMF_CLONE_STOP_OBSERVATION_DRIFT")
    receipt = _decode_run_stop_receipt(event)
    _require_receipt_shape(receipt)
    _require_parent_and_header(event, receipt, checkpoint)
    return JournalStopObservationWitness(ordinal, checkpoint.generation, receipt["receipt_sha256"],
                                         checkpoint.digest, sha(line))
