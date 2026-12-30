"""Owner-published synthetic historical feature/Factory clone selection."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_bundle import load_bamf_generation, publish_bamf_generation
from bilqis_mlx.runtime.bamf_bundle.admission import derive_successor_bundle
from bilqis_mlx.runtime.bamf_bundle.feature.historical_acceptance import iter_historical_bamf_history
from bilqis_mlx.runtime.bamf_bundle.publication.accepted_authority_checkpoint import read_protected_accepted_authority_tip
from bilqis_mlx.runtime.bamf_bundle.publication.clone.historical_feature_factory import select_historical_feature_factory
from bilqis_mlx.runtime.bamf_bundle.publication.clone.payload import _Payload
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.tests.custody.bamf_bundle.helpers import next_accepted_step
from bilqis_mlx.runtime.tests.custody.bamf_bundle.publication.publication_helpers import acceptance


class HistoricalFeatureFactoryTests(CloneFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.first = self.tip
        parent = load_bamf_generation(self.run / "bamf-state.json")
        retained = next_accepted_step(parent.retained_state, parent.extents)
        child = derive_successor_bundle(
            parent, retained, parent_manifest_sha256=self.pointer["manifest_sha256"],
            delivery_events=({"event": "FIXTURE_ACCEPTED"},))
        self.pointer = publish_bamf_generation(
            self.run, child, acceptance=acceptance(child, parent=parent.retained_state),
            reserve_gib=0.)
        self.tip = read_protected_accepted_authority_tip("donor")

    def _bundles(self):
        return {bundle.generation: bundle for _, _, bundle, _ in iter_historical_bamf_history(
            self.run, manifest_sha256=self.tip.manifest_sha256,
            acceptance_sha256=self.tip.acceptance_sha256, run_id="donor", generation=1)}

    def _select(self, payload, checkpoint, bundle):
        select_historical_feature_factory(payload, self.run, checkpoint, bundle)

    def test_current_and_historical_commitments_select_exact_shared_artifact_and_birth_release(self):
        roots = ("bamf-feature-commitments", "bamf-feature-artifacts", "factory-releases")
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns)
                  for name in roots for p in (self.run / name).rglob("*.json")}
        with bamf_operator_lock(self.run):
            bundles = self._bundles()
            payload = _Payload(10_000_000)
            self._select(payload, self.tip, bundles[1])
            self._select(payload, self.first, bundles[0])
        self.assertEqual(self.tip.feature_artifact_sha256, self.first.feature_artifact_sha256)
        artifact = f"bamf-feature-artifacts/{self.tip.feature_artifact_sha256}"
        expected = {
            f"bamf-feature-commitments/{cp.manifest_sha256}.json"
            for cp in (self.first, self.tip)
        } | {f"{artifact}/manifest.json", f"{artifact}/features.json",
             f"factory-releases/{self.tip.factory_release_sha256}.json"}
        self.assertEqual(set(payload.entries), {("run-file", p) for p in expected})
        self.assertEqual(payload.used, sum((self.run / p).stat().st_size for p in expected))
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in before})

    def test_unrelated_or_mismatched_historical_bundle_fails(self):
        with bamf_operator_lock(self.run):
            bundles = self._bundles()
            with self.assertRaises(BilqisError):
                self._select(_Payload(10_000_000), self.tip, bundles[0])
            mismatched = replace(bundles[1], manifest={**bundles[1].manifest, "generation": 0})
            with self.assertRaises(BilqisError):
                self._select(_Payload(10_000_000), self.tip, mismatched)

    def test_missing_ancestor_commitment_does_not_recreate_or_read_elsewhere(self):
        path = self.run / "bamf-feature-commitments" / f"{self.first.manifest_sha256}.json"
        with bamf_operator_lock(self.run):
            bundle = self._bundles()[1]
            path.unlink()
            with self.assertRaises(BilqisError):
                self._select(_Payload(10_000_000), self.tip, bundle)
        self.assertFalse(path.exists())

    def test_symlink_artifact_ancestor_refused_before_feature_reader(self):
        root = self.run / "bamf-feature-artifacts"
        with bamf_operator_lock(self.run):
            bundle = self._bundles()[1]
            outside = self.root / "outside-artifact"
            root.rename(outside)
            root.symlink_to(outside, target_is_directory=True)
            with patch("bilqis_mlx.runtime.bamf_bundle.publication.clone.historical_feature_factory.load_checkpoint_feature_manifest") as read:
                with self.assertRaises(BilqisError):
                    self._select(_Payload(10_000_000), self.tip, bundle)
                read.assert_not_called()

    def test_tampered_feature_and_release_refused(self):
        artifact = self.run / "bamf-feature-artifacts" / self.tip.feature_artifact_sha256 / "features.json"
        release = self.run / "factory-releases" / f"{self.tip.factory_release_sha256}.json"
        with bamf_operator_lock(self.run):
            bundle = self._bundles()[1]
            original = artifact.read_bytes()
            artifact.write_bytes(original + b" ")
            with self.assertRaises(BilqisError):
                self._select(_Payload(10_000_000), self.tip, bundle)
            artifact.write_bytes(original)
            release.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                self._select(_Payload(10_000_000), self.tip, bundle)
