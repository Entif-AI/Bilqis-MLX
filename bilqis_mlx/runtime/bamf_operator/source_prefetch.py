"""CPU-only source preparation for the persistent BAMF operator."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
import time

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.factory.teaching import optional_teaching_rows
from bilqis_mlx.runtime.source_prefetch import (
    ImmutableSourcePacket,
    SCHEMA,
    SOURCE_WORKER_COUNTS,
    thaw_source_packet,
)
from bilqis_mlx.semantics.domains import contract_digest
from .session_parts.lesson_budget import budget_plan
from .session_parts.rehearsal import materialize_rehearsal_rows
from .session_parts.fresh_support import materialize_fresh_support
from .source_prefetch_contracts import (
    REQUEST_SCHEMA, prepare_priority_source_packet, priority_source_request,
)


SERIAL_SOURCE_WORKERS = 0
NATIVE_SOURCE_WORKER_COUNTS = (SERIAL_SOURCE_WORKERS, *SOURCE_WORKER_COUNTS)
PRIMARY_TARGET_STEP_SEED_SCHEMA = "bilqis.bamf.primary-target-step-seed/v1"
FRESH_PRIMARY_PER_STEP_ENV = "BILQIS_FRESH_PRIMARY_PER_STEP"


def _invalid(reason: str):
    ErrorBus.raise_(SCHOOL.BAMF_RESOURCES.INVALID, reason=reason)


@dataclass
class SourcePrefetchMetrics:
    submitted_steps: int = 0
    prepared_steps: int = 0
    serial_steps: int = 0
    wait_seconds: float = 0.0
    overlap_seconds: float = 0.0
    pipeline_submitted_steps: int = 0
    pipeline_prepared_steps: int = 0
    pipeline_discarded_steps: int = 0
    pipeline_discarded_preparation_seconds: float = 0.0
    pipeline_host_preparation_seconds: float = 0.0
    pipeline_host_overlap_seconds: float = 0.0
    pipeline_host_wait_seconds: float = 0.0
    pipeline_accelerator_wait_for_host_seconds: float = 0.0


@dataclass(frozen=True)
class CandidateLessonRows:
    direct: tuple
    prior: tuple = ()
    preservation: tuple = ()
    retention_support: tuple = ()
    exact_replay: tuple = ()
    enrichment: tuple = ()
    rehearsal_bindings: tuple = ()
    rehearsal_authorities: tuple = ()
    fresh_support: tuple = ()
    fresh_support_binding: dict | None = None
    fresh_support_authority: object = None
    fresh_support_unavailable_reason: str | None = None
    fresh_support_depth_control: str | None = None
    prefetch_identity: str | None = None
    exact_replay_unavailable_reason: str | None = None
    exact_replay_selected_sha256: str | None = None
    source_seed: int | None = None

    @property
    def delivered(self) -> tuple:
        return (
            *self.direct, *self.prior, *self.preservation,
            *self.retention_support, *self.exact_replay, *self.enrichment,
            *self.fresh_support)

    @property
    def rehearsal_by_id(self) -> dict[str, str]:
        return {
            **{row["id"]: "prior" for row in self.prior},
            **{row["id"]: "preservation" for row in self.preservation},
            **{row["id"]: "retention_support" for row in self.retention_support},
            **{row["id"]: "exact_miss_replay" for row in self.exact_replay},
        }

    @property
    def rehearsal_bindings_by_id(self) -> dict[str, dict]:
        return {item["row_id"]: item for item in self.rehearsal_bindings}

    @property
    def rehearsal_authorities_by_id(self) -> dict[str, object]:
        return dict(self.rehearsal_authorities)

    @property
    def fresh_support_by_id(self) -> dict[str, str]:
        return {row["id"]: "fresh_support" for row in self.fresh_support}


class CandidateSourceLane:
    """Schedule exact future source packets without owning neural state."""

    def __init__(self, selection, source_context, parent, horizon: int, *,
                 rehearsal_plan=None,
                 policy_support_enabled: bool = False,
                 workers: int, executor, metrics: SourcePrefetchMetrics):
        if (type(workers) is not int or workers not in NATIVE_SOURCE_WORKER_COUNTS
                or (workers == SERIAL_SOURCE_WORKERS) != (executor is None)
                or type(policy_support_enabled) is not bool):
            _invalid("BAMF_SOURCE_PREFETCH_WORKER_CONFIGURATION_INVALID")
        self.selection = selection
        self.source_context = source_context
        self.parent = parent
        self.horizon = horizon
        self.workers = workers
        self.executor = executor
        self.metrics = metrics
        self.rehearsal_plan = rehearsal_plan
        self.policy_support_enabled = policy_support_enabled
        # ADR-163: the selected, source-authorized primary offer is a visit-level
        # lesson. Keep the former cadence available only for an explicit A/B trial.
        self.fresh_primary_per_step = os.environ.get(FRESH_PRIMARY_PER_STEP_ENV) == "1"
        self.pending = {}
        self.rehearsal_custody = {}
        self.rehearsal_unavailable_custody = {}
        self.rehearsal_selected_custody = {}
        self.fresh_support_custody = {}
        if workers:
            for ordinal in range(1, min(workers, horizon) + 1):
                self._submit(ordinal)

    def _step_target_seed(self, ordinal):
        offer = self.selection.offer
        authority = offer.source_authority
        payload = "|".join((
            PRIMARY_TARGET_STEP_SEED_SCHEMA,
            self.selection.visit.identity.visit_id,
            offer.accepted_manifest_sha256,
            offer.generation_binding,
            offer.release_sha256,
            offer.capability_id,
            str(offer.source_seed),
            str(offer.source_each),
            offer.source_family_id,
            offer.source_binding_digest,
            authority.content_sha256,
            str(ordinal),
        ))
        return int.from_bytes(hashlib.sha256(payload.encode()).digest()[:8], "big")

    def _require_current_offer(self):
        offer = self.selection.offer
        require_current = getattr(offer, "require_qualified_current", None)
        if callable(require_current):
            require_current(self.source_context, self.parent)
        release = self.source_context.release
        binding = release.source_bindings.by_capability[offer.capability_id]
        if (release.release_sha256 != offer.release_sha256
                or contract_digest(binding) != offer.source_binding_digest):
            _invalid("BAMF_SOURCE_PREFETCH_CURRENTNESS_DRIFT")

    def _target_batch(self, ordinal):
        offer = self.selection.offer
        if (not self.policy_support_enabled or not self.fresh_primary_per_step
                or ordinal == 1):
            return None
        seed = self._step_target_seed(ordinal)
        from bilqis_mlx.runtime.source_batch_authority import draw_distinct_priority_rows
        return draw_distinct_priority_rows(self.source_context,
            seed=seed, capability=offer.capability_id, each=offer.source_each)

    def _enrichment_rows(self, seed):
        source_registry = getattr(self.source_context, "source_registry", None)
        graph = getattr(self.source_context, "graph", None)
        if source_registry is None or graph is None:
            return ()
        return optional_teaching_rows(
            getattr(self.source_context, "source_root", None), graph,
            self.source_context.release, source_registry,
            capability=self.selection.offer.capability_id,
            seed=seed, enabled=True)

    def _request(self, ordinal):
        self._require_current_offer()
        target_batch = self._target_batch(ordinal)
        if (self.policy_support_enabled and self.rehearsal_plan is not None
                and getattr(self.rehearsal_plan, "taught_reference", None) is not None):
            from .session_parts._candidate.taught_reference import reference_primary_batch
            offer = self.selection.offer
            target_batch = reference_primary_batch(
                self.source_context, self.rehearsal_plan, target_batch or
                (offer.rows(), offer.source_authority, offer.source_seed))
        if target_batch is None:
            target_rows = self.selection.offer.rows()
            target_seed = self.selection.offer.source_seed
        else:
            target_rows, _target_authority, target_seed = target_batch
        enrichment_rows = self._enrichment_rows(target_seed)
        plan = self.rehearsal_plan
        fresh_slot = self.policy_support_enabled
        bounded = fresh_slot and plan is not None
        if bounded:
            plan, enrichment_rows, fresh_slot = budget_plan(
                plan, target_rows, ordinal, enrichment_rows, self.selection.visit.identity.visit_id)
        rehearsal = (
            None if plan is None else
            materialize_rehearsal_rows(
                self.source_context, plan, ordinal,
                reserved_rows=(*target_rows, *enrichment_rows)))
        self.rehearsal_custody[ordinal] = (
            () if rehearsal is None else rehearsal.authorities)
        self.rehearsal_unavailable_custody[ordinal] = (
            None if rehearsal is None else rehearsal.exact_replay_unavailable_reason)
        self.rehearsal_selected_custody[ordinal] = (
            None if rehearsal is None else rehearsal.exact_replay_selected_sha256)
        fresh_support = None
        if fresh_slot:
            rehearsal_rows = () if rehearsal is None else (
                *rehearsal.prior, *rehearsal.preservation,
                *rehearsal.retention_support, *rehearsal.exact_replay)
            fresh_support = materialize_fresh_support(
                self.source_context, self.selection, self.rehearsal_plan, ordinal,
                reserved_rows=(
                    *target_rows, *rehearsal_rows, *enrichment_rows))
            self.fresh_support_custody[ordinal] = fresh_support.authority
        return priority_source_request(
            self.selection, self.source_context, self.parent, ordinal,
            enrichment_rows=enrichment_rows,
            rehearsal_plan=self.rehearsal_plan, rehearsal=rehearsal,
            fresh_support=fresh_support, target_batch=target_batch, bounded=bounded)

    def _submit(self, ordinal):
        request = self._request(ordinal)
        self.pending[ordinal] = (
            request, time.monotonic(),
            self.executor.submit(prepare_priority_source_packet, request))
        self.metrics.submitted_steps += 1

    def lesson(self, ordinal: int) -> CandidateLessonRows:
        if self.workers:
            request, submitted_at, future = self.pending.pop(ordinal)
            wait_started = time.monotonic()
            packet = future.result()
            self.metrics.wait_seconds += time.monotonic() - wait_started
            self.metrics.overlap_seconds += max(0.0, wait_started - submitted_at)
            next_ordinal = ordinal + self.workers
            if next_ordinal <= self.horizon:
                self._submit(next_ordinal)
            self.metrics.prepared_steps += 1
        else:
            request = self._request(ordinal)
            wait_started = time.monotonic()
            packet = prepare_priority_source_packet(request)
            self.metrics.wait_seconds += time.monotonic() - wait_started
            self.metrics.serial_steps += 1
        self._require_current_offer()
        if (type(packet) is not ImmutableSourcePacket
                or packet.identity != request["identity"]):
            _invalid("BAMF_SOURCE_PREFETCH_PACKET_IDENTITY_DRIFT")
        payload = thaw_source_packet(packet)
        if (not isinstance(payload, dict) or payload.get("schema") != SCHEMA
                or payload.get("identity") != request["identity"]
                or not isinstance(payload.get("prior"), list)
                or not isinstance(payload.get("preservation"), list)
                or not isinstance(payload.get("retention_support"), list)
                or not isinstance(payload.get("exact_replay", []), list)):
            _invalid("BAMF_SOURCE_PREFETCH_PACKET_INVALID")
        rows = payload.get("fresh")
        enrichment = payload.get("teaching_enrichment_rows")
        if not isinstance(rows, list) or len(rows) != request["source_each"]:
            _invalid("BAMF_SOURCE_PREFETCH_PACKET_INVALID")
        if (not isinstance(enrichment, list)
                or any(type(row) is not dict for row in enrichment)):
            _invalid("BAMF_SOURCE_PREFETCH_PACKET_INVALID")
        fresh_support = payload.get("fresh_support", [])
        fresh_binding = payload.get("fresh_support_binding")
        fresh_control = payload.get("fresh_support_depth_control")
        fresh_reason = payload.get("fresh_support_unavailable_reason")
        if (not isinstance(fresh_support, list)
                or any(type(row) is not dict for row in fresh_support)):
            _invalid("BAMF_SOURCE_PREFETCH_PACKET_INVALID")
        fresh_authority = self.fresh_support_custody.pop(ordinal, None)
        if fresh_support and fresh_authority is None:
            _invalid("BAMF_SOURCE_PREFETCH_FRESH_SUPPORT_AUTHORITY_MISSING")
        return CandidateLessonRows(
            tuple(rows), tuple(payload["prior"]), tuple(payload["preservation"]),
            tuple(payload["retention_support"]), tuple(payload.get("exact_replay", ())),
            tuple(enrichment),
            tuple(request.get("rehearsal_bindings", ())),
            tuple(self.rehearsal_custody.pop(ordinal, ())),
            tuple(fresh_support), fresh_binding, fresh_authority,
            fresh_reason, fresh_control, request["identity"],
            self.rehearsal_unavailable_custody.pop(ordinal, None),
            self.rehearsal_selected_custody.pop(ordinal, None),
            request["source_seed"])

    def rows(self, ordinal: int):
        return self.lesson(ordinal).direct
