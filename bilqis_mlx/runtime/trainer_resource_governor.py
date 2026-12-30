"""External memory containment for Bilqis trainer processes."""
from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from .memory_safety import (
    DEFAULT_SAMPLE_INTERVAL_MS, TRAINER_MEMORY_CEILING_ENV, TrainerMemoryPolicy,
    process_memory_snapshot,
)


GOVERNOR_NAME = "Deh Guhbohnayhituh"
GOVERNOR_MODEL = "CR-8s"
GOVERNOR_ENV = "BILQIS_TRAINER_RESOURCE_GOVERNOR"
SCHEMA = "bilqis.trainer-resource-governor.deh-guhbohnayhituh-cr8s/v1"
MAX_UNAVAILABLE_FOOTPRINT_SAMPLES = 3
HUMAN_TRAIN_SAMPLE_MS = 500


@dataclass(frozen=True)
class GovernorResult:
    status: str
    returncode: int | None
    guard_reason: str | None
    max_physical_footprint_bytes: int
    sample_count: int
    warning_emitted: bool
    policy: dict

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "governor": GOVERNOR_NAME, "model": GOVERNOR_MODEL,
                **asdict(self)}


def governor_active() -> bool:
    return os.environ.get(GOVERNOR_ENV) == GOVERNOR_MODEL


def _process_parent_map() -> dict[int, int] | None:
    completed = subprocess.run(
        ["ps", "-axo", "pid=,ppid="],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    if completed.returncode:
        return None
    result = {}
    for row in completed.stdout.splitlines():
        try:
            pid_text, parent_text = row.split()
        except ValueError:
            continue
        try:
            pid, parent = int(pid_text), int(parent_text)
        except ValueError:
            continue
        if pid > 0 and parent >= 0:
            result[pid] = parent
    return result


def _load_child_query():
    try:
        query = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_listchildpids
    except (OSError, AttributeError):
        return None
    query.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_int)
    query.restype = ctypes.c_int
    return query


_CHILD_QUERY = _load_child_query()
# Cap temporary child enumeration storage at 256 KiB of 32-bit Darwin PIDs.
# A saturated final buffer is an unavailable measurement, never a partial sum.
_MAX_CHILD_PID_CAPACITY = 65536


def _native_children(pid):
    # libproc accepts buffer bytes but returns a PID count. A full buffer
    # cannot distinguish an exact fit from truncation.
    capacity = 16
    while capacity <= _MAX_CHILD_PID_CAPACITY:
        buffer = (ctypes.c_int * capacity)()
        ctypes.set_errno(0)
        count = _CHILD_QUERY(pid, buffer, ctypes.sizeof(buffer))
        if ctypes.get_errno() or not 0 <= count <= capacity:
            return None
        if count < capacity:
            children = buffer[:count]
            return children if all(child > 0 for child in children) else None
        capacity *= 2
    return None


def _descendants(root_pid, children_for):
    owned = [root_pid]
    seen = {root_pid}
    for parent in owned:
        children = children_for(parent)
        if children is None:
            return None
        for pid in children:
            if pid not in seen:
                seen.add(pid)
                owned.append(pid)
    return tuple(owned)


def _ps_process_ids(root_pid):
    """Portable process-tree enumeration; Darwin uses it only for emergency cleanup."""
    parents = _process_parent_map()
    if parents is None or root_pid not in parents:
        return None
    children = {}
    for pid, parent in parents.items():
        children.setdefault(parent, []).append(pid)
    return _descendants(root_pid, lambda pid: children.get(pid, ()))


def _owned_process_ids(root_pid: int) -> tuple[int, ...] | None:
    if sys.platform == "linux":
        return _ps_process_ids(root_pid)
    if _CHILD_QUERY is None:
        return None
    # A nonexistent PID also produces an empty child list.
    try:
        os.kill(root_pid, 0)
        return _descendants(root_pid, _native_children)
    except OSError:
        return None


def _owned_process_tree_footprint_bytes(root_pid: int) -> int | None:
    owned = _owned_process_ids(root_pid)
    if owned is None:
        return None
    total = 0
    for pid in owned:
        sample = process_memory_snapshot(pid)
        if sample is None:
            if pid == root_pid:
                return None
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            except OSError:
                return None
            return None
        total += sample.physical_footprint_bytes
    return total


def _kill_owned_process_tree(root_pid: int, signum: int) -> None:
    owned = _owned_process_ids(root_pid)
    if owned is None:
        owned = _ps_process_ids(root_pid)
    if owned is not None:
        for pid in reversed(owned):
            if pid == root_pid:
                continue
            try:
                os.kill(pid, signum)
            except ProcessLookupError:
                pass
    try:
        os.killpg(root_pid, signum)
    except ProcessLookupError:
        try:
            os.kill(root_pid, signum)
        except ProcessLookupError:
            pass


