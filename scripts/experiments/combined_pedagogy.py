#!/usr/bin/env python3
"""Paired, clone-only combined teaching trajectory; never publishes a candidate."""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import time

from combined_pedagogy_codec import combined_encoding

CAPS = ("B.AND", "B.IFF", "B.NOT", "B.OR", "B.IMPLIES", "B.XOR",
        "B.COMPOSITE", "B.IDBOOLOPS")
PROTECTED = ("A.EDGE", "A.MAPS", "A.LINK", "A.MEMBER", "A.IDENTITY", "A.PARENT")
BROAD = [(c, r) for r in range(2) for c in CAPS]
STAGED = [(c, r) for group in (CAPS[:2], CAPS[2:6], CAPS[6:])
          for r in range(2) for c in group]


def emit(event, **data):
    print(json.dumps(dict(event=event, **data), default=str), flush=True)


def worker(root, arm, rounds, steps, seed):
    import mlx.core as mx
    from bilqis_mlx.runtime.bamf_operator.session_parts.session_support import _execution_context
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    from bilqis_mlx.runtime.mlx_memory import training_memory_policy
    from bilqis_mlx.runtime.factory_candidate_training import _execute_prepared_candidate
    from bilqis_mlx.runtime.factory_training_bridge import (
        prepare_factory_training_batch, LearningFirstPreparationCache)
    from bilqis_mlx.runtime.factory_candidate_components import _resource_plan
    from bilqis_mlx.runtime.factory_candidate_microbatch import execute_factory_logical_batch
    from bilqis_mlx.runtime.candidate.execution import _learning_first_admit
    from bilqis_mlx.runtime.tests.batch.training.visit_provenance_support import visit_provenance
    from bilqis_mlx.factory.teaching import describe_delivered_teaching
    from bilqis_mlx.runtime.bamf_operator.accepted_learning_evidence import (
        _answer_text, factory_evaluation_instruments, factory_complete_solver)

    mx.set_default_device(mx.gpu)
    cache_generation = _execute_prepared_candidate.__globals__["_candidate_cache_and_generation"]
    combined = arm == "combined"
    order = STAGED if combined else BROAD
    assert Counter(BROAD) == Counter(STAGED)
    with training_memory_policy(mx, ceiling_bytes=12*2**30), evidence_mode(strict=False):
        parent, ctx, atlas, feature = _execution_context(root / "aspirant")
        auth = ctx._accepted_feature_context
        hp = parent.optimizer_hyperparameters
        base = parent.retained_state.optimizer.parameters
        # This worker owns a private, unpublished clone with a fixed accepted
        # parent. Reuse the owner-bound cache just as ordinary non-strict visits do.
        accepted_cache = ctx._accepted_runtime_host._accepted_cache

        def panel(cap, coordinate, count, variant=False):
            with combined_encoding(variant, cap):
                rows = tuple(ctx.draw_rows(seed=coordinate, capability=cap, each=count))
                assert len(rows) == count == len({r["id"] for r in rows})
                execution = ctx.release.execution_plan.capability_map[cap]
                delivery = describe_delivered_teaching(
                    ctx.release, cap, execution.teaching_option_ids[0], rows)
            return cap, coordinate, rows, delivery, variant

        def score(p, parameters):
            cap, coordinate, rows, _, variant = p
            with combined_encoding(variant, cap):
                instruments = factory_evaluation_instruments(
                    ctx, parent, str(atlas), rows, seed=coordinate, each=len(rows),
                    authenticated=auth, release_prevalidated=True)
                solver, generation = factory_complete_solver(
                    ctx, parent, str(atlas), instruments, authenticated=auth,
                    parameters=parameters)
                values = solver.evaluate_cases(
                    tuple(item.case.goal for item in instruments), generation)
                return sum(_answer_text(v.answer) == r["gold"]
                           for r, (v, _) in zip(rows, values, strict=True))

        def assess(panels, parameters):
            return {str(k): score(p, parameters) for k, p in panels.items()}

        def train(candidate, p, count):
            cap, coordinate, rows, delivery, variant = p
            prep_cache = LearningFirstPreparationCache()
            with combined_encoding(variant, cap):
                for j in range(count):
                    cache, generation = cache_generation(
                        root / "aspirant", ctx, parent, candidate, None,
                        accepted_cache=accepted_cache)
                    prepared = prepare_factory_training_batch(
                        ctx, parent, atlas, feature, rows, generation, capability=cap,
                        delivery=delivery, requested_count=len(rows),
                        source_seed=coordinate, source_each=len(rows),
                        optimizer_step_seed=coordinate+j,
                        visit_provenance=visit_provenance(cap, generation=parent.generation),
                        teacher_strategy={"policy": "c02-parent-integration"},
                        semantic_context=auth, learning_first_cache=prep_cache)
                    plan, _ = _resource_plan(prepared, parent, None)
                    parameters = base if candidate is None else candidate.optimizer.parameters
                    grad, *_ = execute_factory_logical_batch(
                        parameters, prepared, ctx, prepared.semantic_context.snapshot,
                        generation, cache, plan)
                    candidate = _learning_first_admit(
                        parent, cache, candidate, grad, hp, 1., prepared)
                    mx.eval(candidate.optimizer.parameters, candidate.optimizer.m,
                            candidate.optimizer.v, candidate.optimizer.update_counts)
            return candidate

        run_rounds(arm, rounds, steps, seed, combined, order, parent, base,
                   panel, assess, train, mx)


