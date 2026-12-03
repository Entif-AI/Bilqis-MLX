#!/usr/bin/env python3
"""Bounded #1628 control-arm retained-memory plateau probe."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mlx.core as mx

from bilqis_mlx.presentation.operator_cli.bamf_resume_dispatch import (
    _live_bamf_dashboard_refresh,
)
from bilqis_mlx.runtime.bamf_operator.session import operate_bamf
from bilqis_mlx.runtime.memory_safety import (
    MemoryPlateauPolicy,
    assess_memory_plateau,
    capture_quiescent_memory_sample,
)
from scripts.bamf.profiling.issue1566_teacher_yield_witness import _dashboard
from scripts.bamf.profiling.issue1628.baseline import clone_curated_baseline, sha
from scripts.bamf.profiling.issue1628.competence_priority import (
    BATCH_SIZE,
    VISIT_HORIZON,
    _control_patches,
    _load_control,
)


PROBE_VISITS = 10
PLATEAU_SAMPLES = 6
LOADED_MLX_FLOOR_BYTES = 256 * 1024**2


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _loaded_low_water(samples):
    """Return the latest comparable quiescent states with the learner resident."""
    loaded = tuple(
        sample for sample in samples
        if sample.mlx_active_bytes is not None
        and sample.mlx_active_bytes >= LOADED_MLX_FLOOR_BYTES)
    return loaded[-PLATEAU_SAMPLES:]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--baseline-root", required=True, type=Path)
    parser.add_argument("--control-module", required=True, type=Path)
    parser.add_argument("--control-sha256", required=True)
    args = parser.parse_args()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    baseline_root = args.baseline_root.resolve()
    config = json.loads((baseline_root / "configuration.json").read_text())
    matched = json.loads((baseline_root / "matched-start.json").read_text())
    frozen_run = Path(matched["baseline"]["run"])
    source_guard = (
        sha(frozen_run / "bamf-state.json"), sha(frozen_run / "events.jsonl"))
    clone_curated_baseline(output, baseline_root, config)

    run = output / "run"
    plane = output / "plane.sqlite3"
    board, _draws = _dashboard(run)
    samples = []
    progress = []

    def observe(message) -> None:
        text = str(message)
        progress.append(text)
        if text.startswith("visit ") and " outcome: " in text:
            samples.append(capture_quiescent_memory_sample(
                len(samples) + 1, mx=mx, collect_python=True))

    mx.set_default_device(mx.gpu)
    with patch.dict(os.environ, {"BILQIS_DATA_PLANE": str(plane)}):
        with ExitStack() as stack:
            stack.enter_context(_control_patches(
                _load_control(args.control_module, args.control_sha256)))
            stack.enter_context(_live_bamf_dashboard_refresh(board))
            result = operate_bamf(
                run, minutes=5, max_visits=PROBE_VISITS,
                steps_per_visit=VISIT_HORIZON, batch_size=BATCH_SIZE,
                reserve_gib=100.0, source_prefetch_workers=2,
                strict_mode=False, progress=observe)

    loaded_samples = _loaded_low_water(samples)
    plateau = assess_memory_plateau(
        loaded_samples,
        MemoryPlateauPolicy(
            warmup_samples=1, min_samples=PLATEAU_SAMPLES,
            max_net_growth_bytes=512 * 1024**2,
            max_slope_bytes_per_sample=128 * 1024**2))
    source_unchanged = source_guard == (
        sha(frozen_run / "bamf-state.json"), sha(frozen_run / "events.jsonl"))
    payload = {
        "schema": "bilqis.bamf.issue1628-memory-plateau/v1",
        "operator_status": str(result.status),
        "samples": [asdict(sample) for sample in samples],
        "loaded_samples": [asdict(sample) for sample in loaded_samples],
        "plateau": {
            "status": "PASS" if plateau.plateau else "FAIL",
            "sample_count": plateau.sample_count,
            "net_growth_bytes": plateau.net_growth_bytes,
            "slope_bytes_per_sample": plateau.slope_bytes_per_sample,
            "reasons": list(plateau.reasons),
            "last_unattributed_mlx_bytes": plateau.last_unattributed_mlx_bytes,
        },
        "peak_mlx_bytes": int(mx.get_peak_memory()),
        "source_unchanged": source_unchanged,
        "progress_tail": progress[-12:],
    }
    _write(output / "memory-probe.json", payload)
    print("ISSUE1628_MEMORY_PROBE " + json.dumps(payload, sort_keys=True), flush=True)
    return 0 if plateau.plateau and source_unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
