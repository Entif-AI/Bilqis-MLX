"""Minimal ordinary-mode facts that change future teacher learning policy."""
from __future__ import annotations

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.bamf_operator.evidence_parts.support import candidate_attempt_id

def _invalid(reason: str) -> None:
    ErrorBus.raise_(SCHOOL.BAMF_FIRST_STUDENT.INVALID, reason=reason)


_CONTROL_FIELDS = (
    "depth_control",
    "contrast_control",
    "effective_old_grade_examples",
    "fragile_preservation_delivered",
    "retention_support_delivered",
    "fresh_support_delivered",
    "exact_miss_replay_delivered",
    "exact_miss_replay_selected",
    "exact_miss_replay_sha256",
    "exact_miss_replay_unavailable_reason",
    "weakness_targets_delivered",
    "priority_weakness_targets_delivered",
    "current_semantic_patterns_delivered",
    "current_semantic_patterns_required",
    "selected_answer_kinds",
)


class CandidateLearningTrace:
    """Retain only realized-action facts used to choose future teaching policy."""

    def __init__(self, selection, *, generation, accepted_manifest_sha256,
                 candidate_attempt_ordinal, parent_optimizer_step):
        identity = selection.visit.identity
        self.attempt_id = candidate_attempt_id(
            generation, accepted_manifest_sha256, identity.visit_id,
            candidate_attempt_ordinal)
        self.selected_option = selection.option_id
        self.parent_optimizer_step = parent_optimizer_step
        self._steps = 0
        self._batch_size = None
        self._policy_controls = []
        self._guidance_applied_steps = 0
        self._enrichment_examples = 0
        self._selected_option_rows = {}

    def delivery(self, _release, capability, step, rows, **facts):
        expected = self.parent_optimizer_step + self._steps + 1
        if type(step) is not int or step != expected or not rows:
            _invalid("BAMF_LEARNING_TRACE_STEP_INVALID")
        size = len(rows)
        if self._batch_size is None:
            self._batch_size = size
        self._remember_selected_option_rows(capability, rows, facts.get("option_rows") or ())
        controls = facts.get("controls") or {}
        self._policy_controls.append({
            key: controls[key] for key in _CONTROL_FIELDS if key in controls
        })
        self._guidance_applied_steps += int(facts.get("guidance") is not None)
        self._enrichment_examples += len(tuple(facts.get("enrichment") or ()))
        self._steps += 1

    def _remember_selected_option_rows(self, capability, rows, offered):
        """Match the strict capture's selected-option role against completed delivery."""
        offered_ids = {row["id"] for row in offered}
        for row in rows:
            if row["id"] in offered_ids and row.get("capability") == capability:
                self._selected_option_rows.setdefault(row["id"], row)

    def summary(self) -> dict:
        if self._steps < 1 or not self._batch_size:
            _invalid("BAMF_LEARNING_TRACE_EMPTY")
        return {
            "attempt_id": self.attempt_id,
            "candidate_steps": self._steps,
            "batch_size": self._batch_size,
            "policy_controls": tuple(self._policy_controls),
            "guidance_applied_steps": self._guidance_applied_steps,
            "enrichment_examples": self._enrichment_examples,
            "selected_option_rows": tuple(self._selected_option_rows.values()),
            "exact_replay_delivered": tuple(dict.fromkeys(
                item["exact_miss_replay_sha256"]
                for item in self._policy_controls
                if item.get("exact_miss_replay_delivered", 0) > 0
                and isinstance(item.get("exact_miss_replay_sha256"), str))),
            "exact_replay_attempted": tuple(dict.fromkeys(
                item["exact_miss_replay_sha256"]
                for item in self._policy_controls
                if item.get("exact_miss_replay_selected", 0) > 0
                and isinstance(item.get("exact_miss_replay_sha256"), str))),
        }


__all__ = ("CandidateLearningTrace",)
