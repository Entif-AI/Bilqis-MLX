"""Opt-in maintenance of already-correct local reference answers (#1750)."""
import logging
import os
from types import MappingProxyType

from bilqis_mlx.errors import BilqisError

FLAG = "BILQIS_REFERENCE_REHEARSAL"


def compile_reference_support(context, parent, cache, capability, support, binding, *,
                              steps=None, visit_id=""):
    """Score the accepted parent once; prebind only existing support slots."""
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import strict_mode_enabled
    if os.environ.get(FLAG) != "1" or strict_mode_enabled() or not support:
        return None
    from bilqis_mlx.runtime.factory_retention_owner import require_current_retention_source_rows
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import _accepted_predictions
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw

    try:
        plan, target, cached = require_current_retention_source_rows(cache, context.release, capability)
        scope = set(support)
        protected = tuple((cap, seed, tuple(rows)) for cap, seed, rows in cached if cap in scope)
        if not protected:
            return None
        rotations = {}
        if steps and steps > 1:
            rotations = _rotation_slots(plan, target, support, steps, visit_id)
            protected += _extra_panels(context, cache, rotations)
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
        for slot, others in rotations.items():
            schedule = _schedule(selected, slot, others, steps)
            if schedule:
                selected[slot] = schedule
            for cap in others:
                selected.pop(cap, None)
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


def _rotation_slots(plan, target, support, steps, visit_id):
    """Share one existing support slot per foreign grade with omitted peers."""
    from hashlib import sha256

    slots = {}
    for cap in support:
        grade = plan.for_target(cap).target_grade_id
        if grade != target.target_grade_id:
            slots.setdefault(grade, cap)
    if not slots:
        return {}
    excluded = set(target.evaluated_capability_ids)
    peers = {slot: [] for slot in slots.values()}
    for cap in plan.established_capability_ids:
        if cap not in excluded:
            slot = slots.get(plan.for_target(cap).target_grade_id)
            if slot:
                peers[slot].append(cap)
    result = {}
    for slot, caps in peers.items():
        if caps:
            key = f"reference-rotation/v1:{visit_id}:{slot}".encode()
            offset = int.from_bytes(sha256(key).digest()[:8], "big") % len(caps)
            result[slot] = (caps[offset:] + caps[:offset])[:steps - 1]
    return result


def _extra_panels(context, cache, rotations):
    if not rotations:
        return ()
    from bilqis_mlx.runtime.retention.local_screen_support import _local_retention_seed
    from bilqis_mlx.runtime.retention.semantic_panel import reference_draw

    enabled = getattr(cache, "_instruction_panel", {}).get("enabled", False)
    panels = []
    for caps in rotations.values():
        for cap in caps:
            try:
                seed = _local_retention_seed(cache, context.release, cap)
                draw = reference_draw(context, cap, seed, enabled)
                panels.append((cap, draw.seed, tuple(draw.rows)))
            except BilqisError as error:
                if error.code.startswith("SCHOOL.BAMF_RESOURCES."):
                    raise
                logging.getLogger(__name__).warning(
                    "Skipping optional reference panel %s: %s", cap, error.code)
    return tuple(panels)


def _schedule(selected, slot, others, steps):
    """Keep the first sentinel draw, then cycle capabilities and their correct rows."""
    groups = [selected.get(slot), *(selected[c] for c in others if c in selected)]
    if len(groups) == 1:
        return ()
    result = []
    for index in range(steps):
        cycle, position = divmod(index, len(groups))
        rows = groups[position]
        result.append(rows[cycle % len(rows)] if rows else None)
    return tuple(result)
