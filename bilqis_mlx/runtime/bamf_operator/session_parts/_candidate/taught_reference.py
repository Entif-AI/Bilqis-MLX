"""Deliver the exact stable acquisition panel, not held-out questions."""
def compile_taught_reference(preflight):
    if preflight is None or not getattr(preflight, "teaches_reference", False):
        return None
    from bilqis_mlx.runtime.retention.local_preflight import require_preflight
    from bilqis_mlx.runtime.source_execution import source_content_digest
    require_preflight(preflight)
    return (preflight.seed, preflight.source_each, source_content_digest(preflight.rows),
            preflight.rows, preflight.reference_authority)


def reference_teaching_pairs(context, plan, ordinal, reserved_ids, binding):
    seed, each, _digest, rows, authority = plan.taught_reference
    capability = plan.target_capability_id
    # Ensure the complete scored panel is taught even in a one-step visit.
    # Then rehearse one exact panel member per subsequent step.
    chosen = rows if ordinal == 1 else (rows[(ordinal - 2) % each],)
    result = []
    for row in chosen:
        if row["id"] in reserved_ids:
            continue  # Already delivered as primary, enrichment or rehearsal.
        subset = context.bind_authorized_subset_rows(rows, (row,), authority)
        result.append((row, binding(context, row, subset,
            role="retention_support", capability=capability, seed=seed, each=1), subset))
    return tuple(result)
