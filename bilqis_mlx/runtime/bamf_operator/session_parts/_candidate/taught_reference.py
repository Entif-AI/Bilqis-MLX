"""Deliver the exact stable acquisition panel, not held-out questions."""
def compile_taught_reference(preflight):
    if preflight is None or not getattr(preflight, "teaches_reference", False):
        return None
    from bilqis_mlx.runtime.retention.local_preflight import require_preflight
    from bilqis_mlx.runtime.source_execution import source_content_digest
    require_preflight(preflight)
    return (preflight.seed, preflight.source_each, source_content_digest(preflight.rows),
            preflight.rows, preflight.reference_authority)


def reference_primary_batch(context, plan, batch):
    """Teach the full stable panel on every step within the primary row budget."""
    if plan is None or plan.taught_reference is None:
        return batch
    from bilqis_mlx.runtime.source_batch_authority import bind_reference_primary_rows
    _seed, _each, _digest, rows, authority = plan.taught_reference
    primary, primary_authority, _primary_seed = batch
    return bind_reference_primary_rows(
        context, primary, primary_authority, rows, authority)
