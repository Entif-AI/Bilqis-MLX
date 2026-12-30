"""Optional within-capability ranking for supervised Boolean choices."""
from collections import defaultdict
import os

import mlx.core as mx


_BOOLEAN_DOMAIN = frozenset((("Boolean", "TRUE"), ("Boolean", "FALSE")))


def boolean_pairs(batches, plans, targets):
    """Match opposite labels once, within one capability and physical batch."""
    if os.environ.get("BILQIS_BOOLEAN_CONTRAST") != "1":
        return ()
    groups = defaultdict(lambda: ([], []))
    for i, (batch, plan, labels) in enumerate(zip(batches, plans, targets, strict=True)):
        if len(plan.decisions) != 1 or len(labels) != 1:
            continue
        decision = plan.decisions[0]
        keys = decision.semantic_candidates
        if len(keys) != len(_BOOLEAN_DOMAIN) or frozenset(keys) != _BOOLEAN_DOMAIN:
            continue
        capability = batch.sources[0].source_row.get("capability")
        if not capability:
            continue
        target = decision.legal_values.index(labels[0].value)
        groups[capability][int(keys[target][1] == "TRUE")].append(i)
    return tuple(pair for negatives, positives in groups.values()
                 for pair in zip(negatives, positives))


def add_boolean_contrast(loss, logits, targets, pairs):
    """Rank TRUE above FALSE by their semantic margins, independent of answer order."""
    if not pairs:
        return loss
    indices = mx.array(pairs, dtype=mx.int32)
    selected = logits[indices]
    gold = targets[indices][..., None]
    correct = mx.take_along_axis(selected, gold, axis=-1)[..., 0]
    other = mx.take_along_axis(selected, 1 - gold, axis=-1)[..., 0]
    gap = mx.sum(correct - other, axis=1)
    penalty = mx.logaddexp(mx.zeros_like(gap), -gap)
    return loss.at[indices.reshape(-1)].add(mx.repeat(penalty, 2))
