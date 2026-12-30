"""C09 proposal reads an existing public registry lock without provisioning anything."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import _darwin_source_authority as owner


class ReadOnlyTrustRootTests(unittest.TestCase):
    def test_read_only_host_registry_refuses_missing_lock_without_create(self):
        with TemporaryDirectory() as directory:
            root = Path(directory) / '.entif-ai' / 'bilqis'
            root.mkdir(parents=True)
            registry = root / 'source-authority-registry.json'
            registry.write_text('{}')  # opaque file test, never a real registry or signer
            lock = root / '.authority-store-lifecycle.lock'
            with patch.object(owner, '_effective_account_home', return_value=(os.geteuid(), directory)):
                with self.assertRaises(BilqisError):
                    owner.open_host_source_authority_registry_fd(max_bytes=256, read_only=True)
                self.assertFalse(lock.exists())
                lock.touch(mode=0o600)
                before = (registry.read_bytes(), registry.stat().st_mtime_ns, lock.stat().st_mtime_ns)
                descriptor = owner.open_host_source_authority_registry_fd(max_bytes=256, read_only=True)
                try:
                    self.assertEqual(os.read(descriptor, 256), b'{}')
                finally:
                    os.close(descriptor)
                self.assertEqual((registry.read_bytes(), registry.stat().st_mtime_ns,
                                  lock.stat().st_mtime_ns), before)
                self.assertFalse((root / 'source-authority-signer.json').exists())
