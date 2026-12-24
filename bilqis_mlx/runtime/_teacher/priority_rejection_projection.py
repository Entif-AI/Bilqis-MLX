"""Append-only cursor for one authenticated rejection projection."""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Callable

from .priority_rejection_journal import (
    _DIVERGED, _TAINTED, _TRUSTED, _UNTRACKED, baseline_journal_state,
    journal_state_status,
)
from .priority_rejection_projection_state import SCHEMA, persist_if_due, restore


class RejectionRows(Sequence):
    """O(1) immutable-length view over append-only projected rows."""

    __slots__ = ("_length", "_rows", "_start", "_evidence", "cursor_token")

    def __init__(self, rows, length, start=0, *, evidence=None, cursor_token=None):
        self._rows = rows
        self._length = length
        self._start = start
        self._evidence = evidence
        self.cursor_token = cursor_token

    def __len__(self):
        return self._length

    def __iter__(self) -> Iterator:
        for index in range(self._length):
            yield self[index]

    def __getitem__(self, index):
        if isinstance(index, slice):
            start, stop, step = index.indices(self._length)
            return tuple(
                self[position] for position in range(start, stop, step))
        if index < 0:
            index += self._length
        if not 0 <= index < self._length:
            raise IndexError(index)
        position = self._start + index
        row = self._rows[position]
        return row if self._evidence is None else (*row, self._evidence[position])

    def __eq__(self, other):
        if not isinstance(other, Sequence):
            return NotImplemented
        return len(self) == len(other) and all(
            left == right for left, right in zip(self, other))

    def __repr__(self):
        return repr(tuple(self))


