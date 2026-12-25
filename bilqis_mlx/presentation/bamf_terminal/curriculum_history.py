"""Compact longitudinal curriculum evidence, independent of scrolling rows."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from .reference_growth import ReferenceGrowth
from .rows import retained_scores


@dataclass(frozen=True)
class DurableHistory:
    recent: tuple
    retained: tuple
    reference: ReferenceGrowth
    best: dict
    best_complete: tuple | None
    expected: int | None


class CurriculumHistory:
    """Retain one latest accepted source per measured capability."""

    def __init__(self):
        self.latest = {}
        self.last_accepted = None
        self.ordinal = 0
        self.terminal_ordinal = 0
        self.best = {}
        self.best_complete = None
        self.contract = None
        self.expected = None
        self.reference = ReferenceGrowth()

    def observe(self, visit):
        self.terminal_ordinal += 1
        visit["_terminal_ordinal"] = self.terminal_ordinal
        context = visit.get("reference_context") or {}
        contract = (context.get("factory_release_sha256"), context.get("rubric_sha256"))
        if all(isinstance(x, str) and x for x in contract):
            if contract != self.contract:
                self.best.clear()
                self.best_complete = None
                self.contract = contract
                self.expected = None
            expected = context.get("total_capabilities")
            if type(expected) is int and expected > 0:
                self.expected = expected
            if visit.get("outcome") == "ACCEPTED":
                self._observe_best(visit)
        if visit.get("outcome") == "ACCEPTED":
            self.ordinal += 1
            item = (self.ordinal, visit)
            self.last_accepted = item
            for capability in retained_scores(visit):
                self.latest[capability] = item
            self.reference = ReferenceGrowth()
        self.reference.seed_checkpoint(visit)

    def _observe_best(self, visit):
        # TOP is an accepted observed high-water mark, not a champion or exam.
        # Do not compare different denominators or Factory/rubric contracts.
        scores = retained_scores(visit)
        for cap, (_, after, total) in scores.items():
            previous = self.best.get(cap)
            if previous is None or previous[1] != total or after > previous[0]:
                self.best[cap] = (after, total)
        # Only a complete fixed-reference panel is an aggregate best candidate.
        from .scores import paired_scores
        fixed = paired_scores({"paired_scores": visit.get("fixed_reference_scores")})
        cohort = visit.get("fixed_reference_cohort_sha256")
        if not cohort or self.expected != len(fixed) or not fixed:
            return
        correct = sum(p[1] for p in fixed.values())
        total = sum(p[2] for p in fixed.values())
        signature = (cohort, frozenset((cap, p[2]) for cap, p in fixed.items()))
        old = self.best_complete
        if old is None or old[0] != signature or correct > old[1]:
            self.best_complete = (signature, correct, total)

    def view(self, recent):
        ordered = {ordinal: visit for ordinal, visit in self.latest.values()}
        if self.last_accepted is not None:
            ordinal, visit = self.last_accepted
            ordered[ordinal] = visit
        return DurableHistory(tuple(recent),
                              tuple(ordered[key] for key in sorted(ordered)),
                              deepcopy(self.reference), dict(self.best), self.best_complete, self.expected)
