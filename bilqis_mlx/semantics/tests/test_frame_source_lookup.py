"""Scoped source-index behavior, including capacity and ambiguity."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.semantics.context_eligibility import (
    project_context, source_lookup_active, source_lookup_scope,
)
from bilqis_mlx.semantics._context_eligibility.lookup import projection_indices
from bilqis_mlx.semantics.tests.test_context_eligibility import _case


def test_indexed_projection_matches_approved_readout():
    projection = project_context(*_case(count=3))
    with source_lookup_scope():
        assert source_lookup_active()
        for envelope in projection.envelopes:
            assert projection.find_envelope(envelope.frame_handle) is envelope
            assert projection.frame(envelope.frame_handle) is envelope.frame
            assert projection.find_unique_occurrence(envelope.frame.occurrence_id) is envelope
        assert projection.find_envelope("absent") is None
        assert projection.find_unique_occurrence("absent") is None
        assert projection.find_envelope([]) is None
        assert projection_indices(projection) is projection_indices(projection)
    assert not source_lookup_active()
    assert projection_indices(projection) is None


def test_ambiguous_occurrence_and_capacity_fallback():
    def envelope(handle, occurrence):
        return SimpleNamespace(frame_handle=handle,
                               frame=SimpleNamespace(occurrence_id=occurrence))
    a, b = envelope("a", "duplicate"), envelope("b", "duplicate")
    projection = SimpleNamespace(envelopes=(a, b))
    other = project_context(*_case(count=2))
    with patch("bilqis_mlx.semantics._context_eligibility.lookup._MAX_ENVELOPES", 2):
        with pytest.raises(RuntimeError), source_lookup_scope():
            by_handle, by_occurrence = projection_indices(projection)
            assert by_handle == {"a": a, "b": b}
            assert by_occurrence == {"duplicate": None}
            assert projection_indices(other) is None
            assert other.find_envelope(other.envelopes[0].frame_handle) is other.envelopes[0]
            assert other.find_unique_occurrence(other.envelopes[0].frame.occurrence_id) is other.envelopes[0]
            raise RuntimeError("test cleanup")
    assert not source_lookup_active()
    assert projection_indices(projection) is None