@dataclass
class RejectionProjection:
    """Derived current-generation rows plus the verified journal position."""

    offset: int = 0
    rows: list[tuple[str, str, str, str]] = field(default_factory=list)
    evidence_rows: list[dict] = field(default_factory=list)
    weakness_rows: list[dict] = field(default_factory=list)
    seen_receipts: set[str] = field(default_factory=set)
    capability_counts: dict[str, int] = field(default_factory=dict)
    reason_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    consecutive_interference: dict[str, int] = field(default_factory=dict)
    last_positions: dict[str, int] = field(default_factory=dict)
    legacy_capabilities: set[str] = field(default_factory=set)
    global_order_started: bool = False
    global_order_start: int | None = None
    ledger_identity: tuple[int, int] | None = None
    hydrated: bool = False
    lock: Lock = field(default_factory=Lock, repr=False)
    _live_plane: object | None = field(default=None, repr=False)
    _outcome_epoch: object = field(default_factory=object, repr=False)
    _checkpoint_rows: int | None = field(default=None, repr=False)
    # Derived only from authenticated current-generation evidence. Do not persist
    # a second copy of the journal; cold restore indexes the existing rows once.
    _exact_miss_cursor: int = field(default=0, repr=False)
    _exact_miss_attempted: set[str] = field(default_factory=set, repr=False)
    _exact_miss_owners: dict = field(default_factory=dict, repr=False)
    _exact_miss_available: dict = field(default_factory=dict, repr=False)
    _exact_miss_views: dict = field(default_factory=dict, repr=False)

    def refresh(
        self,
        run_dir: Path,
        projection_key: str,
        plane,
        validate: Callable[
            [dict],
            tuple[
                str, tuple[str, str, str, str], int | None, int | None,
                tuple[dict, ...],
            ] | None,
        ],
        invalid: Callable[[str], None],
        *, rejection_generation: int | None = None,
    ) -> RejectionRows:
        with self.lock:
            return self._refresh(run_dir, projection_key, plane, validate, invalid,
                                 rejection_generation)

    def _refresh(self, run_dir, projection_key, plane, validate, invalid,
                 rejection_generation):
        journal = Path(run_dir) / "events.jsonl"
        if not journal.exists():
            if self.offset or self.rows:
                self._reset()
            plane.sync_event_ledger(run_dir)
            return self.rows_view()
        if journal.is_symlink() or not journal.is_file():
            invalid("BAMF_PRIORITY_REJECTION_JOURNAL_INVALID")
        before = journal.stat()
        status = journal_state_status(journal, before)
        if status in (_DIVERGED, _TAINTED):
            invalid("BAMF_PRIORITY_REJECTION_JOURNAL_INVALID")
        if status == _UNTRACKED and not baseline_journal_state(journal, before):
            invalid("BAMF_PRIORITY_REJECTION_JOURNAL_INVALID")
        if rejection_generation is not None and self._unchanged(plane, before, status):
            return self.rows_view()
        if not self.hydrated:
            state = plane.event_projection_state(run_dir, projection_key, SCHEMA)
            if state is not None and restore(self, state["payload"]):
                self.offset = state["indexed_bytes"]
                self.ledger_identity = state["ledger_identity"]
            self.hydrated = True
        tail_options = ({} if rejection_generation is None else
                        {"rejection_generation": rejection_generation})
        payload = plane.indexed_event_tail(run_dir, self.offset, **tail_options)
        identity = payload["ledger_identity"]
        if payload["rebuilt"] or (
                self.ledger_identity is not None and identity != self.ledger_identity):
            self._reset(keep_hydrated=True)
            payload = plane.indexed_event_tail(run_dir, 0, **tail_options)
            identity = payload["ledger_identity"]
        previous_count = len(self.rows)
        self._ingest(payload["events"], validate, invalid)
        self.offset = payload["indexed_bytes"]
        self.ledger_identity = identity
        persist_if_due(self, plane, run_dir, projection_key, previous_count,
                       strict=rejection_generation is None)
        after = journal.stat()
        after_status = journal_state_status(journal, after)
        if after_status == _UNTRACKED:
            baseline_journal_state(journal, after)
        elif after_status in (_DIVERGED, _TAINTED):
            invalid("BAMF_PRIORITY_REJECTION_JOURNAL_INVALID")
        self._live_plane = plane
        return self.rows_view()

    def _unchanged(self, plane, observed, status):
        return (status == _TRUSTED and self.hydrated and self._live_plane is plane
                and self.ledger_identity == (observed.st_dev, observed.st_ino)
                and self.offset == observed.st_size)

    def _ingest(self, events, validate, invalid):
        for event in events:
            if not isinstance(event, dict):
                continue
            item = validate(event)
            if item is None:
                continue
            self._accept(item, invalid)

    def _accept(self, item, invalid):
        receipt_sha256, row, ordinal, journal_ordinal, weaknesses, evidence = item
        if receipt_sha256 in self.seen_receipts:
            return
        capability = row[0]
        count = self.capability_counts.get(capability, 0)
        expected_global = len(self.rows) + 1
        self._require_order(
            capability, journal_ordinal, ordinal, expected_global, count, invalid)
        self.seen_receipts.add(receipt_sha256)
        self.capability_counts[capability] = count + 1
        reason = row[2]
        reasons = self.reason_counts.setdefault(capability, {})
        reasons[reason] = reasons.get(reason, 0) + 1
        self.consecutive_interference[capability] = (
            0 if reason == "NO_MEASURABLE_TARGET_GAIN"
            else self.consecutive_interference.get(capability, 0) + 1
        )
        if journal_ordinal is not None or len(self.legacy_capabilities) <= 1:
            self.last_positions[capability] = expected_global
        self.rows.append(row)
        self.evidence_rows.append(evidence)
        self.weakness_rows.extend(weaknesses)

    def _require_order(
            self, capability, journal_ordinal, ordinal, expected_global, count, invalid):
        if journal_ordinal is not None:
            if journal_ordinal != expected_global:
                invalid("BAMF_PRIORITY_REJECTION_ORDER_INVALID")
            if not self.global_order_started:
                self.global_order_start = len(self.rows)
            self.global_order_started = True
        elif self.global_order_started:
            invalid("BAMF_PRIORITY_REJECTION_ORDER_INVALID")
        else:
            self.legacy_capabilities.add(capability)
            if len(self.legacy_capabilities) > 1:
                self.last_positions.clear()
            if ordinal is None and count:
                # Legacy rows without a global ordinal can still contribute one
                # independently authenticated rejection per capability. A second
                # row for that capability needs the per-capability attempt ordinal.
                invalid("BAMF_PRIORITY_REJECTION_ORDER_INVALID")
        if ordinal is not None and ordinal != count + 1:
            invalid("BAMF_PRIORITY_REJECTION_ORDER_INVALID")

    def rows_view(self):
        return RejectionRows(self.rows, len(self.rows))

    def ordered_rows_view(self):
        start = self.global_order_start
        if len(self.legacy_capabilities) <= 1:
            return RejectionRows(self.rows, len(self.rows))
        if start is None:
            return RejectionRows(self.rows, 0)
        return RejectionRows(self.rows, len(self.rows) - start, start)

    def outcomes_view(self):
        with self.lock:
            return RejectionRows(
                self.rows, len(self.rows), evidence=self.evidence_rows,
                cursor_token=self._outcome_epoch)

    def next_ordinals(self, capability):
        with self.lock:
            return len(self.rows) + 1, self.capability_counts.get(capability, 0) + 1

    def pressure(self, capability):
        with self.lock:
            return (
                dict(self.reason_counts.get(capability, {})),
                self.consecutive_interference.get(capability, 0),
            )

    def recency(self):
        with self.lock:
            return len(self.rows), dict(self.last_positions)

    def weaknesses_view(self):
        with self.lock:
            return tuple(self.weakness_rows)

    def validated_exact_misses(self, capability, cache, invalid):
        """Validate authority and use the incremental view outside strict mode."""
        from bilqis_mlx.runtime.exact_miss_replay import (
            validate_exact_miss_authority_record, validate_exact_miss_record,
        )
        from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import (
            strict_evidence_enabled,
        )

        def decode(evidence):
            attempted = tuple(digest for digest in (
                *tuple(evidence.get("exact_replay_delivered", ())),
                *tuple(evidence.get("exact_replay_attempted", ())))
                if isinstance(digest, str))
            records = evidence.get("exact_misses", ())
            if not isinstance(records, (tuple, list)):
                invalid("BAMF_EXACT_MISS_REPLAY_EVIDENCE_INVALID")
            validated = tuple(validate_exact_miss_record(raw) for raw in records)
            if validated:
                validate_exact_miss_authority_record(
                    evidence.get("exact_miss_authority"), validated)
            for miss in validated:
                if (miss["run_id"] != cache.run_id
                        or miss["accepted_generation"] != cache.generation
                        or miss["accepted_manifest_sha256"] != cache.accepted_manifest_sha256):
                    invalid("BAMF_EXACT_MISS_REPLAY_CURRENTNESS_DRIFT")
            return attempted, validated

        if not strict_evidence_enabled():
            return self.exact_misses_view(capability, decode)

        available, attempted = {}, set()
        for evidence in tuple(self.evidence_rows):
            delivered, validated = decode(evidence)
            attempted.update(delivered)
            for miss in validated:
                if miss["capability_id"] == capability:
                    available[miss["exact_miss_sha256"]] = miss
        return tuple(
            available[key] for key in sorted(available) if key not in attempted)

    def exact_misses_view(self, capability, decode):
        """Index new evidence once; invalidate only the affected capability view."""
        with self.lock:
            while self._exact_miss_cursor < len(self.evidence_rows):
                attempted, misses = decode(self.evidence_rows[self._exact_miss_cursor])
                for digest in attempted:
                    self._exact_miss_attempted.add(digest)
                    owner = self._exact_miss_owners.pop(digest, None)
                    if owner is not None:
                        self._exact_miss_available[owner].pop(digest, None)
                        self._exact_miss_views.pop(owner, None)
                for miss in misses:
                    digest, owner = miss["exact_miss_sha256"], miss["capability_id"]
                    if digest in self._exact_miss_attempted:
                        continue
                    by_digest = self._exact_miss_available.setdefault(owner, {})
                    if digest not in by_digest:
                        self._exact_miss_views.pop(owner, None)
                    by_digest[digest] = miss
                    self._exact_miss_owners[digest] = owner
                self._exact_miss_cursor += 1
            if capability not in self._exact_miss_views:
                available = self._exact_miss_available.get(capability, {})
                self._exact_miss_views[capability] = tuple(
                    available[key] for key in sorted(available))
            # Callers receive independent records as before; never expose the index.
            return tuple(dict(miss) for miss in self._exact_miss_views[capability])

    def _reset(self, *, keep_hydrated=False):
        self.offset = 0
        # Prior views retain their exact prefix; a rebuild invalidates its cursor.
        self.rows = []
        self.evidence_rows = []
        self._outcome_epoch = object()
        self._checkpoint_rows = None
        self.weakness_rows.clear()
        self.seen_receipts.clear()
        self.capability_counts.clear()
        self.reason_counts.clear()
        self.consecutive_interference.clear()
        self.last_positions.clear()
        self.legacy_capabilities.clear()
        self.global_order_started = False
        self.global_order_start = None
        self.ledger_identity = None
        self.hydrated = keep_hydrated
        self._live_plane = None
        self._exact_miss_cursor = 0
        self._exact_miss_attempted.clear()
        self._exact_miss_owners.clear()
        self._exact_miss_available.clear()
        self._exact_miss_views.clear()


__all__ = ("RejectionProjection", "RejectionRows")
