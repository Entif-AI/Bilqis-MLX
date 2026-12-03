"""Result extraction and comparison helpers for the #1628 native witness."""
from __future__ import annotations

import json
from pathlib import Path


def terminal_events(path: Path, offset: int) -> list[dict]:
    rows = []
    with path.open("rb") as stream:
        stream.seek(offset)
        for raw in stream:
            try:
                event = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if event.get("event") in {"BAMF_CANDIDATE_REJECTED", "BAMF_C16_3_ACCEPTED"}:
                rows.append(event)
    return rows


def _fixed_score(rows, *, after: bool) -> dict | None:
    if not isinstance(rows, (list, tuple)) or not rows:
        return None
    scores = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            return None
        capability, before, successor, total = row
        scores[capability] = [successor if after else before, total]
    return scores


def reference_summary(events: list[dict]) -> dict:
    observations = []
    for event in events:
        evidence = event.get("evidence", event)
        outcome = evidence.get("how_outcome") or {}
        fixed = outcome.get("fixed_reference_scores")
        if fixed:
            observations.append((event, fixed))
    if not observations:
        return {"status": "NOT_MEASURED", "before": None, "after": None}
    first_event, first = observations[0]
    last_event, last = observations[-1]
    before = _fixed_score(first, after=False)
    after = _fixed_score(last, after=last_event.get("event") == "BAMF_C16_3_ACCEPTED")
    if before is None or after is None:
        return {"status": "INVALID_REFERENCE_ROWS", "before": before, "after": after}
    return {
        "status": "MEASURED",
        "before": before,
        "after": after,
        "before_correct": sum(row[0] for row in before.values()),
        "after_correct": sum(row[0] for row in after.values()),
        "total": sum(row[1] for row in before.values()),
    }


def write_comparison(output: Path, *, source_unchanged: bool | None = None) -> dict:
    control = json.loads((output / "control" / "result.json").read_text())
    treatment = json.loads((output / "treatment" / "result.json").read_text())
    if source_unchanged is None:
        source_unchanged = bool(
            control.get("frozen_source_unchanged")
            and treatment.get("frozen_source_unchanged"))
    comparison = {
        "schema": "bilqis.bamf.issue1628-competence-priority-witness/v1",
        "authorizing": False,
        "frozen_source_unchanged": source_unchanged,
        "control": control,
        "treatment": treatment,
        "retained_steps_per_minute_delta": (
            treatment["retained_steps_per_minute"]
            - control["retained_steps_per_minute"]),
    }
    (output / "comparison.json").write_text(
        json.dumps(comparison, indent=2, sort_keys=True) + "\n")
    print("ISSUE1628_COMPARISON " + json.dumps(comparison, sort_keys=True), flush=True)
    return comparison


__all__ = ("reference_summary", "terminal_events", "write_comparison")