def run_rounds(arm, rounds, steps, seed, combined, order, parent, base,
               panel, assess, train, mx):
    fixed = {c: panel(c, seed+80000+i, 12) for i, c in enumerate(CAPS)}
    protected = {c: panel(c, seed+90000+i, 6) for i, c in enumerate(PROTECTED)}
    fixed_before, protected_before = assess(fixed, base), assess(protected, base)
    candidate = None
    anchor = None
    emit("baseline", arm=arm, generation=parent.generation,
         fixed=fixed_before, protected=protected_before)
    for cycle in range(rounds):
        start = time.monotonic()
        panels = {}
        for cap, r in BROAD:
            coordinate = seed + cycle*1000 + 100*CAPS.index(cap) + 10*r
            p = panel(cap, coordinate, 12, combined)
            if combined and cap in {"B.AND", "B.COMPOSITE"}:
                native = panel(cap, coordinate, 12)
                if cap == "B.AND":
                    assert Counter(tuple(x["operand_truths"]) for x in p[2]) == (
                        Counter(tuple(x["operand_truths"]) for x in native[2]))
                    assert all(x["record"]["query"]["kind"] == "apply" and
                               all(y["kind"] in {"literal", "variable"}
                                   for y in x["record"]["query"]["args"])
                               for x in p[2])
                else:
                    assert [x["id"] for x in p[2]] == [x["id"] for x in native[2]]
                    assert all((x["tokens"] != y["tokens"]) ==
                               (x["composition_width"] == 2)
                               for x, y in zip(p[2], native[2], strict=True))
            panels[(cap, r)] = p
        if anchor is None:
            anchor = panels
        for key in order:
            candidate = train(candidate, panels[key], steps)
        assert candidate.update_steps == (cycle+1)*16*steps + cycle*6
        immediate = assess(panels, candidate.optimizer.parameters)
        for i, cap in enumerate(PROTECTED[:3]):
            candidate = train(candidate, panel(cap, seed+60000+cycle*10+i, 4), 2)
        params = candidate.optimizer.parameters
        delayed = assess(panels, params)
        anchors = delayed if cycle == 0 else assess(anchor, params)
        emit("round", arm=arm, round=cycle+1, generation=parent.generation,
             updates=candidate.update_steps, seconds=round(time.monotonic()-start, 3),
             peak_mlx_gib=round(mx.get_peak_memory()/2**30, 3),
             taught_immediate=immediate, taught_delayed=delayed, first_round_recall=anchors,
             native_fixed=assess(fixed, params), protected=assess(protected, params),
             panel_digest=hashlib.sha256(json.dumps({
                 str(k): [r["id"] for r in p[2]] for k, p in panels.items()
             }, sort_keys=True).encode()).hexdigest())
    emit("arm_complete", arm=arm, updates=candidate.update_steps)


def clone_tree(source, destination, clone):
    destination.mkdir()
    for directory, dirs, files in os.walk(source):
        relative = Path(directory).relative_to(source)
        for name in dirs:
            if (Path(directory)/name).is_symlink():
                raise RuntimeError("Symlink in clone source")
            (destination/relative/name).mkdir()
        for name in files:
            clone(Path(directory)/name, destination/relative/name)


