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


def _admitted_progression(root, pointer):
    """ADR-106 counts introductions on the active lineage, including bootstrap."""
    cursor = _json(pointer).get("activation_sha256")
    chain, visited = [], set()
    while cursor:
        if not _digest(cursor) or cursor in visited:
            return None
        visited.add(cursor)
        row = _json(root / "activations" / f"{cursor}.json")
        definition = row.get("definition_sha256")
        if row.get("activation_sha256") != cursor or not _digest(definition):
            return None
        chain.append((row.get("transition_kind"), definition))
        cursor = row.get("predecessor_activation_sha256")
    introduced = set()
    grades = successes = 0
    for kind, definition in reversed(chain):
        members = _json(root / "definitions" / f"{definition}.json").get("members")
        if not isinstance(members, list) or not members:
            return None
        scope = {item["capability_id"] for item in members
                 if isinstance(item, dict) and isinstance(item.get("capability_id"), str)}
        if not scope:
            return None
        if scope - introduced and kind in ("BOOTSTRAP", "CERTIFICATION"):
            grades += 1
            successes += int(kind == "CERTIFICATION")
        introduced.update(scope)
    return grades, successes


def _stamp(path):
    try:
        return path.stat().st_mtime_ns
    except FileNotFoundError:
        return None


def _refresh_graduation_metadata(board, run_dir):
    """Take the command baseline even before the first certification exists."""
    root = run_dir / "generated-grades"
    pointer = root / "current.json"
    cert = run_dir / "grade-certification"
    attempts = cert / "attempts"
    try:
        stamps = (str(run_dir), _stamp(pointer), _stamp(attempts), _stamp(cert / "current.json"))
        if stamps == getattr(board, "_bamf_grad_stamps", None):
            return
        progression = _admitted_progression(root, pointer)
        if progression is None:
            return
        count = sum(path.is_file() for path in attempts.glob("*/attempt.json"))
    except OSError:
        return
    lifetime = (*progression, count)
    baseline = getattr(board, "_bamf_grad_baseline", None)
    if not isinstance(baseline, tuple) or len(baseline) != len(lifetime):
        baseline = board._bamf_grad_baseline = lifetime
    current = tuple(max(0, n - old) for n, old in zip(lifetime, baseline))
    board.state["graduations"] = ".".join(map(str, current)) + " / " + ".".join(map(str, lifetime))
    board._bamf_grad_stamps = stamps
