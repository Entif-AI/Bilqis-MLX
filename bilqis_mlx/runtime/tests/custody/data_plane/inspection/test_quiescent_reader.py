"""Read-only data-plane inspection: no creation, schema mutation or archive writes."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from bilqis_mlx.data_plane import DataPlane
from bilqis_mlx._data_plane.inspection.quiescent import open_quiescent_data_plane


def _fingerprint(root):
    return {str(p.relative_to(root)): (p.stat().st_ino, p.stat().st_size,
            p.stat().st_mtime_ns, p.stat().st_ctime_ns, sha256(p.read_bytes()).hexdigest())
            for p in root.rglob('*') if p.is_file()}


class QuiescentReaderTests(unittest.TestCase):
    def test_reads_real_archive_objects_and_nodes_without_mutation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            path = root / 'plane.sqlite3'
            plane = DataPlane(path)
            node, obj = b'accepted-manifest-fixture', b'correction-frontier-fixture'
            nd, od = sha256(node).hexdigest(), sha256(obj).hexdigest()
            plane.put_node(nd, node, 0, None)
            plane.put_object(od, obj)
            plane.close()
            before = _fingerprint(root)
            with open_quiescent_data_plane(path) as reader:
                self.assertEqual(reader.get_node(nd), node)
                self.assertEqual(reader.get_object(od), obj)
                self.assertFalse(hasattr(reader, 'put_node'))
            self.assertEqual(_fingerprint(root), before)

    def test_live_wal_or_missing_db_refuses_without_creating_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            path = root / 'plane.sqlite3'
            with self.assertRaisesRegex(ValueError, 'READ_ONLY_INSPECTION_INVALID'):
                with open_quiescent_data_plane(path):
                    self.fail('missing data plane must not be created')
            self.assertEqual(tuple(root.iterdir()), ())
            writer = DataPlane(path)
            try:
                before = _fingerprint(root)
                with self.assertRaisesRegex(ValueError, 'READ_ONLY_INSPECTION_INVALID'):
                    with open_quiescent_data_plane(path):
                        self.fail('active WAL must not be opened immutable')
                self.assertEqual(_fingerprint(root), before)
            finally:
                writer.close()

    def test_ancestor_alias_is_refused_but_exact_existing_path_is_readable(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            real = root / 'physical'
            real.mkdir()
            path = real / 'plane.sqlite3'
            DataPlane(path).close()
            alias = root / 'alias'
            alias.symlink_to(real, target_is_directory=True)
            before = _fingerprint(real)
            with self.assertRaisesRegex(ValueError, 'EXISTING_FILE_REQUIRED'):
                with open_quiescent_data_plane(alias / path.name):
                    self.fail('aliased data plane must not be opened')
            with open_quiescent_data_plane(path):
                pass
            self.assertEqual(_fingerprint(real), before)

    def test_missing_archive_lock_is_not_created_by_read(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            path = root / 'plane.sqlite3'
            plane = DataPlane(path)
            raw = b'fixture object'
            digest = sha256(raw).hexdigest()
            plane.put_object(digest, raw)
            plane.close()
            lock = root / 'plane.sqlite3.archive' / 'objects' / '.pack.lock'
            lock.unlink()  # disposable fixture only
            before = _fingerprint(root)
            with open_quiescent_data_plane(path) as reader:
                with self.assertRaisesRegex(ValueError, 'READ_ONLY_INSPECTION_INVALID'):
                    reader.get_object(digest)
            self.assertEqual(_fingerprint(root), before)

    def test_archive_hardlink_is_not_a_quiescent_owned_file(self):
        import os
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            path = root / 'plane.sqlite3'
            plane = DataPlane(path)
            raw = b'fixture object'
            digest = sha256(raw).hexdigest()
            plane.put_object(digest, raw)
            plane.close()
            pack = next((root / 'plane.sqlite3.archive' / 'objects').glob('*.pack'))
            os.link(pack, root / 'foreign-pack')
            before = _fingerprint(root)
            with open_quiescent_data_plane(path) as reader:
                with self.assertRaisesRegex(ValueError, 'UNSAFE_FILE'):
                    reader.get_object(digest)
            self.assertEqual(_fingerprint(root), before)

    def test_bounded_metadata_decoder_rejects_excess_or_trailing_output(self):
        import zlib
        from bilqis_mlx._data_plane.archive import _bounded_decompress

        with self.assertRaises(ValueError):
            _bounded_decompress(zlib.compress(b'x' * 100_000), 1, 1024)
        with self.assertRaises(ValueError):
            _bounded_decompress(zlib.compress(b'x') + b'extra', 1, 1024)
        self.assertEqual(_bounded_decompress(zlib.compress(b'ok'), 2, 1024), b'ok')

    def test_live_writer_arrival_invalidates_proposal_snapshot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve(strict=True) / 'plane.sqlite3'
            DataPlane(path).close()
            writer = None
            try:
                with self.assertRaisesRegex(ValueError, 'QUIESCENCE_REQUIRED'):
                    with open_quiescent_data_plane(path):
                        writer = DataPlane(path)
            finally:
                if writer is not None:
                    writer.close()
