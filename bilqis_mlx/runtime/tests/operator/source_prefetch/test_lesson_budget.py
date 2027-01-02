"""Check real lesson shapes without launching a learner."""
from dataclasses import dataclass

from bilqis_mlx.runtime.bamf_operator.session_parts.lesson_budget import budget_plan, fit_primary


@dataclass(frozen=True)
class Plan:
    target_capability_id: str = "B.COMPOSITE"
    exact_miss: object = None
    prior_capability_ids: tuple = ("A",)
    retention_support_capability_ids: tuple = tuple(range(7))
    enrolled_support: tuple = (("B.COMPOSITE", 8),)
    weakness_records: tuple = tuple(range(133))
    taught_reference: tuple = ()


def test_composite_rotates_before_draw_and_keeps_panel_and_budget():
    rows = tuple({"id": i} for i in range(32))
    plan = Plan(taught_reference=(0, 8, "", rows[-8:]))
    seen = set()
    for step in range(1, 19):
        allocation = budget_plan(plan, rows, step, (), "visit")
        assert allocation == budget_plan(plan, rows, step, (), "visit")
        limited, enrichment, fresh = allocation
        assert len(limited.weakness_records) == 8
        assert limited.retention_support_capability_ids == plan.retention_support_capability_ids
        seen.update(limited.weakness_records)
        extras = 1 + 7 + 1 + len(limited.weakness_records) + len(enrichment) + int(fresh)
        direct = fit_primary(rows, plan, extras)
        assert direct == rows[:6] + rows[-8:]
        assert len(direct) + extras == 32
    assert seen == set(range(133))


def test_small_batches_and_unavailable_supplements_leave_room_for_direct_rows():
    for size in (4, 6, 8, 12, 16, 24, 32, 64):
        rows = tuple({"id": i} for i in range(size))
        plan = Plan(exact_miss={"id": "miss"}, taught_reference=(0, 6, "", rows[-6:]))
        limited, enrichment, fresh = budget_plan(plan, rows, 3, tuple(range(80)), "visit")
        extras = (len(limited.prior_capability_ids) + len(limited.retention_support_capability_ids)
                  + len(limited.weakness_records) + len(enrichment) + int(fresh)
                  + int(bool(limited.exact_miss)) + int(bool(limited.enrolled_support)))
        for actual in (extras, 0, extras // 2):
            direct = fit_primary(rows, plan, actual)
            assert len(direct) + actual == size
            assert direct[-6:] == rows[-6:]


def test_shuffled_composite_lane_bounds_the_delivered_packet(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from bilqis_mlx.runtime.bamf_operator import source_prefetch as lane
    from bilqis_mlx.runtime.bamf_operator.session_parts._candidate import taught_reference
    from bilqis_mlx.runtime.bamf_operator.session_parts.evidence_mode import evidence_mode
    from bilqis_mlx.runtime.bamf_operator.session_parts.rehearsal import RehearsalPlan, RehearsalRows
    from bilqis_mlx.runtime.source_execution import source_content_digest
    from .test_bamf_source_prefetch import _fixture

    selection, context, parent = _fixture("B.COMPOSITE")
    offer = selection.offer
    rows = tuple(dict(offer.rows()[0], id=str(i)) for i in range(32))
    offer.rows = lambda: rows
    offer.source_each = len(rows)
    offer.source_authority.content_sha256 = source_content_digest(rows)
    plan = RehearsalPlan("B.COMPOSITE", "B", (), (), tuple(range(133)),
                         "a" * 64, "b" * 64, "c" * 64, "d" * 64,
                         taught_reference=(0, 8, "", rows[-8:], None))

    def draw(context, plan, ordinal, **kwargs):
        return RehearsalRows(preservation=tuple(
            {"id": f"weak-{i}", "capability": "B.COMPOSITE"} for i in plan.weakness_records))

    monkeypatch.setenv("BILQIS_SHUFFLE_QUESTIONS", "1")
    monkeypatch.delenv("BILQIS_FRESH_PRIMARY_PER_STEP", raising=False)
    monkeypatch.setattr(taught_reference, "reference_primary_batch", lambda c, p, batch: batch)
    monkeypatch.setattr(lane, "materialize_rehearsal_rows", draw)
    from bilqis_mlx.runtime.bamf_operator.session_parts.fresh_support import FreshSupportSpecimen
    monkeypatch.setattr(lane, "materialize_fresh_support", lambda *a, **k: FreshSupportSpecimen(unavailable_reason="none"))
    monkeypatch.setattr(lane.CandidateSourceLane, "_enrichment_rows", lambda *_: ())
    with evidence_mode(strict=False), ThreadPoolExecutor(max_workers=2) as executor:
        source = lane.CandidateSourceLane(
            selection, context, parent, 2, workers=2, executor=executor,
            metrics=lane.SourcePrefetchMetrics(), rehearsal_plan=plan, policy_support_enabled=True)
        first, second = source.lesson(1), source.lesson(2)
    for lesson in (first, second):
        assert len(lesson.delivered) == len({r["id"] for r in lesson.delivered}) == 32
        assert all(r in lesson.direct for r in rows[:6] + rows[-8:])
        assert len(lesson.preservation) == 8
    assert not any(r in second.preservation for r in first.preservation)


def test_verified_overlap_uses_reserved_exact_slot_without_displacing_panel():
    rows = tuple({"id": str(i)} for i in range(32))
    plan = Plan(exact_miss={"id": "miss"}, taught_reference=(0, 6, "", rows[-6:]))
    limited, enrichment, fresh = budget_plan(plan, rows, 3, (), "visit")
    assert limited.exact_miss is plan.exact_miss
    actual = (len(limited.prior_capability_ids) + len(limited.retention_support_capability_ids)
              + len(limited.weakness_records) + len(enrichment) + int(fresh)
              + int(bool(limited.enrolled_support)))
    direct = fit_primary(rows, plan, actual, preserve_row_id="24")
    assert len(direct) + actual == 32
    assert all(row in direct for row in (*rows[:6], rows[24], *rows[-6:]))
    assert len({row["id"] for row in direct}) == len(direct)
    assert fit_primary(rows, plan, actual, preserve_row_id="31") == fit_primary(rows, plan, actual)
    assert fit_primary(rows, plan, actual, preserve_row_id="outside-primary") == fit_primary(rows, plan, actual)