def launch(args):
    from bilqis_mlx.runtime.trainer_resource_governor import run_governed_command
    from bilqis_mlx.runtime.memory_safety import TrainerMemoryPolicy, TRAINER_MEMORY_CEILING_ENV

    source = args.source.expanduser().resolve()
    plane = Path(os.environ.get("BILQIS_DATA_PLANE", str(
        Path.home()/"Library/Application Support/Bilqis-MLX/data-plane.sqlite3"
    ))).expanduser().resolve()
    native_clone = ctypes.CDLL(None, use_errno=True).clonefile
    native_clone.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int)
    native_clone.restype = ctypes.c_int

    def clone(src, dst):
        if not stat.S_ISREG(src.lstat().st_mode):
            raise RuntimeError(f"Not a regular file: {src}")
        if native_clone(os.fsencode(src), os.fsencode(dst), 0):
            raise OSError(ctypes.get_errno(), f"APFS clone failed: {src}")

    def stamps():
        return {p: (p.stat().st_size, p.stat().st_mtime_ns, p.stat().st_ino)
                for p in (source/"bamf-state.json", plane, plane.with_name(plane.name+"-wal"))
                if p.exists()}

    with (source/".bamf-operator.lock").open("rb") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Trainer is running; stop it at a safe visit boundary.")
        before = stamps()
        pointer = (source/"bamf-state.json").read_bytes()
        # Long-lived clone custody must not be subject to OS temporary-file
        # cleanup. Keep it beside, never inside, the stopped learner.
        root = Path(tempfile.mkdtemp(
            prefix=".bilqis-combined-pedagogy-", dir=source.parent))
        try:
            free = shutil.disk_usage(root).free
            if free < 105*2**30:
                raise RuntimeError("Insufficient disk headroom")
            emit("start", generation=json.loads(pointer)["generation"], seed=args.seed,
                 rounds=args.rounds, steps_per_visit=args.steps_per_visit,
                 free_gib=round(free/2**30, 2), diagnostic_only=True)
            for arm in ("control", "combined"):
                dest = root/arm
                dest.mkdir()
                clone_tree(source, dest/"aspirant", clone)
                for p in before:
                    if p != source/"bamf-state.json":
                        clone(p, dest/p.name)
                for suffix in (".objects", ".archive"):
                    path = plane.with_name(plane.name+suffix)
                    if path.is_dir():
                        clone_tree(path, dest/path.name, clone)
                isolated_plane = dest/plane.name
                if isolated_plane.resolve() == plane:
                    raise RuntimeError("Data-plane isolation failure")
                (dest/".disposable-combined").touch()
                env = dict(os.environ, PYTHONPATH=str(Path.cwd()),
                           BILQIS_DATA_PLANE=str(isolated_plane),
                           BILQIS_TRAINER_MEMORY_SAMPLE_MS="500",
                           PYTHONDONTWRITEBYTECODE="1", BILQIS_TEST_WORKERS="1")
                env[TRAINER_MEMORY_CEILING_ENV] = "12"
                started = time.monotonic()
                result = run_governed_command(
                    [sys.executable, "-B", __file__, "--worker", str(dest), arm,
                     str(args.rounds), str(args.steps_per_visit), str(args.seed)],
                    policy=TrainerMemoryPolicy.from_gib(12, sample_interval_ms=500),
                    env=env, receipt_path=dest/"governor.json")
                emit("governor", arm=arm, status=result.status,
                     returncode=result.returncode,
                     peak_physical_gib=round(result.max_physical_footprint_bytes/2**30, 3),
                     seconds=round(time.monotonic()-started, 2))
                if result.status != "EXITED" or result.returncode:
                    raise SystemExit("Experiment interrupted; partial output is diagnostic only.")
                shutil.rmtree(dest)
        finally:
            unchanged = before == stamps() and pointer == (source/"bamf-state.json").read_bytes()
            shutil.rmtree(root)
            emit("cleanup", live_unchanged=unchanged, clones_removed=not root.exists())
            if not unchanged:
                raise RuntimeError("Live source changed during experiment")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        root, arm, rounds, steps, seed = sys.argv[2:]
        root = Path(root).resolve()
        plane = Path(os.environ["BILQIS_DATA_PLANE"]).resolve()
        if (not (root/".disposable-combined").is_file()
                or plane.parent != root or not plane.is_file()
                or arm not in {"control", "combined"}):
            raise SystemExit("Refusing non-disposable worker")
        worker(root, arm, int(rounds), int(steps), int(seed))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path,
                        default=Path.home()/"Code/bilqis-mlx-runs/aspirant")
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--steps-per-visit", type=int, default=8)
    parser.add_argument("--seed", type=int, default=5101)
    args = parser.parse_args()
    if not 1 <= args.rounds <= 24 or not 1 <= args.steps_per_visit <= 16:
        parser.error("rounds must be 1..24 and steps-per-visit 1..16")
    launch(args)


if __name__ == "__main__":
    main()
