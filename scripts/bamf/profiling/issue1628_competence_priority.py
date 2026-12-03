#!/usr/bin/env python3
"""Matched native #1628 WHAT-selection witness on one frozen learner.

Both arms use the current source snapshot. The control arm replaces only the
priority-competence owner with the supplied mainline module, so the treatment
delta is the #1628 WHAT-selection rule. The sovereign learner is read-only.
"""
from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

VISIT_HORIZON = 12
BATCH_SIZE = 32
WALL_MINUTES = 5
MAX_VISITS = 1000


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _publish_clone_owner(plane: Path, obj: Path, digest: str) -> None:
    stat = obj.stat()
    key = "file_object_owner_v1:" + digest
    identity = f"{stat.st_dev}:{stat.st_ino}:{stat.st_ctime_ns}:{stat.st_size}"
    with sqlite3.connect(plane) as database:
        row = database.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        if row is None:
            raise ValueError("ISSUE1628_CLONE_OWNERSHIP_ROW_MISSING")
        database.execute("UPDATE meta SET value=? WHERE key=?", (identity, key))
        database.commit()


def _seed_curated_projections(run: Path, plane_path: Path, config: dict) -> None:
    from bilqis_mlx.data_plane import data_plane
    from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
    from bilqis_mlx.runtime.active_grade_cadence_replay import (
        _canonical, authenticated_cadence_attempts,
    )

    cadence_schema = "bilqis.mlx.bamf-active-grade-cadence-attempt-projection/v3"
    rejection_schema = "bilqis.mlx.bamf-priority-rejection-projection/v3"
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(plane_path)}):
        plane = data_plane()
        tail = plane.indexed_event_tail(run, 0)
        student = load_accepted_generation(run)
        if tail["indexed_bytes"] != config["experiment_event_frontier_bytes"]:
            raise ValueError("ISSUE1628_EXPERIMENT_FRONTIER_DRIFT")
        accepted = [
            event for event in student.outbox
            if (isinstance(event, dict)
                and event.get("event") == "BAMF_C16_3_ACCEPTED"
                and event.get("parent_generation") == student.generation - 1
                and event.get("accepted_manifest_sha256") == student.parent_manifest_sha256
                and isinstance(event.get("cadence"), dict)
                and event.get("capability") in event["cadence"].get(
                    "authorized_capability_ids", ()))
        ]
        if len(accepted) != 1 or tail["ledger_identity"] is None:
            raise ValueError("ISSUE1628_EXPERIMENT_PROJECTION_SEED_INVALID")
        cadence_payload = {
            "schema": cadence_schema,
            "run_id": student.run_id,
            "accepted_generation": student.generation,
            "accepted_manifest_sha256": config["initial_manifest_sha256"],
            "accepted_acceptance_sha256": config["initial_acceptance_sha256"],
            "attempts": [],
            "seen_accepted_events": [_canonical(accepted[0])],
        }
        rejection_payload = {
            "schema": rejection_schema,
            "rows": [], "evidence_rows": [], "weakness_rows": [],
            "seen_receipts": [], "capability_counts": {}, "reason_counts": {},
            "consecutive_interference": {}, "last_positions": {},
            "legacy_capabilities": [], "global_order_started": False,
            "global_order_start": None,
        }
        identity = tail["ledger_identity"]
        frontier = tail["indexed_bytes"]
        plane.remember_event_projection(
            run, "active-grade-cadence-terminal-attempts", cadence_schema,
            identity, frontier, cadence_payload)
        rejection_key = "|".join((
            student.run_id, str(student.generation), config["initial_manifest_sha256"],
            str(config["optimizer_step"]),
        ))
        plane.remember_event_projection(
            run, rejection_key, rejection_schema, identity, frontier,
            rejection_payload)
        if authenticated_cadence_attempts(run):
            raise ValueError("ISSUE1628_EXPERIMENT_CADENCE_NOT_EMPTY")


def _clone_curated_baseline(folder: Path, baseline_root: Path, config: dict) -> None:
    from scripts.bamf.profiling.issue1566_teacher_yield_witness import _clone_data_plane

    matched = json.loads((baseline_root / "matched-start.json").read_text())
    source_run = Path(matched["baseline"]["run"])
    source_plane = Path(matched["baseline"]["plane"])
    run = folder / "run"
    plane = folder / "plane.sqlite3"
    subprocess.run(["cp", "-cR", str(source_run), str(run)], check=True)
    _clone_data_plane(plane, source_plane)
    pointer = json.loads((run / "bamf-state.json").read_text())
    if (pointer.get("generation") != config["generation"]
            or pointer.get("manifest_sha256") != config["initial_manifest_sha256"]
            or _sha(run / "events.jsonl") != config["experiment_event_frontier_sha256"]):
        raise ValueError("ISSUE1628_CURATED_BASELINE_IDENTITY_DRIFT")
    manifest = json.loads((
        run / "bamf-bundles" / pointer["manifest_sha256"] / "manifest.json").read_text())
    digest = manifest["tensors"]["object_sha256"]
    obj = Path(str(plane) + ".objects") / digest[:2] / (digest + ".safetensors")
    if not obj.is_file() or _sha(obj) != digest:
        raise ValueError("ISSUE1628_CURATED_BASELINE_TENSOR_DRIFT")
    _publish_clone_owner(plane, obj, digest)
    _seed_curated_projections(run, plane, config)


