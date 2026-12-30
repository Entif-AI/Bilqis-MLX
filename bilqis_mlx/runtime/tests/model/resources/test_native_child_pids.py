"""Native CR-8s monitoring, independent of MLX and trainer state."""
import ctypes
import os
import subprocess
import sys
from unittest.mock import Mock

from bilqis_mlx.runtime import trainer_resource_governor as governor


def test_native_tree_counts_detached_grandchild_without_ps(monkeypatch):
    child = (
        "import subprocess,sys; "
        "p=subprocess.Popen(['/bin/sleep','5'],start_new_session=True); "
        "print(p.pid,flush=True); sys.stdin.readline(); p.terminate(); p.wait()"
    )
    with subprocess.Popen([sys.executable, "-B", "-c", child],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            grandchild = int(process.stdout.readline())
            monkeypatch.setattr(governor, "_process_parent_map", Mock(side_effect=AssertionError))
            assert governor._owned_process_ids(process.pid) == (process.pid, grandchild)
            assert governor._physical_footprint_bytes(process.pid) > 0
        finally:
            process.stdin.close()
            process.wait(timeout=8)


def test_full_native_buffer_retries_in_bytes(monkeypatch):
    calls = []

    def query(pid, buffer, size):
        assert size == ctypes.sizeof(buffer)
        calls.append(size)
        count = min(len(buffer), 19)
        buffer[:count] = list(range(1, count + 1))
        return count

    monkeypatch.setattr(governor, "_CHILD_QUERY", query)
    assert governor._native_children(42) == list(range(1, 20))
    assert len(calls) == 2


def test_unavailable_query_never_polls_ps(monkeypatch):
    monkeypatch.setattr(governor.sys, "platform", "darwin")
    monkeypatch.setattr(governor, "_process_parent_map", Mock(side_effect=AssertionError))
    for query in (None, Mock(return_value=-1), Mock(return_value=1)):
        monkeypatch.setattr(governor, "_CHILD_QUERY", query)
        assert governor._physical_footprint_bytes(os.getpid()) is None


def test_linux_portable_query_counts_only_owned_descendants(monkeypatch):
    monkeypatch.setattr(governor.sys, "platform", "linux")
    monkeypatch.setattr(governor, "_CHILD_QUERY", None)
    monkeypatch.setattr(governor, "_process_parent_map", lambda: {2: 1, 3: 2, 4: 3, 5: 1})
    assert governor._owned_process_ids(2) == (2, 3, 4)
    assert governor._owned_process_ids(99) is None


def test_emergency_cleanup_discovers_detached_children(monkeypatch):
    monkeypatch.setattr(governor, "_CHILD_QUERY", None)
    monkeypatch.setattr(governor, "_process_parent_map", lambda: {2: 1, 3: 2, 4: 3, 5: 1})
    kill = Mock()
    monkeypatch.setattr(os, "kill", kill)
    monkeypatch.setattr(os, "killpg", Mock())
    governor._kill_owned_process_tree(2, 9)
    assert [call.args[0] for call in kill.call_args_list] == [4, 3]


def test_saturated_final_buffer_refuses_partial_coverage(monkeypatch):
    monkeypatch.setattr(governor, "_MAX_CHILD_PID_CAPACITY", 32)
    monkeypatch.setattr(governor, "_CHILD_QUERY", lambda pid, buf, size: len(buf))
    assert governor._native_children(42) is None
