"""Fixture-only B13 protected checkpoint-chain transfer into a private plane."""
import os
from pathlib import Path
import tempfile
import threading
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.data_plane import DataPlane
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.staging import _PrivateStageCustody, _STAGE_ISSUER
from bilqis_mlx.runtime.bamf_bundle.publication.genesis_trust import read_clone_genesis_trust
from bilqis_mlx.runtime.bamf_bundle.publication.clone.destination.authority import stage_current_checkpoint_chain_authority
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import next_accepted_step
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance


class _FixtureChildCASFailure(RuntimeError):
    """Synthetic fault in the second native protected-tip CAS."""


class ProtectedCheckpointChainStageTests(CloneFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.genesis = self.tip
        parent = load_bamf_generation(self.run / "bamf-state.json")
        retained = next_accepted_step(parent.retained_state, parent.extents)
        child = derive_successor_bundle(
            parent, retained, parent_manifest_sha256=self.pointer["manifest_sha256"],
            delivery_events=({"event": "FIXTURE_ACCEPTED"},))
        self.pointer = publish_bamf_generation(
            self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
            reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")
        self.other_tip = read_protected_accepted_authority_tip("unrelated")

    def _private_stage(self, *, checkpoint=None):
        # Match the actual private staging mint in _finish_private_stage; only
        # this test synthesizes the token, with a genuinely new private plane.
        root = Path(tempfile.mkdtemp(prefix=".bamf-clone-private-", dir=self.root))
        detail = root.stat()
        destination = DataPlane(root / "data-plane.sqlite3")
        self.addCleanup(destination.close)
        custody = _PrivateStageCustody(
            root, destination, (detail.st_dev, detail.st_ino), self.run, self.plane,
            (checkpoint or self.tip).digest, os.getpid(), threading.get_ident(),
            _STAGE_ISSUER, [True], [False])
        return root, destination, custody

    def _transfer(self, owner, destination, token, *, checkpoint=None, limit=4):
        stage_current_checkpoint_chain_authority(
            self.run, checkpoint or self.tip, operator_custody=owner,
            source_plane=self.plane, destination_plane=destination,
            destination_custody=token, max_checkpoints=limit)

    def _assert_empty(self, destination):
        self.assertIsNone(destination._accepted_authority_tip("donor"))
        self.assertIsNone(destination._accepted_authority_checkpoint(self.genesis.digest))
        self.assertIsNone(destination._accepted_authority_checkpoint(self.tip.digest))
        self.assertIsNone(destination._db.execute(
            "SELECT 1 FROM bamf_genesis_trust LIMIT 1").fetchone())

    def test_exact_current_genesis_rooted_native_chain_no_unrelated_row_or_pointer(self):
        root, destination, token = self._private_stage()
        original = (self.run / "bamf-state.json").read_bytes()
        raw_trust = read_clone_genesis_trust(self.genesis)
        with bamf_operator_lock(self.run) as owner:
            self._transfer(owner, destination, token)
        self.assertEqual(token.consumed, [True])
        self.assertEqual(destination._accepted_authority_tip("donor"),
                         (self.tip.digest, self.tip.generation))
        for item in (self.genesis, self.tip):
            self.assertEqual(destination._accepted_authority_checkpoint(item.digest),
                (item.run_id, item.generation, item.manifest_sha256,
                 item.parent_checkpoint_sha256, item.payload))
        self.assertIsNone(destination._accepted_authority_tip("unrelated"))
        self.assertIsNone(destination._accepted_authority_checkpoint(self.other_tip.digest))
        self.assertEqual(destination._db.execute(
            "SELECT run_id,generation,manifest_sha256,payload_sha256,payload "
            "FROM bamf_genesis_trust").fetchall(),
            [("donor", 0, self.genesis.manifest_sha256, self.genesis.genesis_trust_sha256, raw_trust)])
        self.assertFalse((root / "run" / "bamf-state.json").exists())
        self.assertEqual((self.run / "bamf-state.json").read_bytes(), original)
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)
        self.assertEqual(read_protected_accepted_authority_tip("unrelated"), self.other_tip)

    def test_stale_or_wrong_current_tip_never_consumes_private_authority(self):
        for checkpoint in (self.genesis, self.other_tip):
            _root, destination, token = self._private_stage(checkpoint=checkpoint)
            with bamf_operator_lock(self.run) as owner, self.assertRaises(BilqisError):
                self._transfer(owner, destination, token, checkpoint=checkpoint)
            self._assert_empty(destination)
            self.assertEqual(token.consumed, [False])

    def test_wrong_expired_operator_and_wrong_stage_binding_are_refused(self):
        _root, destination, token = self._private_stage(checkpoint=self.genesis)
        with bamf_operator_lock(self.other) as wrong, self.assertRaises(BilqisError):
            self._transfer(wrong, destination, token)
        with bamf_operator_lock(self.run) as expired:
            pass
        with self.assertRaises(BilqisError):
            self._transfer(expired, destination, token)
        with bamf_operator_lock(self.run) as owner:
            with self.assertRaises(BilqisError):
                self._transfer(owner, destination, token)
            with self.assertRaises(BilqisError):
                self._transfer(owner, destination, None)
        self.assertEqual(token.consumed, [False])
        self._assert_empty(destination)

    def test_reuse_and_mismatched_destination_are_refused(self):
        _root, first, token = self._private_stage()
        _root, unrelated, _other_token = self._private_stage()
        with bamf_operator_lock(self.run) as owner:
            with self.assertRaises(BilqisError):
                self._transfer(owner, unrelated, token)
            self._assert_empty(unrelated)
            self._transfer(owner, first, token)
            with self.assertRaises(BilqisError):
                self._transfer(owner, first, token)
        self.assertEqual(first._accepted_authority_tip("donor"), (self.tip.digest, 1))

    def test_second_checkpoint_failure_rolls_back_whole_protected_chain(self):
        _root, destination, token = self._private_stage()
        real_cas = destination._compare_and_swap_accepted_authority_tip
        def fail_child(run_id, expected, new):
            if new == self.tip.digest:
                raise _FixtureChildCASFailure()
            return real_cas(run_id, expected, new)
        with bamf_operator_lock(self.run) as owner, patch.object(
                destination, "_compare_and_swap_accepted_authority_tip", side_effect=fail_child):
            with self.assertRaises(_FixtureChildCASFailure):
                self._transfer(owner, destination, token)
        self._assert_empty(destination)
        self.assertEqual(token.consumed, [True])
        self.assertEqual(read_protected_accepted_authority_tip("donor"), self.tip)

    def test_checkpoint_bound_limit_enforced_before_destination_transfer(self):
        _root, destination, token = self._private_stage()
        with bamf_operator_lock(self.run) as owner, self.assertRaises(BilqisError):
            self._transfer(owner, destination, token, limit=1)
        self._assert_empty(destination)
        self.assertEqual(token.consumed, [False])