def _load_control(path: Path, sha256: str):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise ValueError("ISSUE1628_CONTROL_MODULE_DIGEST_MISMATCH")
    module_name = "bilqis_mlx.runtime._issue1628_main_priority_competence"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ValueError("ISSUE1628_CONTROL_MODULE_LOAD_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _control_patches(module):
    import bilqis_mlx.runtime.active_grade_cadence as cadence
    import bilqis_mlx.runtime.active_grade_cadence_policy as policy
    import bilqis_mlx.runtime.priority_authority as authority

    stack = ExitStack()
    stack.enter_context(patch.object(
        authority, "priority_competence_snapshot", module.priority_competence_snapshot))
    stack.enter_context(patch.object(
        cadence, "instructional_members", module.instructional_members))
    stack.enter_context(patch.object(
        policy, "instructional_members", module.instructional_members))
    stack.enter_context(patch.object(policy, "UNKNOWN_COMPETENCE", module.UNKNOWN_COMPETENCE))
    return stack


def _terminal_events(path: Path, offset: int) -> list[dict]:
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


def _reference_summary(events: list[dict]) -> dict:
    observations = []
    for event in events:
        evidence = event.get("evidence", event)
        outcome = evidence.get("how_outcome") or {}
        fixed = outcome.get("fixed_reference_scores")
        if not fixed:
            continue
        observations.append((event, evidence, fixed))
    if not observations:
        return {"status": "NOT_MEASURED", "before": None, "after": None}
    first_event, _first_evidence, first = observations[0]
    last_event, _last_evidence, last = observations[-1]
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


def _worker(args) -> int:
    import mlx.core as mx

    from bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch import (
        _live_bamf_dashboard_refresh,
    )
    from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
    from bilqis_mlx.runtime.bamf_operator.session import operate_bamf
    from scripts.bamf.profiling.issue1566_teacher_yield_witness import _dashboard

    folder = args.output / args.arm
    folder.mkdir(parents=True, exist_ok=True)
    source_guard = None
    frozen_run = None
    if args.baseline_root is not None and not (folder / "run").exists():
        baseline_root = args.baseline_root.resolve()
        config = json.loads((baseline_root / "configuration.json").read_text())
        matched = json.loads((baseline_root / "matched-start.json").read_text())
        frozen_run = Path(matched["baseline"]["run"])
        source_guard = (
            _sha(frozen_run / "bamf-state.json"),
            _sha(frozen_run / "events.jsonl"),
        )
        _clone_curated_baseline(folder, baseline_root, config)
    run = folder / "run"
    plane = folder / "plane.sqlite3"
    mx.set_default_device(mx.gpu)
    before_parent = load_accepted_generation(run)
    before_step = before_parent.retained_state.optimizer_step
    before_manifest = json.loads((run / "bamf-state.json").read_text())["manifest_sha256"]
    offset = (run / "events.jsonl").stat().st_size
    board, draws = _dashboard(run)
    progress = []
    context = ExitStack()
    if args.arm == "control":
        context.enter_context(_control_patches(
            _load_control(args.control_module, args.control_sha256)))
    started = time.perf_counter()
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(plane)}):
        with context, _live_bamf_dashboard_refresh(board):
            result = operate_bamf(
                run, minutes=WALL_MINUTES, max_visits=MAX_VISITS,
                steps_per_visit=VISIT_HORIZON, batch_size=BATCH_SIZE,
                reserve_gib=100.0, source_prefetch_workers=2,
                strict_mode=False, progress=progress.append)
        mx.synchronize()
        after_parent = load_accepted_generation(run)
    wall = time.perf_counter() - started
    events = _terminal_events(run / "events.jsonl", offset)
    evidence = [event.get("evidence", event) for event in events]
    allocation = Counter(item.get("capability") for item in evidence)
    attempts = sum(int((item.get("how_outcome") or {}).get("attempted_steps", 0))
                   for item in evidence)
    retained = max(0, after_parent.retained_state.optimizer_step - before_step)
    report = {
        "arm": args.arm,
        "source_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "initial_manifest": before_manifest,
        "wall_seconds": wall,
        "operator_status": str(result.status),
        "terminal_visits": len(events),
        "attempted_steps": attempts,
        "retained_steps": retained,
        "attempted_steps_per_minute": attempts * 60 / wall,
        "retained_steps_per_minute": retained * 60 / wall,
        "allocation": dict(sorted(allocation.items())),
        "reference_competence": _reference_summary(events),
        "progress_tail": progress[-12:],
        "dashboard_draws": draws["count"],
    }
    if source_guard is not None and frozen_run is not None:
        report["frozen_source_unchanged"] = source_guard == (
            _sha(frozen_run / "bamf-state.json"),
            _sha(frozen_run / "events.jsonl"),
        )
    (folder / "result.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("ISSUE1628_ARM " + json.dumps(report, sort_keys=True), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--control-module", required=True, type=Path)
    parser.add_argument("--control-sha256", required=True)
    parser.add_argument("--baseline-root", type=Path)
    parser.add_argument("--arm", choices=("control", "treatment"))
    parser.add_argument("--compare-only", action="store_true")
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.compare_only:
        control = json.loads((args.output / "control" / "result.json").read_text())
        treatment = json.loads((args.output / "treatment" / "result.json").read_text())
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
        (args.output / "comparison.json").write_text(
            json.dumps(comparison, indent=2, sort_keys=True) + "\n")
        print("ISSUE1628_COMPARISON " + json.dumps(comparison, sort_keys=True), flush=True)
        return 0 if source_unchanged else 1
    if args.arm:
        return _worker(args)
    if args.baseline_root is not None:
        baseline_root = args.baseline_root.resolve()
        config = json.loads((baseline_root / "configuration.json").read_text())
        matched = json.loads((baseline_root / "matched-start.json").read_text())
        frozen_run = Path(matched["baseline"]["run"])
        guard = (_sha(frozen_run / "bamf-state.json"), _sha(frozen_run / "events.jsonl"))
        for arm in ("control", "treatment"):
            folder = args.output / arm
            command = [
                sys.executable, "-B", str(Path(__file__).resolve()),
                "--output", str(args.output), "--control-module", str(args.control_module),
                "--control-sha256", args.control_sha256,
                "--baseline-root", str(baseline_root), "--arm", arm,
            ]
            subprocess.run(command, cwd=ROOT, check=True)
        source_unchanged = guard == (
            _sha(frozen_run / "bamf-state.json"), _sha(frozen_run / "events.jsonl"))
    else:
        from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation
        from scripts.bamf.profiling.issue1566_teacher_yield_witness import (
            SOVEREIGN,
            _clone_data_plane,
            _frozen_baseline,
            _seed_cadence_projection,
        )

        sovereign_step = load_accepted_generation(SOVEREIGN).retained_state.optimizer_step
        sovereign_bytes = (SOVEREIGN / "events.jsonl").stat().st_size
        with tempfile.TemporaryDirectory(prefix="issue1628-frozen-") as temporary:
            root = Path(temporary)
            baseline, baseline_plane, cadence_state = _frozen_baseline(root)
            for arm in ("control", "treatment"):
                folder = args.output / arm
                folder.mkdir(parents=True)
                subprocess.run(["cp", "-cR", str(baseline), str(folder / "run")], check=True)
                _clone_data_plane(folder / "plane.sqlite3", baseline_plane)
                _seed_cadence_projection(folder / "run", folder / "plane.sqlite3", cadence_state)
                command = [
                    sys.executable, "-B", str(Path(__file__).resolve()),
                    "--output", str(args.output), "--control-module", str(args.control_module),
                    "--control-sha256", args.control_sha256, "--arm", arm,
                ]
                subprocess.run(command, cwd=ROOT, check=True)
        source_unchanged = (
            load_accepted_generation(SOVEREIGN).retained_state.optimizer_step == sovereign_step
            and (SOVEREIGN / "events.jsonl").stat().st_size == sovereign_bytes)
    control = json.loads((args.output / "control" / "result.json").read_text())
    treatment = json.loads((args.output / "treatment" / "result.json").read_text())
    comparison = {
        "schema": "bilqis.bamf.issue1628-competence-priority-witness/v1",
        "authorizing": False,
        "frozen_source_unchanged": source_unchanged,
        "control": control,
        "treatment": treatment,
        "retained_steps_per_minute_delta": (
            treatment["retained_steps_per_minute"] - control["retained_steps_per_minute"]),
    }
    (args.output / "comparison.json").write_text(
        json.dumps(comparison, indent=2, sort_keys=True) + "\n")
    print("ISSUE1628_COMPARISON " + json.dumps(comparison, sort_keys=True), flush=True)
    return 0 if source_unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
