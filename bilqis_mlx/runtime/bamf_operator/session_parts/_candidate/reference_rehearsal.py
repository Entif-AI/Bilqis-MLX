"""Opt-in maintenance of already-correct local reference answers (#1750)."""
import logging
import os
from types import MappingProxyType

from bilqis_mlx.errors import BilqisError

FLAG = "BILQIS_REFERENCE_REHEARSAL"


def compile_reference_support(context, parent, cache, capability, support, binding):
    """Score the accepted parent once; prebind only existing support slots."""
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled
    if os.environ.get(FLAG) != "1" or strict_mode_enabled() or not support:
        return None
    from bilqis_mlx.runtime.factory_retention_owner import require_current_retention_source_rows
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import _accepted_predictions
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw

    try:
        _, _, cached = require_current_retention_source_rows(cache, context.release, capability)
        scope = set(support)
        protected = tuple((cap, seed, tuple(rows)) for cap, seed, rows in cached if cap in scope)
        if not protected:
            return None
        predictions = _accepted_predictions(
            context, parent, context._accepted_feature_context.selection.path,
            tuple(row for _, _, rows in protected for row in rows),
            tuple(EvidenceSourceDraw(row["id"], seed, len(rows))
                  for _, seed, rows in protected for row in rows))
        selected = {}
        for cap, seed, rows in protected:
            bound_rows, authority = context.draw_bound_rows(seed=seed, capability=cap, each=len(rows))
            if tuple(bound_rows) != rows:
                continue  # A source drift cannot supply an authorized reference.
            specimens = []
            for row in rows:
                if predictions.get(row["id"]) != row["gold"]:
                    continue
                bound = context.bind_authorized_subset_rows(rows, (row,), authority)
                specimens.append((row, binding(context, row, bound, role="retention_support",
                                               capability=cap, seed=seed, each=1), bound))
            if specimens:
                selected[cap] = tuple(specimens)
        return MappingProxyType(selected)
    except BilqisError as error:
        if error.code.startswith("SCHOOL.BAMF_RESOURCES."):
            raise
        # This is optional teaching support, not a relaxation of retention checks.
        logging.getLogger(__name__).warning("Reference rehearsal unavailable; using ordinary support: %s", error.code)
        return None


def reference_support_row(plan, role, capability, ordinal):
    """Return one prebound correct specimen, or leave the original draw alone."""
    if role != "retention_support" or plan.reference_support is None:
        return None
    specimens = plan.reference_support.get(capability)
    return specimens[(ordinal - 1) % len(specimens)] if specimens else None
