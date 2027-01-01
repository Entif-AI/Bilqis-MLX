"""Isolated native witness for Grade A encoding, acquisition and delayed recall."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from scripts.quality.native_verification.safety_guard import enforce_if_scoped

enforce_if_scoped()

from .fixture import FIXTURE_RESERVE_GIB, fixture_account, provision_fixture_account


def verify_geometry(cap, trace):
    # Loose floors for this fixed seed only. Never applied to operator runs.
    floors = (0.10, 0.02, 0.02, 0.02, 0.01)
    if len(trace) != len(floors) or not all(
            floor <= spread <= 1.001 for spread, floor in zip(trace, floors)):
        raise AssertionError(f"{cap} collapsed encoder/group/readout geometry: {trace}")


def verify_recall(lessons):
    """Exercise the production decoder and cross entropy on frozen real inputs."""
    import mlx.core as mx
    from bilqis_mlx.runtime.microbatch import route_loss

    def logits(weight, lesson):
        params, inputs, _ = lesson
        return route_loss._decision_logits({**params, "readout.output": weight}, *inputs)

    def mean_loss(weight):
        return sum(float(mx.mean(route_loss._decision_loss(logits(weight, row), row[2])))
                   for row in lessons[:2]) / 2

    def score(weight):
        return sum(int(mx.sum(mx.argmax(logits(weight, row), axis=1) == row[2]).item())
                   for row in lessons[:2])

    def update(weight, panels, steps):
        def loss(w):
            return sum(mx.mean(route_loss._decision_loss(logits(w, row), row[2]))
                       for row in panels)
        gradient = mx.grad(loss)
        for _ in range(steps):
            weight = weight - 100 * gradient(weight)
            mx.eval(weight)
        return weight

    weight = lessons[0][0]["readout.output"]
    baseline = score(weight)
    baseline_loss = mean_loss(weight)
    weight = update(weight, lessons[:2], 256)
    acquired = score(weight)
    acquired_loss = mean_loss(weight)
    weight = update(weight, lessons[2:], 4)
    recalled = score(weight)
    recalled_loss = mean_loss(weight)
    print("READOUT_RECALL", baseline, acquired, recalled, flush=True)
    print("READOUT_LOSS", baseline_loss, acquired_loss, recalled_loss, flush=True)
    if not all(baseline_loss - value >= 1e-4 for value in (acquired_loss, recalled_loss)):
        raise AssertionError("Answer flips without sufficient cross-entropy improvement")
    if min(acquired, recalled) < max(8, baseline + 2):
        raise AssertionError("Failed to acquire and recall earlier taught answers")


def measure(root):
    import mlx.core as mx
    import numpy as np
    from bilqis_mlx.factory.evidence import EvidenceSourceDraw
    from bilqis_mlx.runtime import factory_evaluation_batching as batching
    from bilqis_mlx.runtime.bamf_operator.session_parts import session_support as session
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import _accepted_predictions
    from bilqis_mlx.runtime.factory_retention_owner import (
        bind_current_retention_protection_plan, bind_current_retention_source_rows,
        require_current_retention_source_rows,
    )
    from bilqis_mlx.runtime.retention.local_screen_support import split_cached_rows
    from bilqis_mlx.runtime.microbatch import route_loss
    from bilqis_mlx.runtime.mlx_memory import training_memory_policy

    finalize = batching.finalize_source_backbone_hidden
    norm = route_loss._norm
    traces = []
    lessons = []
    decisions = []
    decision = route_loss._decision_logits

    def capture_decision(params, *inputs):
        logits = decision(params, *inputs)
        decisions.append((params, inputs, logits))
        return logits

    def capture(producer):
        result = finalize(producer)
        length = min(len(row.positions) for row in producer._compiled.compiled.rows)
        tensors = (producer._encoded.global_seeds, *producer._trace_boundaries[1:])
        traces.append([t[:, :length] for t in tensors])
        return result

    def readout(value, gamma):
        result = norm(value, gamma)
        traces[-1].append(result)
        return result

    def variation(tensor):
        a = np.asarray(tensor)
        return float(np.linalg.norm(a - a.mean(0)) / max(np.linalg.norm(a), 1e-12))

    with training_memory_policy(mx, ceiling_bytes=12 * 2**30) as memory_policy, evidence_mode(strict=False):
        print("FIXTURE_MEMORY_POLICY", {key: memory_policy[key] for key in (
            "memory_ceiling_bytes", "wired_limit_bytes", "device_working_set_bytes")}, flush=True)
        host = session.AcceptedRuntimeHost(root)
        with patch.object(session, "AcceptedRuntimeHost", return_value=host):
            parent, ctx, atlas, _ = session._execution_context(root)
        cache = host._accepted_cache
        bind_current_retention_protection_plan(ctx, parent, cache)

        for cap in ("A.EDGE", "A.IDENTITY", "A.LINK"):
            bind_current_retention_source_rows(ctx, cache, cap)
            _, target, rows = require_current_retention_source_rows(cache, ctx.release, cap)
            (seed, panel), _ = split_cached_rows(rows, target)
            draws = tuple(EvidenceSourceDraw(r["id"], seed, len(panel)) for r in panel)
            traces.clear()
            decisions.clear()
            with patch.object(batching, "finalize_source_backbone_hidden", capture), \
                    patch.object(route_loss, "_norm", readout), \
                    patch.object(route_loss, "_decision_logits", capture_decision):
                answers = _accepted_predictions(ctx, parent, atlas, panel, draws)
            if len(panel) != 6 or sum(r["gold"] == "TRUE" for r in panel) != 3:
                raise AssertionError("Expected a balanced six-question Boolean lesson")
            if len(traces) != 1 or len(decisions) != 1:
                raise AssertionError(f"{cap} expected one vectorized Boolean decision")
            params, inputs, logits = decisions[0]
            if logits.shape != (6, 2) or set(answers.values()) - {"TRUE", "FALSE"}:
                raise AssertionError("Expected resolved binary answers")
            # Each row can order its legal values differently.
            correct = mx.array([answers[r["id"]] == r["gold"] for r in panel])
            index = mx.argmax(logits, axis=1).astype(mx.int32)
            lessons.append((params, inputs, mx.where(correct, index, 1 - index)))
            trace = [round(variation(t), 6) for t in traces[0]]
            print("TRACE", cap, trace, flush=True)
            if parent.generation == 0:
                verify_geometry(cap, trace)
        verify_recall(lessons)


def command(root, *args):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "scripts.quality.learning.fixture",
         "governed", str(root), *args],
        timeout=420, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(result.stdout[-1600:].decode(errors="replace"))


if __name__ == "__main__":
    from bilqis_mlx.presentation.student_commands import CREATE_DEFAULTS
    with tempfile.TemporaryDirectory(prefix="bilqis-learning-safety-") as tmp:
        root = Path(tmp) / "student"
        os.environ.update(BILQIS_DATA_PLANE=str(Path(tmp) / "plane.sqlite3"),
                          BILQIS_REDUCED_LEARNING_RATE="1", BILQIS_TAUGHT_REFERENCE_PANEL="1",
                          BILQIS_REFERENCE_REHEARSAL="0", BILQIS_FRESH_PRIMARY_PER_STEP="0",
                          BILQIS_FROZEN_SEMANTIC_HEAD="0", BILQIS_BOOLEAN_CONTRAST="0")
        from bilqis_mlx.runtime.disk import headroom_snapshot
        print("FIXTURE_DISK_BUDGET", headroom_snapshot(root, reserve_gib=FIXTURE_RESERVE_GIB),
              flush=True)
        provision_fixture_account(root)
        command(root, "--run-id", "learning-safety-543", *CREATE_DEFAULTS)
        with fixture_account(root):
            measure(root)
