"""Actual native pytest receipt checks, separately scheduled with the pytest gate."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.quality.native_verification.result import RESULT_ENV, RESULT_SCHEMA


class NativePytestReceiptWitness(TestCase):
    def test_actual_pytest_ordinary_status_and_receipt_qualification(self):
        with TemporaryDirectory() as temporary:
            root=Path(temporary)
            target=root/"test_fixture.py"
            marker=root/"receipt.json"
            variants=(
                ("def test_pass(): assert True\n",(),0,True),
                ("import unittest\nclass Case(unittest.TestCase):\n"
                 "    def test_subtests(self):\n"
                 "        with self.subTest(x=1): self.assertTrue(True)\n"
                 "        with self.subTest(x=2): self.assertTrue(True)\n",(),0,True),
                ("import unittest\nclass Case(unittest.TestCase):\n"
                 "    def test_subtests(self):\n"
                 "        with self.subTest(x=1): self.assertTrue(False)\n",(),1,False),
                ("import unittest\nclass Case(unittest.TestCase):\n"
                 "    def test_subtests(self):\n"
                 "        with self.subTest(x=1): self.skipTest('fixture')\n",(),0,False),
                ("import pytest\n@pytest.mark.skip(reason='fixture')\ndef test_skip(): pass\n",(),0,False),
                ("import pytest\n@pytest.mark.xfail(reason='fixture')\ndef test_xfail(): assert False\n",(),0,False),
                ("def test_one(): pass\ndef test_two(): pass\n",("-k","test_one"),0,False),
                ("import pytest\n@pytest.fixture\ndef item():\n    yield 1\n    assert False\ndef test_item(item): assert item==1\n",(),1,False),
            )
            for contents,extra,code,receipt in variants:
                with self.subTest(contents=contents):
                    target.write_text(contents)
                    marker.unlink(missing_ok=True)
                    result=subprocess.run(
                        [sys.executable,"-B","-m","scripts.quality.native_verification.result",
                         "-m","pytest","-q","-p","no:cacheprovider",str(target),*extra],
                        env=dict(os.environ,**{RESULT_ENV:str(marker)},PYTHONDONTWRITEBYTECODE="1"),
                        capture_output=True,text=True,timeout=30)
                    self.assertEqual(result.returncode,code,result.stdout+result.stderr)
                    self.assertEqual(marker.exists(),receipt)
                    if receipt:
                        self.assertEqual(json.loads(marker.read_text()),
                                         {"schema":RESULT_SCHEMA,"tests":1,"result":"PASS"})
