"""The learning-safety witness owns a disposable independent C09 registry."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import _darwin_source_authority as boundary
from bilqis_mlx.runtime.bamf_bundle.source_authority_custody import (
    read_host_system_source_authority_registry,
)
from scripts.quality.learning.fixture import (
    FIXTURE_RESERVE_GIB, fixture_account, fixture_publication_budget, provision_fixture_account,
)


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

    def test_fixture_publication_preserves_real_guard_with_explicit_budget(self):
        from bilqis_mlx.runtime import bamf_first_student as foundation
        from bilqis_mlx.runtime.disk import assert_headroom

        with TemporaryDirectory(prefix="bilqis-learning-safety-") as directory:
            root = Path(directory) / "student"
            required = 256 * 1024**2
            # Model a smaller hosted volume, not an unlimited or disabled guard.
            available = 4 * 1024**3
            usage = SimpleNamespace(free=available)

            def publish(target, prepared, *, reserve_gib):
                return assert_headroom(target, required_bytes=required, reserve_gib=reserve_gib)

            with patch("shutil.disk_usage", return_value=usage):
                with self.assertRaisesRegex(RuntimeError, "DISK_BUDGET_EXHAUSTED"):
                    assert_headroom(root, required_bytes=required)
                with patch.object(foundation, "publish_initial_generation", Mock(side_effect=publish)) as real:
                    with fixture_publication_budget(root):
                        result = foundation.publish_initial_generation(root, object())
                        self.assertEqual(result["reserve_bytes"], int(FIXTURE_RESERVE_GIB * 1024**3))
                        with self.assertRaises(ValueError):
                            foundation.publish_initial_generation(root.parent / "other", object())
                    real.assert_called_once()
                with patch("shutil.disk_usage", return_value=SimpleNamespace(free=required)):
                    with self.assertRaisesRegex(RuntimeError, "DISK_BUDGET_EXHAUSTED"):
                        assert_headroom(root, required_bytes=required, reserve_gib=FIXTURE_RESERVE_GIB)

    def test_fixture_refuses_unscoped_student_root(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / "student"
            with self.assertRaises(ValueError):
                provision_fixture_account(root)
            self.assertFalse((root.parent / "account").exists())


if __name__ == "__main__":
    unittest.main()
