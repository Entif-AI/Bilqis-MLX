"""Bounded host-only observation of the actual ordinary C08 loss arguments."""
from collections import defaultdict
from hashlib import sha256
import json
import math

MAX_ROWS = 64
_BOOLEAN = frozenset((("Boolean", "TRUE"), ("Boolean", "FALSE")))
_ROLE = frozenset(("prior", "preservation", "retention_support", "exact_miss_replay"))
_GROUP_COLUMNS = ("role", "capability", "gold", "rows", "positive_unmasked", "masked", "unmeasured",
                  "multiplier_min", "multiplier_max", "multiplier_sum", "logical_weight_sum",
                  "positive_boolean_coefficient_sum", "family_census_sha256")
_REFERENCE_COLUMNS = ("case_id", "gold", "status", "source_loss_multiplier", "logical_batch_weight")


def _native_role(meta, capability):
    if meta.rehearsal in _ROLE:
        return meta.rehearsal
    if meta.auxiliary_role == "fresh_support":
        return "fresh_support"
    if (meta.rehearsal is None and meta.auxiliary_role is None
            and meta.capability_id == capability and meta.source_row_content_sha256):
        return "direct_target"
    return "other"


def _label(plan, targets, mask, source_gold):
    """Only a single native Boolean operand has an unambiguous answer coefficient."""
    from bilqis_mlx.learning.atlas_readout import DecisionKind

    if not plan.route_only or len(plan.decisions) != 1 or len(targets) != 1:
        return None, "unmeasured"
    decision, target = plan.decisions[0], targets[0]
    if (decision.kind is not DecisionKind.OPERAND or len(decision.legal_values) != len(_BOOLEAN)
            or len(decision.semantic_candidates) != len(_BOOLEAN)
            or set(decision.semantic_candidates) != _BOOLEAN
            or target.decision_id != decision.decision_id
            or target.value not in decision.legal_values):
        return None, "unmeasured"
    label = dict(zip(decision.legal_values, decision.semantic_candidates, strict=True))[target.value][1]
    if label != source_gold:
        return None, "unmeasured"
    value = mask.get(decision.decision_id, False)
    if type(value) is not bool:
        return label, "unmeasured"
    return label, "positive" if value else "masked"


class BatchObservation:
    """Collect exact row inputs only for a bounded, currently attempted native batch."""

    def __init__(self, training_batch, resource_plan):
        from bilqis_mlx.runtime.atlas_training_contracts import BamfLearningRowMetadata

        # An optional observational refusal is unavailable evidence, not a
        # native trainer error. Never manufacture a new error identity here.
        self.rows = {}
        self.failed = True
        if not 1 <= len(training_batch.rows) <= MAX_ROWS:
            return
        self.capability = training_batch.delivery_capability
        self.metadata = tuple(row.provenance for row in training_batch.rows)
        if any(type(meta) is not BamfLearningRowMetadata for meta in self.metadata):
            return
        if len(self.metadata) > 1 and (
                resource_plan is None
                or tuple(meta.row_id for meta in self.metadata) != resource_plan.logical_row_ids
                or tuple(index for group in resource_plan.groups for index in group)
                != tuple(range(len(self.metadata)))):
            return
        self.failed = False

    def capture(self, index, original, gradient_input, plan, targets, mask, multiplier):
        if self.failed:
            return
        if (type(index) is not int or not 0 <= index < len(self.metadata) or index in self.rows
                or type(multiplier) not in (int, float) or not math.isfinite(multiplier)
                or multiplier <= 0):
            self.failed = True
            return
        meta = self.metadata[index]
        row, view = original.sources[0].source_row, gradient_input.sources[0].source_row
        if (len(original.sources) != 1 or len(gradient_input.sources) != 1
                or row["id"] != meta.row_id or row["capability"] != meta.capability_id
                or view["capability"] != meta.capability_id or row["gold"] != view["gold"]):
            self.failed = True
            return
        label, status = _label(plan, targets, mask, row["gold"])
        self.rows[index] = (meta.row_id, view["id"], meta.capability_id, meta.source_family_id,
                            meta.episode_id, meta.source_row_content_sha256,
                            _native_role(meta, self.capability), label, status, float(multiplier))

    def completed(self):
        if self.failed or set(self.rows) != set(range(len(self.metadata))):
            return None
        return self.capability, tuple(self.rows[index] for index in range(len(self.metadata)))


def _reference_ids(panel, capability):
    if (isinstance(panel, dict) and panel.get("requested") is True
            and panel.get("kind") == "reference" and panel.get("reason") == "reference"
            and panel.get("capability") == capability):
        return set(panel.get("case_ids") or ())
    return set()


def _group(role, capability, label, facts, logical_weight):
    statuses, multipliers, families = zip(*facts, strict=True)
    positive = sum(value == "positive" for value in statuses)
    missing = sum(value == "unmeasured" for value in statuses)
    coefficient = (None if missing else math.fsum(
        weight * logical_weight for status, weight, _family in facts if status == "positive"))
    family_digest = sha256(json.dumps(families, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return [role, capability, label, len(facts), positive, sum(value == "masked" for value in statuses),
            missing, min(multipliers), max(multipliers), math.fsum(multipliers),
            len(facts) * logical_weight, coefficient, family_digest]


def _step(number, snapshot, panel):
    if snapshot is None:
        return {"step": number, "status": "unavailable"}
    capability, rows = snapshot
    ids = _reference_ids(panel, capability)
    logical_weight = 1.0 / len(rows)
    groups, references = defaultdict(list), []
    for identity, _presentation, row_capability, family, _episode, _content, native_role, label, status, multiplier in rows:
        role = "direct_reference" if native_role == "direct_target" and identity in ids else native_role
        groups[(role, row_capability, label)].append((status, multiplier, family))
        if role == "direct_reference":
            references.append([identity, label, status, multiplier, logical_weight])
    digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"step": number, "status": "observed", "row_count": len(rows),
            "row_manifest_sha256": digest,
            "groups": [_group(*key, groups[key], logical_weight)
                       for key in sorted(groups, key=lambda item: (item[0], item[1], item[2] or ""))],
            "reference_rows": references}


def summary(completed, panel, *, attempted_steps):
    """Only successful optimizer advances may be associated with a native HOW."""
    steps = [_step(number, completed[number], panel) for number in sorted(completed)
             if number <= attempted_steps]
    observed = sum(step["status"] == "observed" for step in steps)
    return {"schema": "bilqis.trainer.native-supervision-diagnostics/v1",
            "group_columns": _GROUP_COLUMNS, "reference_columns": _REFERENCE_COLUMNS,
            "attempted_steps": attempted_steps, "captured_steps": len(steps),
            "observed_steps": observed, "uncaptured_steps": attempted_steps - len(steps),
            "transmitted_steps": len(steps), "transmitted_observed_steps": observed,
            "omitted_steps": 0, "omitted_observed_steps": 0, "steps": steps}
