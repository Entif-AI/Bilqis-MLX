"""Issue #1773: exact genesis payload and event/trust scope."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import os

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.runtime.bamf_operator.locking import bamf_operator_lock
from bilqis_mlx.runtime.tests.custody.bamf_bundle.authority.accepted_authority.clone_fixture import CloneFixture
from bilqis_mlx.runtime.bamf_bundle.publication.clone.payload import capture_genesis_clone_payload
from bilqis_mlx.runtime.bamf_bundle.publication.clone.genesis_scope import qualify_genesis_clone_source_scope


class ClonePayloadTests(CloneFixture, TestCase):
    def test_genesis_payload_selects_exact_detached_objects_and_native_artifacts(self):
        args = {"expected_manifest_sha256": self.pointer["manifest_sha256"],
                "expected_checkpoint_sha256": self.tip.digest, "source_plane": self.plane,
                "max_payload_bytes": 2_000_000}
        with bamf_operator_lock(self.run) as custody:
            census = capture_genesis_clone_payload(self.run, operator_custody=custody, **args)
            entries = {(item.role, item.identifier): item for item in census.dependencies}
            self.assertEqual(census.authority.tip, self.tip)
            self.assertIn(("data-node", self.tip.manifest_sha256), entries)
            self.assertNotIn(("data-node", self.other_pointer["manifest_sha256"]), entries)
            self.assertIn(("b13-checkpoint", self.tip.digest), entries)
            self.assertIn(("b13-genesis-trust", self.tip.genesis_trust_sha256), entries)
            self.assertIn(("run-file", f"factory-releases/{self.tip.factory_release_sha256}.json"), entries)
            self.assertIn(("run-file", f"bamf-feature-artifacts/{self.tip.feature_artifact_sha256}/manifest.json"), entries)
            self.assertEqual(sum(item.role == "data-file-object" for item in census.dependencies), 1)
            exact = {**args, "max_payload_bytes": census.payload_bytes}
            self.assertEqual(capture_genesis_clone_payload(self.run, operator_custody=custody, **exact), census)
            with self.assertRaises(BilqisError) as refused:
                capture_genesis_clone_payload(self.run, operator_custody=custody,
                                              **{**args, "max_payload_bytes": census.payload_bytes-1})
            self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_BUDGET_EXCEEDED")


    def test_unowned_tensor_refused_before_native_inspection_reads_it(self):
        import json
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import census as owner
        manifest = self.run / self.pointer["bundle"] / "manifest.json"
        digest = json.loads(manifest.read_bytes())["tensors"]["object_sha256"]
        link = self.root / "unowned-link.safetensors"
        os.link(self.plane.file_object_destination(digest), link)
        with bamf_operator_lock(self.run) as custody, patch.object(
                owner, "inspect_accepted_generation", side_effect=AssertionError("must not read unowned tensor")):
            with self.assertRaises(BilqisError) as refused:
                self.capture(custody)
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_DETACHED_TENSOR_REQUIRED")


    def test_feature_nested_mount_refused_before_native_read(self):
        from bilqis_mlx.runtime.bamf_bundle.publication.clone import payload as owner
        artifact = self.run / "bamf-feature-artifacts" / self.tip.feature_artifact_sha256
        original = Path.is_mount

        def is_mount(path):
            return path == artifact or original(path)

        with bamf_operator_lock(self.run) as custody, patch.object(Path, "is_mount", autospec=True,
                side_effect=is_mount), patch.object(owner, "load_checkpoint_feature_manifest",
                side_effect=AssertionError("must not read mounted feature")):
            with self.assertRaises(BilqisError) as refused:
                capture_genesis_clone_payload(
                    self.run, operator_custody=custody, source_plane=self.plane,
                    expected_manifest_sha256=self.tip.manifest_sha256,
                    expected_checkpoint_sha256=self.tip.digest, max_payload_bytes=2_000_000)
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_PATH_INVALID")


    def test_genesis_scope_proves_only_exact_outbox_and_same_host_trust(self):
        args = {"source_plane": self.plane, "expected_manifest_sha256": self.tip.manifest_sha256,
                "expected_checkpoint_sha256": self.tip.digest, "max_payload_bytes": 2_000_000}
        with bamf_operator_lock(self.run) as custody:
            scope = qualify_genesis_clone_source_scope(self.run, operator_custody=custody, **args)
            self.assertEqual(scope.source_registry_sha256, self.tip.source_authority_registry_sha256)
            self.assertEqual(scope.events.identifier, "events.jsonl")
            self.assertEqual(scope.payload_bytes, scope.payload.payload_bytes + scope.events.bytes)
            ledger = self.run / "events.jsonl"
            original = ledger.read_bytes()
            for changed in (original + b'{"event":"EXTRA_TERMINAL_ATTEMPT"}\n',
                            original.replace(b'"optimizer_step":0', b'"optimizer_step":false'),
                            original.replace(b'"event":', b'"event":"OTHER","event":', 1)):
                self.assertNotEqual(changed, original)
                ledger.write_bytes(changed)
                with self.assertRaises(BilqisError) as refused:
                    qualify_genesis_clone_source_scope(self.run, operator_custody=custody, **args)
                self.assertEqual(refused.exception.context["reason"],
                                 "BAMF_CLONE_GENESIS_ADDITIONAL_RUN_HISTORY_UNSUPPORTED")


    def test_feature_artifact_escape_refused(self):
        path = self.run / "bamf-feature-artifacts"
        path.rename(self.root / "outside-feature-artifacts")
        path.symlink_to(self.root / "outside-feature-artifacts", target_is_directory=True)
        with bamf_operator_lock(self.run) as custody, self.assertRaises(BilqisError) as refused:
            capture_genesis_clone_payload(
                self.run, operator_custody=custody, source_plane=self.plane,
                expected_manifest_sha256=self.tip.manifest_sha256,
                expected_checkpoint_sha256=self.tip.digest, max_payload_bytes=2_000_000)
        self.assertEqual(refused.exception.context["reason"], "BAMF_CLONE_PAYLOAD_PATH_INVALID")
