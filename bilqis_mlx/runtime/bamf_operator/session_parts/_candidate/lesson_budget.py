"""Allocate the selected offer's row budget before searching for weakness rows."""
from dataclasses import replace
from hashlib import sha256

# Reserve most of a step for acquisition and existing support roles.
_WEAKNESS_SHARE = 4
_PRIMARY_PREFIX = 6  # Same protected prefix as plan_reference_delivery.


def _window(items, slots, ordinal, offset=0):
    if len(items) <= slots:
        return items
    start = (offset + (ordinal - 1) * slots) % len(items)
    return tuple(items[(start + i) % len(items)] for i in range(slots))


def primary_ids(rows, plan):
    required = {row["id"] for row in rows[:_PRIMARY_PREFIX]}
    if plan.taught_reference:
        offered = {row["id"] for row in rows}
        required.update(row["id"] for row in plan.taught_reference[3] if row["id"] in offered)
    return required


def budget_plan(plan, rows, ordinal, enrichment, visit_id):
    """Bound search work as well as delivery. No unused reservation becomes padding."""
    capacity = len(rows)
    free = capacity - len(primary_ids(rows, plan))
    exact = plan.exact_miss if free else None
    free -= int(exact is not None)
    prior = _window(plan.prior_capability_ids, free, ordinal)
    free -= len(prior)
    support = _window(plan.retention_support_capability_ids, free, ordinal)
    free -= len(support)
    practice = free and plan.target_capability_id in dict(plan.enrolled_support)
    enrolled = tuple(pair for pair in plan.enrolled_support
                     if practice or pair[0] != plan.target_capability_id)
    free -= int(practice)
    fresh = free > 0
    free -= int(fresh)
    slots = min(free, capacity // _WEAKNESS_SHARE)
    offset = int.from_bytes(sha256(str(visit_id).encode()).digest()[:8], "big")
    records = _window(plan.weakness_records, slots, ordinal, offset)
    limited = replace(plan, prior_capability_ids=prior, retention_support_capability_ids=support,
                      enrolled_support=enrolled, weakness_records=records, exact_miss=exact)
    return limited, enrichment[:free - len(records)], fresh


def fit_primary(rows, plan, supplementary_count, *, preserve_row_id=None):
    """Keep the panel, teaching prefix, and verified exact overlap within budget."""
    if not supplementary_count:
        return rows
    required = primary_ids(rows, plan)
    if preserve_row_id is not None and any(row["id"] == preserve_row_id for row in rows):
        required.add(preserve_row_id)
    remaining = len(rows) - supplementary_count - len(required)
    if remaining < 0:
        return ()  # Caller rejects an inconsistent packet before dispatch.
    result = []
    for row in rows:
        if row["id"] in required:
            result.append(row)
        elif remaining:
            result.append(row)
            remaining -= 1
    return tuple(result)
