import sys

from bilqis_mlx.runtime.memory_safety import MIB, TrainerMemoryPolicy
from bilqis_mlx.runtime.trainer_resource_governor import run_governed_command


def test_governor_counts_descendant_memory_in_the_process_group():
    child = (
        "import time; payload=bytearray(128*1024*1024); "
        "print(len(payload), flush=True); time.sleep(3)"
    )
    parent = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{child!r}]); time.sleep(3)"
    )
    policy = TrainerMemoryPolicy(
        ceiling_bytes=96 * MIB,
        warning_bytes=48 * MIB,
        trip_bytes=64 * MIB,
        sample_interval_seconds=0.02,
    )

    result = run_governed_command(
        [sys.executable, "-B", "-c", parent], policy=policy,
        stdout=-3, stderr=-3)

    assert result.status == "RESOURCE_ENVELOPE_EXCEEDED"
    assert result.max_physical_footprint_bytes >= policy.trip_bytes
