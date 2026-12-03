"""Curated baseline cloning helpers for the #1628 native witness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
from unittest.mock import patch


def sha(path: Path) -> str:
    import hashlib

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
    from bilqis_mlx.runtime.active_grade_cadence_replay import (
        _canonical, authenticated_cadence_attempts,
    )
    from bilqis_mlx.runtime.bamf_bundle.admission import load_accepted_generation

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


def clone_curated_baseline(folder: Path, baseline_root: Path, config: dict) -> None:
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
            or sha(run / "events.jsonl") != config["experiment_event_frontier_sha256"]):
        raise ValueError("ISSUE1628_CURATED_BASELINE_IDENTITY_DRIFT")
    manifest = json.loads((
        run / "bamf-bundles" / pointer["manifest_sha256"] / "manifest.json").read_text())
    digest = manifest["tensors"]["object_sha256"]
    obj = Path(str(plane) + ".objects") / digest[:2] / (digest + ".safetensors")
    if not obj.is_file() or sha(obj) != digest:
        raise ValueError("ISSUE1628_CURATED_BASELINE_TENSOR_DRIFT")
    _publish_clone_owner(plane, obj, digest)
    _seed_curated_projections(run, plane, config)


__all__ = ("clone_curated_baseline", "sha")
