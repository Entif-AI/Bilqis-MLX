"""Explicit MLX memory policy for long-running Bilqis training sessions."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager

from bilqis_mlx.errors import ErrorBus, SCHOOL
from bilqis_mlx.runtime.memory_safety import TrainerMemoryPolicy


POLICY = "bilqis.mlx.training-memory/governed-v2"


def _device_wired_limit(mx, ceiling_bytes):
    """Select a valid Metal wired limit from the actual device metadata."""
    device_info = getattr(mx, "device_info", None)
    info = device_info() if callable(device_info) else None
    working_set = info.get("max_recommended_working_set_size") if isinstance(info, dict) else None
    total_memory = info.get("memory_size") if isinstance(info, dict) else None
    if (type(working_set) is not int or working_set <= 0
            or type(total_memory) is not int or total_memory <= 1):
        ErrorBus.raise_(SCHOOL.BAMF_RESOURCES.INVALID, reason="BAMF_MEMORY_DEVICE_LIMIT_INVALID")
    return min(ceiling_bytes, working_set, total_memory - 1), working_set


@contextmanager
def training_memory_policy(mx, *, ceiling_bytes=None):
    """Apply secondary MLX limits while the external governor owns hard containment.

    Bilqis deliberately varies lesson shapes and answer heads across optimizer
    steps.  MLX's default free-buffer pool retains released Metal allocations
    for reuse, which lets those heterogeneous working sets accumulate toward
    the framework's system-sized cache ceiling. The MLX memory limit remains a
    graph-evaluation guideline and the wired limit applies only to wired MLX
    memory, bounded by the device's reported working-set size and total memory.
    Deh Guhbohnayhituh remains the authoritative process-footprint ceiling
    outside this process.
    """
    configured = TrainerMemoryPolicy.from_environment()
    selected_ceiling = configured.ceiling_bytes if ceiling_bytes is None else int(ceiling_bytes)
    if selected_ceiling <= 0:
        ErrorBus.raise_(SCHOOL.BAMF_RESOURCES.INVALID, reason="BAMF_MEMORY_CEILING_INVALID")
    previous_memory_limit = None
    previous_wired_limit = None
    set_memory_limit = getattr(mx, "set_memory_limit", None)
    set_wired_limit = getattr(mx, "set_wired_limit", None)
    wired_limit, device_working_set = (
        _device_wired_limit(mx, selected_ceiling) if callable(set_wired_limit) else (None, None))
    with ExitStack() as restore:
        if callable(set_memory_limit):
            previous_memory_limit = set_memory_limit(selected_ceiling)
            if previous_memory_limit is not None:
                restore.callback(set_memory_limit, previous_memory_limit)
        if callable(set_wired_limit):
            previous_wired_limit = set_wired_limit(wired_limit)
            if previous_wired_limit is not None:
                restore.callback(set_wired_limit, previous_wired_limit)
        previous_cache_limit = mx.set_cache_limit(0)
        restore.callback(mx.set_cache_limit, previous_cache_limit)
        restore.callback(mx.clear_cache)
        mx.clear_cache()
        yield {
            "policy": POLICY,
            "memory_ceiling_bytes": selected_ceiling,
            "wired_limit_bytes": wired_limit,
            "device_working_set_bytes": device_working_set,
            "cache_limit_bytes": 0,
            "previous_cache_limit_bytes": previous_cache_limit,
            "previous_memory_limit_bytes": previous_memory_limit,
            "previous_wired_limit_bytes": previous_wired_limit,
        }
