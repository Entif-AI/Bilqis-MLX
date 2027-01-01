"""Mounted projection replay authority controls, with a lexical fixture fallback."""
from dataclasses import replace
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from bilqis_mlx.errors import BilqisError
from bilqis_mlx.semantics.atlas_features.formal import source_qualified_feature_row, source_qualified_feature_rows
from bilqis_mlx.semantics.atlas_features import formal as formal_owner
from bilqis_mlx.semantics.atlas import snapshot as atlas_owner
from bilqis_mlx.semantics import released_frame_schemas as a03_owner
from bilqis_mlx.semantics.atlas_projection import FrozenAtlasSnapshot
from bilqis_mlx.semantics.frame_schema import ConceptRef, _frame_content_digest
from bilqis_mlx.semantics.tests.test_atlas_features import _features


class ProjectionFeatureReplayControls:
    """Reuse the native mounted Factory source fixture, not its assertions."""

    def _formal_requests(self):
        formal = {item.semantic_id for item in self.features.concepts
                  if item.source_status == "ADMITTED_FORMAL_ABI_UNTYPED"}
        result = tuple((concept, binding.role_id, self.real_frame, self.real_scope)
                       for binding in self.real_frame.bindings
                       for concept in ((binding.concept,) if binding.concept is not None else binding.alternatives)
                       if concept.semantic_id in formal)
        self.assertTrue(result)
        return result

    def test_projection_feature_replay_actual_ordered_parity_and_fresh_owner(self):
        formal = self._formal_requests()
        requests = (*formal, formal[0])
        expected = tuple(source_qualified_feature_row(
            self.features, *request, self.selection, invalid=lambda: None) for request in requests)
        forged = object.__new__(FrozenAtlasSnapshot)
        with atlas_owner.reuse_pinned_atlas_snapshot(self.selection, forged), patch.object(
                atlas_owner, "load_fresh_pinned_atlas_snapshot", wraps=atlas_owner.load_fresh_pinned_atlas_snapshot) as fresh, patch.object(
                atlas_owner, "_read_persisted_artifact", wraps=atlas_owner._read_persisted_artifact) as raw, patch.object(
                formal_owner, "_lookup_source_pinned_frame_schema_from_snapshot",
                wraps=formal_owner._lookup_source_pinned_frame_schema_from_snapshot) as a03, patch.object(
                formal_owner, "source_graph_for_adapter", wraps=formal_owner.source_graph_for_adapter) as graphs:
            actual = source_qualified_feature_rows(self.features, iter(requests), self.selection, invalid=lambda: None)
        n = len(formal) + 1
        self.assertEqual(actual, expected)
        self.assertEqual(actual[0], actual[-1])
        self.assertEqual(fresh.call_count, 1)
        self.assertEqual(raw.call_count, 2 * n)
        self.assertEqual(a03.call_count, n)
        self.assertEqual(graphs.call_count, n)

    def test_projection_nonformal_and_empty_do_not_open_a01(self):
        # Use the existing lexical Atlas fixture: the real pinned formal-only
        # release contains no admitted nonformal concept.
        features = _features()
        item = features.concepts[0]
        concept = ConceptRef(item.semantic_id, features.semantic_release, item.abi_index,
                             item.type_ids, "fixture:lexical")
        frame = SimpleNamespace(frame_schema_id="frame:urn:concept:A")
        request = (concept, "left", frame, "fixture:scope")
        self.assertNotEqual(item.source_status, "ADMITTED_FORMAL_ABI_UNTYPED")
        expected = source_qualified_feature_row(features, *request, None, invalid=lambda: None)
        with patch.object(formal_owner, "_qualified_pinned_atlas_replay",
                          side_effect=AssertionError("nonformal replay opened A01")):
            self.assertEqual(source_qualified_feature_rows(features, (request, request), None,
                                                           invalid=lambda: None), (expected, expected))
            self.assertEqual(source_qualified_feature_rows(features, (), None,
                                                           invalid=lambda: None), ())

    def test_projection_actual_atlas_drift_refused_at_each_original_boundary(self):
        request = self._formal_requests()[0]
        original_types = formal_owner._formal_source_types
        original_lookup = formal_owner._lookup_source_pinned_frame_schema_from_snapshot
        for boundary, expected_lookups in (("before_a03", 0), ("next_concept", 1), ("final", 2)):
            with self.subTest(boundary=boundary), TemporaryDirectory() as temporary:
                artifact = Path(temporary) / self.selection.bundle_id
                shutil.copytree(self.selection.path, artifact)
                selection = replace(self.selection, path=str(artifact))
                types, lookups, changed = [], [], []

                def mutate():
                    member = artifact / "atlas.json"
                    member.write_bytes(member.read_bytes() + b" ")
                    changed.append(True)

                def derive(*args, **kwargs):
                    result = original_types(*args, **kwargs)
                    types.append(True)
                    if boundary == "before_a03" and len(types) == 1:
                        mutate()
                    return result

                def lookup(*args, **kwargs):
                    result = original_lookup(*args, **kwargs)
                    lookups.append(True)
                    if (boundary == "next_concept" and len(lookups) == 1
                            or boundary == "final" and len(lookups) == 2):
                        mutate()
                    return result

                with patch.object(formal_owner, "_formal_source_types", side_effect=derive), patch.object(
                        formal_owner, "_lookup_source_pinned_frame_schema_from_snapshot", side_effect=lookup), self.assertRaises(BilqisError):
                    source_qualified_feature_rows(self.features, (request, request), selection, invalid=lambda: None)
                self.assertEqual(changed, [True])
                self.assertEqual(len(lookups), expected_lookups)

    def test_projection_source_type_role_and_a03_identity_checks_remain(self):
        concept, role, frame, scope = request = self._formal_requests()[0]
        revision = frame.frame_schema_revision + 1
        altered_frame = replace(frame, frame_schema_revision=revision,
            content_digest=_frame_content_digest(frame.frame_schema_id, revision,
                                                  frame.schema_role_order, frame.bindings))
        invalid_requests = (
            (replace(concept, source_reference=concept.source_reference + ":forged"), role, frame, scope),
            (replace(concept, type_ids=()), role, frame, scope),
            (concept, "fixture:unknown-role", frame, scope),
            (concept, role, altered_frame, scope),
        )
        for bad in invalid_requests:
            with self.subTest(bad=bad), self.assertRaises(BilqisError):
                source_qualified_feature_rows(self.features, (request, bad), self.selection, invalid=lambda: None)
        with self.assertRaises(BilqisError):
            source_qualified_feature_rows(self.features, (request,), replace(self.selection, source_bundle_id="0" * 64),
                                          invalid=lambda: None)

        original_graph = formal_owner.source_graph_for_adapter
        calls = []
        symbol = concept.source_reference.split(":", 1)[1]

        def graph(adapter):
            path, source = original_graph(adapter)
            calls.append(True)
            if len(calls) == 2:
                source = {**source, "row_contract_sha256": {**source["row_contract_sha256"], symbol: "0" * 64}}
            return path, source
        with patch.object(formal_owner, "source_graph_for_adapter", side_effect=graph), self.assertRaises(BilqisError):
            source_qualified_feature_rows(self.features, (request, request), self.selection, invalid=lambda: None)
        self.assertEqual(len(calls), 2)

        original_pins = a03_owner._source_pins
        pins = []
        family = formal_owner.source_family_for_adapter(concept.source_reference.split(":", 1)[0])

        def registry():
            values = original_pins()
            pins.append(True)
            return values if len(pins) == 1 else tuple(item for item in values if item["family"] != family)
        with patch.object(a03_owner, "_source_pins", side_effect=registry), self.assertRaises(BilqisError):
            source_qualified_feature_rows(self.features, (request, request), self.selection, invalid=lambda: None)
        self.assertEqual(len(pins), 2)
