"""Ordinary replay is an exact, isolated, append-only projection."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.outcomes import replay
from bilqis_mlx.runtime.outcomes.replay_cache import _snapshot
from bilqis_mlx.runtime.outcomes.replay_fold import PORTABLE_TEACHER_AUTHORITY
from bilqis_mlx.runtime.priority_rejection_projection import RejectionProjection


def test_incremental_replay_reuses_only_unchanged_authenticated_prefix(tmp_path):
    _snapshot.cache_clear()
    cache = SimpleNamespace(generation=7, accepted_manifest_sha256="a" * 64)
    base = {"credit": []}
    projection = RejectionProjection()
    calls = []

    def append(receipt, *, portable=True):
        projection.rows.append(("A.EDGE", receipt, "REJECT", receipt))
        projection.evidence_rows.append({PORTABLE_TEACHER_AUTHORITY: portable})

    def fold(_run, _cache, teacher, tail, _override):
        receipts = [row[3] for row in tail]
        calls.append(receipts)
        return {"credit": [*teacher["credit"], *receipts]}

    def project(*, strict=False):
        with evidence_mode(strict=strict):
            return replay.replay_rejected_outcomes(tmp_path, None, cache, base)

    with patch.object(replay, "current_rejection_outcomes", side_effect=lambda *args: projection.outcomes_view()), \
            patch("bilqis_mlx.runtime.outcomes.replay_fold.fold_rejections", side_effect=fold):
        append("one")
        append("two")
        assert project() == {"credit": ["one", "two"]}
        append("three")
        warm = project()
        assert warm == {"credit": ["one", "two", "three"]}
        assert calls[-1] == ["three"]
        warm["credit"].append("caller mutation")
        assert project() == {"credit": ["one", "two", "three"]}
        assert calls[-1] == ["three"]  # unchanged cursor does not invoke the fold
        assert project(strict=True) == {"credit": ["one", "two", "three"]}
        assert calls[-1] == ["one", "two", "three"]
        old_view = projection.outcomes_view()
        projection._reset()
        append("one")
        append("two")
        assert [row[3] for row in old_view] == ["one", "two", "three"]
        assert project() == {"credit": ["one", "two"]}
        assert calls[-1] == ["one", "two"]
        projection._reset()
        append("two")
        append("replacement")
        assert project() == {"credit": ["two", "replacement"]}
        assert calls[-1] == ["two", "replacement"]
        cache.generation += 1
        assert project() == {"credit": ["two", "replacement"]}
        assert calls[-1] == ["two", "replacement"]
        base["credit"].append("new base")
        assert project() == {"credit": ["new base", "two", "replacement"]}
        assert calls[-1] == ["two", "replacement"]
        append("legacy", portable=False)
        assert project() == {"credit": ["new base", "two", "replacement", "legacy"]}
        assert calls[-1] == ["two", "replacement", "legacy"]
    assert base == {"credit": ["new base"]}
    _snapshot.cache_clear()


@pytest.mark.parametrize("count", (64, 128, 256))
def test_cursor_reads_only_new_rows_and_never_retains_a_receipt_copy(tmp_path, count):
    from bilqis_mlx.runtime.outcomes.replay_cache import replay_ordinary

    class CountedRows(list):
        reads = 0

        def __getitem__(self, index):
            value = super().__getitem__(index)
            self.reads += len(value) if isinstance(index, slice) else 1
            return value

        def __iter__(self):
            for row in super().__iter__():
                self.reads += 1
                yield row

    _snapshot.cache_clear()
    projection = RejectionProjection(rows=CountedRows(), evidence_rows=CountedRows())
    cache = SimpleNamespace(generation=7, accepted_manifest_sha256="a" * 64)

    def fold(teacher, rows):
        return {"count": teacher["count"] + len(rows)}

    for i in range(1, count + 1):
        projection.rows.append(("A.EDGE", str(i), "REJECT", str(i)))
        projection.evidence_rows.append({PORTABLE_TEACHER_AUTHORITY: True})
        view = projection.outcomes_view()
        assert replay_ordinary(tmp_path, cache, {"count": 0}, view, fold) == {"count": i}
        assert replay_ordinary(tmp_path, cache, {"count": 0}, view, fold) == {"count": i}

    # One row and its evidence fetched per append, including unchanged refreshes.
    assert len(projection.rows) == count
    assert projection.rows.reads == projection.evidence_rows.reads == count
    # Unowned sequences never inherit authority from an authenticated cursor.
    assert replay_ordinary(tmp_path, cache, {"count": 0}, tuple(view)[:3], fold) == {"count": 3}
    for generation in range(8, 16):
        cache.generation = generation
        assert replay_ordinary(tmp_path, cache, {"count": 0}, view, fold) == {"count": count}
    assert _snapshot.cache_info().currsize <= 4
    _snapshot.cache_clear()
