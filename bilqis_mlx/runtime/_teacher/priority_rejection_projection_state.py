"""Durable codec for the hot BAMF rejection projection."""
from __future__ import annotations

SCHEMA = "bilqis.mlx.bamf-priority-rejection-projection/v3"
REJECTION_ROW_FIELDS = 4


def encode(projection) -> dict:
    return {
        "schema": SCHEMA,
        "rows": [list(row) for row in projection.rows],
        "evidence_rows": list(projection.evidence_rows),
        "weakness_rows": list(projection.weakness_rows),
        "seen_receipts": [row[3] for row in projection.rows],
        "capability_counts": dict(projection.capability_counts),
        "reason_counts": {
            capability: dict(reasons)
            for capability, reasons in projection.reason_counts.items()
        },
        "consecutive_interference": dict(projection.consecutive_interference),
        "last_positions": dict(projection.last_positions),
        "legacy_capabilities": list(dict.fromkeys(
            row[0] for row in projection.rows
            if row[0] in projection.legacy_capabilities)),
        "global_order_started": projection.global_order_started,
        "global_order_start": projection.global_order_start,
    }


def restore(projection, record: dict) -> bool:
    try:
        if record.get("schema") != SCHEMA:
            return False
        rows = [tuple(row) for row in record["rows"]]
        evidence_rows = list(record["evidence_rows"])
        weakness_rows = list(record.get("weakness_rows", ()))
        if any(len(row) != REJECTION_ROW_FIELDS
               or any(not isinstance(value, str) for value in row)
               for row in rows) or len(evidence_rows) != len(rows) or any(
                   not isinstance(evidence, dict)
                   for evidence in evidence_rows) or any(
                       not isinstance(row, dict) for row in weakness_rows):
            return False
        seen = set(record["seen_receipts"])
        capabilities = dict(record["capability_counts"])
        reasons = {
            str(capability): dict(values)
            for capability, values in record["reason_counts"].items()
        }
        interference = dict(record["consecutive_interference"])
        positions = dict(record["last_positions"])
        legacy = set(record["legacy_capabilities"])
        started = record["global_order_started"]
        start = record["global_order_start"]
        if (not all(isinstance(value, str) for value in seen | legacy)
                or type(started) is not bool
                or (start is not None and type(start) is not int)):
            return False
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    projection.rows = rows
    projection.evidence_rows = evidence_rows
    projection._outcome_epoch = object()
    projection._checkpoint_rows = len(rows)
    projection.weakness_rows[:] = weakness_rows
    projection.seen_receipts.clear()
    projection.seen_receipts.update(seen)
    projection.capability_counts.clear()
    projection.capability_counts.update(capabilities)
    projection.reason_counts.clear()
    projection.reason_counts.update(reasons)
    projection.consecutive_interference.clear()
    projection.consecutive_interference.update(interference)
    projection.last_positions.clear()
    projection.last_positions.update(positions)
    projection.legacy_capabilities.clear()
    projection.legacy_capabilities.update(legacy)
    projection.global_order_started = started
    projection.global_order_start = start
    return True


def persist_if_due(projection, plane, run_dir, projection_key, previous_count, *, strict):
    """Amortize ordinary portable checkpoints over the authenticated journal tail.

    Between checkpoints the index/journal remains authoritative. Cold resume
    replays the uncheckpointed suffix; no second durable journal is necessary.
    Preserve eager persistence for new legacy evidence that depends on CAS.
    """
    count = len(projection.rows)
    saved = projection._checkpoint_rows
    if projection.ledger_identity is None:
        return
    due = strict or saved is None or count >= max(1, 2 * saved)
    if not due:
        due = any(
            projection.evidence_rows[index].get("_portable_teacher_authority_verified") is not True
            for index in range(previous_count, count))
    if due:
        plane.remember_event_projection(
            run_dir, projection_key, SCHEMA, projection.ledger_identity,
            projection.offset, encode(projection))
        projection._checkpoint_rows = count


__all__ = ("SCHEMA", "encode", "persist_if_due", "restore")
