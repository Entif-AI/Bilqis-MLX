"""Detached Python workers must inherit Deh Guhbohnayhituh policy."""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.bamf.detached_long_run import _snapshot_workdir, _worker


class DetachedResourceGovernorTests(unittest.TestCase):
    def test_python_worker_forwards_custom_ceiling_to_child_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            snapshot = root / "snapshot"
            source.mkdir()
            (source / "subject.py").write_text("VALUE = 'before'\n", encoding="utf-8")
            snapshot_receipt = _snapshot_workdir(source, snapshot)
            receipt = root / "receipt.json"
            log = root / "run.log"
            args = SimpleNamespace(
                label="custom-resource-governor-test",
                workdir=snapshot,
                source_workdir=source,
                source_sha256=snapshot_receipt["source_sha256"],
                snapshot_sha256=snapshot_receipt["snapshot_sha256"],
                log=log,
                receipt=receipt,
                pid_file=root / "pid",
                no_notify=True,
                memory_ceiling_gib=14.0,
                command=[
                    sys.executable, "-B", "-c",
                    "import os; print('CEILING_ENV=' + str(os.environ.get("
                    "'BILQIS_TRAINER_MEMORY_CEILING_GIB')))",
                ],
            )

            self.assertEqual(_worker(args), 0)
            self.assertIn("CEILING_ENV=14.0", log.read_text(encoding="utf-8"))

    def test_python_worker_records_default_resource_governor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            snapshot = root / "snapshot"
            source.mkdir()
            (source / "subject.py").write_text("VALUE = 'before'\n", encoding="utf-8")
            snapshot_receipt = _snapshot_workdir(source, snapshot)
            receipt = root / "receipt.json"
            args = SimpleNamespace(
                label="resource-governor-test",
                workdir=snapshot,
                source_workdir=source,
                source_sha256=snapshot_receipt["source_sha256"],
                snapshot_sha256=snapshot_receipt["snapshot_sha256"],
                log=root / "run.log",
                receipt=receipt,
                pid_file=root / "pid",
                no_notify=True,
                command=[sys.executable, "-B", "-c", "print('bounded')"],
            )

            self.assertEqual(_worker(args), 0)
            result = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(result["resource_governor"]["model"], "CR-8s")
            self.assertEqual(
                result["resource_governor"]["policy"]["ceiling_bytes"],
                12 * 1024**3,
            )

    def test_env_wrapped_python_worker_records_resource_governor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            snapshot = root / "snapshot"
            source.mkdir()
            (source / "subject.py").write_text("VALUE = 'before'\n", encoding="utf-8")
            snapshot_receipt = _snapshot_workdir(source, snapshot)
            receipt = root / "receipt.json"
            args = SimpleNamespace(
                label="env-resource-governor-test",
                workdir=snapshot,
                source_workdir=source,
                source_sha256=snapshot_receipt["source_sha256"],
                snapshot_sha256=snapshot_receipt["snapshot_sha256"],
                log=root / "run.log",
                receipt=receipt,
                pid_file=root / "pid",
                no_notify=True,
                command=[
                    "/usr/bin/env", sys.executable, "-B", "-c", "print('bounded')",
                ],
            )

            self.assertEqual(_worker(args), 0)
            result = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(result["resource_governor"]["model"], "CR-8s")

    def test_env_wrapped_new_session_descendant_trips_outer_tree_governor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            snapshot = root / "snapshot"
            source.mkdir()
            (source / "subject.py").write_text("VALUE = 'before'\n", encoding="utf-8")
            snapshot_receipt = _snapshot_workdir(source, snapshot)
            receipt = root / "receipt.json"
            child = "import time; payload=bytearray(256*1024*1024); time.sleep(5)"
            parent = (
                "import subprocess,sys,time; "
                f"subprocess.Popen([sys.executable,'-B','-c',{child!r}],"
                "start_new_session=True); time.sleep(5)"
            )
            args = SimpleNamespace(
                label="env-tree-resource-governor-test",
                workdir=snapshot,
                source_workdir=source,
                source_sha256=snapshot_receipt["source_sha256"],
                snapshot_sha256=snapshot_receipt["snapshot_sha256"],
                log=root / "run.log",
                receipt=receipt,
                pid_file=root / "pid",
                no_notify=True,
                memory_ceiling_gib=0.25,
                command=[
                    "/usr/bin/env", sys.executable, "-B", "-c", parent,
                ],
            )
            margins = {
                "BILQIS_TRAINER_MEMORY_WARNING_MARGIN_MIB": "128",
                "BILQIS_TRAINER_MEMORY_TRIP_MARGIN_MIB": "64",
            }

            with patch.dict(os.environ, margins):
                self.assertNotEqual(_worker(args), 0)

            result = json.loads(receipt.read_text(encoding="utf-8"))
            governor = result["resource_governor"]
            self.assertEqual(governor["status"], "RESOURCE_ENVELOPE_EXCEEDED")
            self.assertGreaterEqual(
                governor["max_physical_footprint_bytes"],
                governor["policy"]["trip_bytes"],
            )


if __name__ == "__main__":
    unittest.main()
