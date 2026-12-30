"""Verify actual source draws, including each connective's outer truth table."""
from itertools import product
from types import SimpleNamespace

from bilqis_mlx.source_adapters._school.panels import OPS
from bilqis_mlx.runtime.retention.semantic_panel import SIZES, covers, reference_draw


def test_all_foundation_panels_are_complete_and_replayable():
    from bilqis_mlx.paths import LEGACY_SOURCE
    from bilqis_mlx.grade_a_probe import read_sources
    from bilqis_mlx.live_grade_a import draw_predicates
    from bilqis_mlx.live_grade_b import draw_connectives
    from bilqis_mlx.boolean_identification import draw_identification
    from bilqis_mlx.boolean_composite import draw_composite

    root = LEGACY_SOURCE.resolve()
    _, _, graph, _, _ = read_sources(root)
    context = SimpleNamespace(release=SimpleNamespace(release_sha256="7"*64))

    def source(**kw):
        cap = kw["capability"]
        provider = {"B.COMPOSITE": draw_composite, "B.IDBOOLOPS": draw_identification}.get(
            cap, draw_predicates if cap.startswith("A.") else draw_connectives)
        return [dict(row, source_family_id=cap) for row in provider(root, graph, **kw)]

    context.draw_rows = source
    for cap in ("A.IDENTITY", "A.PARENT", "A.MEMBER", "A.LINK", "A.EDGE", "A.MAPS",
                "B.IDBOOLOPS", "B.COMPOSITE", *sorted("B."+op for op in OPS)):
        draw = reference_draw(context, cap, 42, True)
        rows = draw.rows
        assert len(rows) == SIZES.get(cap, 6)
        assert tuple(source(capability=cap, seed=draw.seed, each=len(rows))) == rows
        assert covers(cap, rows)
        if cap in SIZES:
            from bilqis_mlx.runtime.source_batch_authority import draw_bound_rows, plan_reference_delivery
            item = SimpleNamespace(capability_id=cap, provider_id="test",
                                   provider_implementation_sha256="a"*64)
            context.release.execution_plan = SimpleNamespace(capability_map={cap: item})
            context.require_capabilities = lambda _: None
            primary = draw_bound_rows(context, seed=81, capability=cap, each=32)
            panel = draw_bound_rows(context, seed=draw.seed, capability=cap, each=len(rows))
            batch, reason = plan_reference_delivery(context, *primary, *panel)
            assert reason == "reference" and len(batch[0]) == 32
            assert {r["id"] for r in rows} <= {r["id"] for r in batch[0]}
        if cap.startswith("A."):
            assert {(r["universe_size"], r["gold"]) for r in rows} == set(
                product((3, 4), ("TRUE", "FALSE")))
        elif cap[2:] in OPS:
            patterns = set()
            for row in rows:
                record = row["record"]
                patterns.add(tuple(_value(arg, record["assignments"])
                                   for arg in record["expression"]["args"]))
            assert patterns == set(product((True, False), repeat=1 if cap == "B.NOT" else 2))


def _value(node, env):
    if node["kind"] == "literal":
        return node["value"]
    if node["kind"] == "variable":
        return env[node["name"]]
    a, *rest = [_value(child, env) for child in node["args"]]
    if not rest:
        return not a
    b = rest[0]
    return {"AND": a and b, "OR": a or b, "XOR": a != b, "IFF": a == b,
            "IMPLIES": not a or b}[node["operator"]]