def _physical_footprint_bytes(pid: int) -> int | None:
    return _owned_process_tree_footprint_bytes(pid)


def supervise_running_process(
        process, *, policy: TrainerMemoryPolicy,
        footprint_bytes=_physical_footprint_bytes, sleep=time.sleep,
        kill_process_group=_kill_owned_process_tree, on_sample=None) -> GovernorResult:
    maximum = 0
    count = 0
    warned = False
    unavailable = 0
    while True:
        code = process.poll()
        if code is not None:
            return GovernorResult(
                "EXITED", code, None, maximum, count, warned, policy.to_dict())
        footprint = footprint_bytes(process.pid)
        if footprint is None:
            unavailable += 1
            if unavailable >= MAX_UNAVAILABLE_FOOTPRINT_SAMPLES:
                try:
                    kill_process_group(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                code = process.wait()
                return GovernorResult(
                    "RESOURCE_GOVERNOR_UNAVAILABLE", code,
                    "owned process tree physical footprint measurement unavailable",
                    maximum, count, warned, policy.to_dict())
        else:
            unavailable = 0
            footprint = int(footprint)
            count += 1
            maximum = max(maximum, footprint)
            warned = warned or footprint >= policy.warning_bytes
            if on_sample is not None:
                on_sample(footprint, maximum, count, warned)
            if footprint >= policy.trip_bytes:
                try:
                    kill_process_group(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                code = process.wait()
                return GovernorResult(
                    "RESOURCE_ENVELOPE_EXCEEDED", code,
                    "owned process tree physical footprint ceiling", maximum, count, warned,
                    policy.to_dict())
        # A missing measurement must not extend the fail-closed retry window.
        interval = policy.sample_interval_seconds
        sleep(min(interval, DEFAULT_SAMPLE_INTERVAL_MS / 1000) if unavailable else interval)


def _write_receipt(path: Path, result: GovernorResult, command) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {**result.to_dict(), "command": list(command)}
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def run_governed_command(
        command, *, policy: TrainerMemoryPolicy, cwd=None, env=None,
        receipt_path: Path | None = None, stdout=None, stderr=None) -> GovernorResult:
    environment = dict(os.environ if env is None else env)
    environment[GOVERNOR_ENV] = GOVERNOR_MODEL
    process = subprocess.Popen(
        list(command), cwd=cwd, env=environment, stdout=stdout, stderr=stderr,
        start_new_session=True)
    try:
        result = supervise_running_process(process, policy=policy)
    except KeyboardInterrupt:
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        result = GovernorResult(
            "INTERRUPTED", process.wait(), "operator interrupt", 0, 0, False,
            policy.to_dict())
    if receipt_path is not None:
        _write_receipt(Path(receipt_path), result, command)
    return result


def run_governed_train(raw_argv, *, run_dir: Path, ceiling_gib: float) -> int:
    policy = TrainerMemoryPolicy.from_environment(
        ceiling_gib, default_sample_ms=HUMAN_TRAIN_SAMPLE_MS)
    run_dir = Path(run_dir).expanduser()
    receipt = run_dir.parent / f".{run_dir.name}.trainer-resource-governor.json"
    command = [sys.executable, "-B", "-m", "bilqis_mlx.cli", *raw_argv]
    environment = dict(os.environ)
    environment[TRAINER_MEMORY_CEILING_ENV] = str(ceiling_gib)
    environment.setdefault("BILQIS_TRAINER_MEMORY_SAMPLE_MS", str(HUMAN_TRAIN_SAMPLE_MS))
    result = run_governed_command(
        command, policy=policy, env=environment, receipt_path=receipt)
    if result.status in {"RESOURCE_ENVELOPE_EXCEEDED", "RESOURCE_GOVERNOR_UNAVAILABLE"}:
        print(
            f"TRAINER RESOURCE GUARD TRIPPED: {GOVERNOR_NAME} ({GOVERNOR_MODEL}) "
            f"stopped the trainer ({result.guard_reason}). Receipt: {receipt}",
            file=sys.stderr,
        )
        return 128 + signal.SIGKILL
    return int(result.returncode or 0)


__all__ = (
    "GOVERNOR_ENV", "GOVERNOR_MODEL", "GOVERNOR_NAME", "GovernorResult",
    "governor_active", "run_governed_command", "run_governed_train",
    "supervise_running_process",
)
