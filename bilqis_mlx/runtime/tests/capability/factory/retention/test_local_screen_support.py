"""Promotion rotates only inherited instruction and measures each parent once."""
from types import SimpleNamespace as NS

from bilqis_mlx.runtime import active_generated_grade, grade_certification_custody
from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
from bilqis_mlx.runtime.retention import local_screen_support as screen


def test_promotion_replaces_only_carried_panel(monkeypatch, tmp_path):
    monkeypatch.setenv("BILQIS_TAUGHT_REFERENCE_PANEL", "1")
    cache = NS(run_id="student", accepted_manifest_sha256="a"*64,
               _instruction_panel={}, _retention_source_rows={"old": ()})
    release = NS(release_sha256="b"*64, semantic_catalog_sha256="c"*64)
    frontier = NS(_source_context=NS(release=release), active_grade_activation_sha256="d"*64)
    active = NS(activation_sha256="d"*64, member_capability_ids=("A.LINK", "B.OR"),
                definition=NS(predecessor_certification_sha256="e"*64))
    monkeypatch.setattr(active_generated_grade, "read_active_generated_grade", lambda *a, **k: active)
    monkeypatch.setattr(grade_certification_custody, "load_certification_receipt",
                        lambda *a: NS(scores=(NS(obligation_key="A.LINK"),)))
    calls = []

    def measure(context, parent, cache, state):
        calls.append(state["members"])
        return dict(scores=(("A.LINK", 3, 6),), digest="f"*64)

    monkeypatch.setattr(screen, "_measure_promotion", measure)

    def seeds():
        return tuple(screen._local_retention_seed(cache, release, cap)
                     for cap in active.member_capability_ids)

    original = seeds()
    with evidence_mode(strict=False):
        for _ in range(2):
            screen.promotion_scores(tmp_path, None, cache, frontier)
        assert calls == [("A.LINK",)]
        assert not cache._retention_source_rows
        rotated = seeds()
        assert rotated[0] != original[0] and rotated[1] == original[1]
        coverage = NS(epoch_sha256="1"*64)
        assert screen.promoted_coverage(cache, coverage, "A.LINK", "A").measured_denominator == 1
        assert screen.promoted_coverage(cache, coverage, "B.OR", "B") is coverage
        cache.accepted_manifest_sha256 = "2"*64
        screen.promotion_scores(tmp_path, None, cache, frontier)
        assert len(calls) == 2 and seeds() == rotated
