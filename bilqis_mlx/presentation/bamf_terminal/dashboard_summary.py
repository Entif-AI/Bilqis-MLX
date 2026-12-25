"""Display-only observed curriculum projection; no assessment execution."""
from __future__ import annotations


def publish_curriculum_summary(board, durable, families):
    correct = total = count = stale = 0
    scope = []
    for row in families:
        cap = row.get("family")
        after = row.get("after", "")
        try:
            numerator, denominator = map(int, after.split("/"))
        except (AttributeError, ValueError):
            continue
        if denominator <= 0 or not 0 <= numerator <= denominator:
            continue
        best = durable.best.get(cap)
        if best is not None and best[1] == denominator:
            row["best"] = f"{max(best[0], numerator)}/{denominator}"
        else:
            row["best"] = after
        correct += numerator
        total += denominator
        count += 1
        scope.append((cap, denominator))
        stale += "STALE" in str(row.get("outcome"))
    expected = durable.expected
    if expected is not None:
        board.state["_bamf_caps"] = expected
    if total:
        # OBS marks mixed retained evidence, not a fresh complete exam.
        suffix = "~" if stale or expected != count else ""
        board.state["_bamf_student_latest"] = f"{correct}/{total} OBS{suffix} {count}/{expected or '?'}"
    best = durable.best_complete
    if best is not None:
        board.state["_bamf_student_best"] = f"{best[1]}/{best[2]} FIXED"
    elif total:
        # A best observed aggregate is not a best exam. Compare only the
        # current observed coverage and denominators, reset on release/rubric.
        signature = (durable.reference.release, frozenset(scope))
        old = getattr(board, "_bamf_observed_best", None)
        if old is None or old[0] != signature or correct > old[1]:
            old = board._bamf_observed_best = (signature, correct, total)
        board.state["_bamf_student_best"] = f"{old[1]}/{old[2]} OBS~ {count}/{expected or '?'}"
    else:
        board.state.pop("_bamf_student_best", None)



def _json(path):
    import json
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _digest(value):
    return isinstance(value, str) and len(value) == 64 and all(
        c in "0123456789abcdef" for c in value)


def refresh_checkpoint_metadata(board, run_dir):
    """Read small accepted metadata only when its owner pointer changes."""
    pointer = _json(run_dir / "bamf-state.json")
    digest = pointer.get("manifest_sha256")
    if _digest(digest) and digest != getattr(board, "_bamf_champion_digest", None):
        path = run_dir / "bamf-bundles" / digest / "championship-state.json"
        state = _json(path)
        roles = state.get("active_roles")
        if isinstance(roles, dict):
            from ..renderer.champions import _active_champion_rows
            board._champion_rows = _active_champion_rows(state) or []
            board._bamf_champion_digest = digest
    _refresh_graduation_metadata(board, run_dir)


def _refresh_graduation_metadata(board, run_dir):
    """Count durable activation, certification, and enrolled attempt records.

    Directory stamps change only when grade custody changes; normal visits
    do not scan the historical grade records.
    """
    root = run_dir / "grade-certification"
    paths = (run_dir / "generated-grades" / "activations",
             root / "receipts", root / "enrollments")
    try:
        stamps = tuple(path.stat().st_mtime_ns for path in paths)
    except OSError:
        return
    if stamps == getattr(board, "_bamf_grad_stamps", None):
        return
    try:
        activations = (_json(path) for path in paths[0].glob("*.json"))
        transitions = sum(row.get("transition_kind") == "CERTIFICATION"
                          for row in activations)
        successes = sum(bool(_json(path).get("receipt_sha256"))
                        for path in paths[1].glob("*.json"))
        attempts = sum(path.is_dir() for path in paths[2].iterdir())
    except OSError:
        return
    lifetime = (transitions, successes, attempts)
    baseline = getattr(board, "_bamf_grad_baseline", None)
    if baseline is None:
        baseline = board._bamf_grad_baseline = lifetime
    current = tuple(max(0, n - old) for n, old in zip(lifetime, baseline))
    board.state["graduations"] = ".".join(map(str, current)) + " / " + ".".join(map(str, lifetime))
    board._bamf_grad_stamps = stamps
