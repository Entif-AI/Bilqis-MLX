"""Ordinary Boolean augmentation changes neural inputs only."""
def test_real_boolean_presentations_are_equivalent():
    from bilqis_mlx.paths import LEGACY_SOURCE
    from bilqis_mlx.grade_a_probe import read_sources
    from bilqis_mlx.live_grade_b import draw_connectives
    from bilqis_mlx.boolean_composite import draw_composite
    from bilqis_mlx.source_adapters._school.boolean import check_connective, check_boolean_composite
    from bilqis_mlx.factory.adapters import operand_presentation

    root = LEGACY_SOURCE.resolve()
    _, _, graph, _, _ = read_sources(root)
    for op in ("AND", "OR", "IFF", "XOR", "NOT", "IMPLIES", "COMPOSITE"):
        draw, check = ((draw_composite, check_boolean_composite) if op == "COMPOSITE"
                       else (draw_connectives, check_connective))
        rows = draw(root, graph, capability="B."+op, seed=13, each=12)
        views = [operand_presentation(row, root, graph, 17) for row in rows]
        assert any(a["tokens"] != b["tokens"] for a, b in zip(rows, views)) == (
            op not in ("NOT", "IMPLIES"))
        for row, view in zip(rows, views, strict=True):
            assert view == operand_presentation(row, root, graph, 17)
            assert row["gold"] == view["gold"] and check(view, source_root=root, graph=graph)
