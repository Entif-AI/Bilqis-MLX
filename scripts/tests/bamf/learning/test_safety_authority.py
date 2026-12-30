"""The learning-safety witness owns a disposable independent C09 registry."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import _darwin_source_authority as boundary
from bilqis_mlx.runtime.bamf_bundle.source_authority_custody import (
    read_host_system_source_authority_registry,
)
from scripts.quality.learning.fixture import fixture_account, provision_fixture_account


class LearningSafetyAuthorityTests(unittest.TestCase):
    def test_fixture_does_not_depend_on_or_provision_effective_host_account(self):
        with TemporaryDirectory(prefix="bilqis-learning-safety-") as directory:
            parent = Path(directory)
            root = parent / "student"
            clean_host = parent / "clean-host"
            clean_host.mkdir(mode=0o700)
            with patch.object(boundary, "_effective_account_home",
                              return_value=(os.geteuid(), str(clean_host))):
                with self.assertRaises(BilqisError) as caught:
                    read_host_system_source_authority_registry()
                self.assertEqual(caught.exception.context["reason"],
                                 "BAMF_C09_SOURCE_AUTHORITY_TRUST_ROOT_REQUIRED")
                digest = provision_fixture_account(root)
                with fixture_account(root):
                    registry = read_host_system_source_authority_registry()
                    self.assertEqual(registry.digest, digest)
                    self.assertEqual(registry.keys[0].owner_id, "fixture:learning-safety")
                self.assertFalse(list(clean_host.iterdir()))
                self.assertFalse(root.exists())
                self.assertFalse((parent / "account" / ".entif-ai" / "bilqis"
                                  / "source-authority-signer.json").exists())
                with self.assertRaises(BilqisError):
                    read_host_system_source_authority_registry()

    def test_fixture_refuses_unscoped_student_root(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "student"
            with self.assertRaises(ValueError):
                provision_fixture_account(root)
            self.assertFalse((root.parent / "account").exists())


if __name__ == "__main__":
    unittest.main()
