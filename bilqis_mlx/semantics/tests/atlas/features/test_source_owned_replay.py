"""Native A01/A03/A06 source replay over the actual registered Atlas."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import shutil

from bilqis_mlx.bootstrap_assets import (
    ATLAS_BUNDLE_ID, ATLAS_RELEASE_SHA256, ATLAS_ROOT, ATLAS_SOURCE_BUNDLE_ID,
)
from bilqis_mlx.errors import BilqisError
from bilqis_mlx.semantics.atlas import snapshot as snapshot_owner
from bilqis_mlx.semantics.atlas import feature_io_pins as a06
from bilqis_mlx.semantics.atlas_features import FeatureSchema, build_feature_manifest
from bilqis_mlx.semantics.atlas_projection import FrozenAtlasSnapshot
from bilqis_mlx.semantics import released_frame_schemas as a03
from bilqis_mlx.semantics.frame_adapters import (
    BOOLEAN_CONNECTIVE_ADAPTER, FINITE_NUMERIC_ADAPTER, MICRO_PREDICATE_ADAPTER,
)


def _selection(root=ATLAS_ROOT):
    return snapshot_owner.AtlasArtifactSelection(
        str(root / ATLAS_BUNDLE_ID), ATLAS_BUNDLE_ID,
        ATLAS_RELEASE_SHA256, ATLAS_SOURCE_BUNDLE_ID)


def _independent_cold_schema(selection):
    adapters = (
        ("boolean", BOOLEAN_CONNECTIVE_ADAPTER),
        ("micro", MICRO_PREDICATE_ADAPTER),
        ("numeric", FINITE_NUMERIC_ADAPTER),
    )
    roles, schemas, bindings = set(), [], []
    for family, adapter in adapters:
        manifest = a03._load_pinned_released_frame_schemas(family, selection).manifest
        for body in manifest.bodies:
            schema = body.parse()
            roles.update(role.role_id for role in schema.roles)
            schemas.append(schema.schema_id)
            bindings.append((schema.schema_id, adapter))
    return FeatureSchema(tuple(sorted(roles)), tuple(sorted(schemas)),
                         source_bindings=tuple(sorted(bindings)))


class SourceOwnedReplayTests(TestCase):
    def test_real_registered_schema_reuses_one_fresh_native_materialization(self):
        selection = _selection()
        expected_snapshot = snapshot_owner.load_fresh_pinned_atlas_snapshot(selection)
        expected_schema = _independent_cold_schema(selection)
        expected_feature = build_feature_manifest(expected_snapshot, expected_schema)
        with patch.object(snapshot_owner, "load_fresh_pinned_atlas_snapshot",
                          wraps=snapshot_owner.load_fresh_pinned_atlas_snapshot) as fresh, patch.object(
                snapshot_owner, "_read_persisted_artifact", wraps=snapshot_owner._read_persisted_artifact) as raw, patch.object(
                a03, "_load_pinned_released_frame_schemas_from_snapshot",
                wraps=a03._load_pinned_released_frame_schemas_from_snapshot) as families:
            snapshot, schema = a06._source_owned_feature_schema(selection)
        self.assertEqual(snapshot, expected_snapshot)
        self.assertEqual(schema, expected_schema)
        self.assertEqual(build_feature_manifest(snapshot, schema), expected_feature)
        self.assertEqual(fresh.call_count, 1)
        self.assertEqual(raw.call_count, 4)
        self.assertEqual([call.args[0] for call in families.call_args_list],
                         ["boolean", "micro", "numeric"])
        self.assertTrue(all(call.args[2] is snapshot for call in families.call_args_list))

    def test_caller_context_snapshot_does_not_mint_a06(self):
        selection = _selection()
        forged = object.__new__(FrozenAtlasSnapshot)
        with snapshot_owner.reuse_pinned_atlas_snapshot(selection, forged):
            snapshot, schema = a06._source_owned_feature_schema(selection)
        self.assertIsNot(snapshot, forged)
        self.assertEqual(snapshot.bundle_id, selection.bundle_id)
        self.assertEqual(build_feature_manifest(snapshot, schema).digest,
                         "6ccdc67f2f5248493568c37941b55ec0cc6ab138f8a398ec5b800632733ae597")

    def test_unregistered_selection_still_refused(self):
        with self.assertRaises(BilqisError) as caught:
            a06._source_owned_feature_schema(replace(_selection(), release_sha256="0" * 64))
        self.assertEqual(caught.exception.context["reason"], "ATLAS_SOURCE_PIN_NOT_REGISTERED")

    def test_missing_registered_artifact_preserves_native_path_refusal(self):
        with TemporaryDirectory() as directory, self.assertRaises(BilqisError) as caught:
            a06._source_owned_feature_schema(_selection(Path(directory)))
        self.assertEqual(caught.exception.context["reason"], "ATLAS_SNAPSHOT_BUNDLE_PATH_INVALID")

    def _mutate_during_family_replay(self, change, *, after=1):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            artifact = root / ATLAS_BUNDLE_ID
            shutil.copytree(ATLAS_ROOT / ATLAS_BUNDLE_ID, artifact)
            original = a03._load_pinned_released_frame_schemas_from_snapshot
            seen, mutated = [], []

            def family(*args):
                result = original(*args)
                seen.append(args[0])
                if len(seen) == after:
                    change(artifact)
                    mutated.append(True)
                return result

            with patch.object(a03, "_load_pinned_released_frame_schemas_from_snapshot", side_effect=family):
                with self.assertRaises(BilqisError):
                    a06._source_owned_feature_schema(_selection(root))
            self.assertEqual(seen, ["boolean", "micro", "numeric"][:after])
            self.assertEqual(mutated, [True])

    def test_changed_bytes_same_size_restored_mtime_refused_before_next_family(self):
        def change(artifact):
            path = artifact / "atlas.json"
            before = path.stat()
            with path.open("r+b") as stream:
                first = stream.read(1)
                stream.seek(0)
                stream.write(bytes((first[0] ^ 1,)))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(path.stat().st_size, before.st_size)
            self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
        self._mutate_during_family_replay(change)

    def test_same_byte_replacement_and_member_alias_refused(self):
        def replacement(artifact):
            path = artifact / "atlas.json"
            temporary = artifact / ".replacement"
            temporary.write_bytes(path.read_bytes())
            os.replace(temporary, path)

        def alias(artifact):
            path = artifact / "atlas.json"
            path.unlink()
            path.symlink_to(ATLAS_ROOT / ATLAS_BUNDLE_ID / "atlas.json")
        for change in (replacement, alias, lambda artifact: (artifact / "held.jsonl").unlink()):
            with self.subTest(change=change):
                self._mutate_during_family_replay(change)

    def test_final_boundary_refuses_new_member_after_last_family(self):
        self._mutate_during_family_replay(lambda artifact: (artifact / "unexpected").write_bytes(b"x"), after=3)

    def test_full_raw_member_hash_not_replaced_by_file_stat(self):
        selection = _selection()
        original_read = Path.read_bytes
        original_family = a03._load_pinned_released_frame_schemas_from_snapshot
        seen, changed = [], []
        target = Path(selection.path) / "atlas.json"

        def family(*args):
            result = original_family(*args)
            seen.append(args[0])
            return result

        def read(path):
            raw = original_read(path)
            if path == target and seen == ["boolean"]:
                changed.append(True)
                return bytes((raw[0] ^ 1,)) + raw[1:]
            return raw

        with patch.object(a03, "_load_pinned_released_frame_schemas_from_snapshot", side_effect=family), patch.object(
                Path, "read_bytes", read), self.assertRaises(BilqisError):
            a06._source_owned_feature_schema(selection)
        self.assertEqual(seen, ["boolean"])
        self.assertEqual(changed, [True])

    def test_a01_repository_pin_rechecked_before_next_family(self):
        from bilqis_mlx.semantics.atlas import snapshot_contracts
        selection = _selection()
        registry = Path(snapshot_contracts.__file__).resolve().parents[1] / "atlas_source_pins_v1.json"
        original_read = Path.read_bytes
        original_family = a03._load_pinned_released_frame_schemas_from_snapshot
        seen, changed = [], []

        def family(*args):
            result = original_family(*args)
            seen.append(args[0])
            return result

        def read(path):
            raw = original_read(path)
            if path == registry and seen == ["boolean"]:
                changed.append(True)
                return raw + b" "
            return raw

        with patch.object(a03, "_load_pinned_released_frame_schemas_from_snapshot", side_effect=family), patch.object(
                Path, "read_bytes", read), self.assertRaises(BilqisError) as caught:
            a06._source_owned_feature_schema(selection)
        self.assertEqual(seen, ["boolean"])
        self.assertEqual(changed, [True])
        self.assertEqual(caught.exception.context["reason"], "ATLAS_SOURCE_PIN_REGISTRY_INVALID")

    def test_each_a03_registry_and_manifest_is_still_authenticated(self):
        selection = _selection()
        original_pins = a03._source_pins
        calls = []

        def pins():
            entries = original_pins()
            calls.append(True)
            return entries if len(calls) == 1 else tuple(entry for entry in entries if entry["family"] != "micro")

        with patch.object(a03, "_source_pins", side_effect=pins), self.assertRaises(BilqisError):
            a06._source_owned_feature_schema(selection)
        self.assertEqual(len(calls), 2)

        micro = next(entry for entry in original_pins()
                     if entry["family"] == "micro" and entry["atlas_bundle_id"] == selection.bundle_id)
        manifest = Path(a03.__file__).parent / "frame_schema_releases" / ("frame-schemas-" + micro["schema_manifest_sha256"] + ".json")
        original_read = Path.read_bytes
        changed = []

        def read(path):
            raw = original_read(path)
            if path == manifest:
                changed.append(True)
                return raw + b" "
            return raw
        with patch.object(Path, "read_bytes", read), self.assertRaises(BilqisError):
            a06._source_owned_feature_schema(selection)
        self.assertEqual(changed, [True])
