"""Unpublished #1742/#1744/#1746 presentation experiment; never a release."""
from __future__ import annotations

import ast
from contextlib import contextmanager, ExitStack
from functools import lru_cache
import importlib
import subprocess
from unittest.mock import patch

TAG = "a99068555"


@lru_cache(maxsize=2)
def _historical(path, names):
    source = subprocess.check_output(
        ["git", "show", f"{TAG}:{path}"], text=True)
    return "\n\n".join(
        ast.get_source_segment(source, node)
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name in names)


def _count(node):
    return (1 + sum(_count(child) for child in node["args"])
            if node.get("kind") == "apply" else 0)


def _depth_zero(logic, truth, operator):
    return ((logic.literal(truth), {}), *(
        (logic.variable(name), {name: truth}) for name in ("P", "Q")))


@contextmanager
def combined_encoding(enabled, capability):
    """Apply only the diagnostic presentation, not canonical source adoption."""
    if not enabled or capability not in {"B.AND", "B.COMPOSITE"}:
        yield
        return
    from bilqis_mlx.live_grade_b import draw_connectives
    from bilqis_mlx.boolean_composite import draw_composite

    public = importlib.import_module("bilqis_mlx.live_grade_b")
    g = draw_connectives.__globals__
    cg = draw_composite.__globals__
    native = g["_encode_logic_record"]
    if capability == "B.AND":
        names = dict(g, OUTER_LANDMARK_CONNECTIVES=("AND", "IMPLIES"),
                     OUTER_LANDMARK_PRESENTATION="named-outer-operands/v1",
                     MAX_BOOLEAN_CONTEXT_TOKENS=96,
                     BOOLEAN_TOKEN_ABI_DRIFT="BOOLEAN_TOKEN_ABI_DRIFT",
                     BOOLEAN_LANDMARK_RECORD_INVALID="BOOLEAN_LANDMARK_RECORD_INVALID",
                     BOOLEAN_CONTEXT_LENGTH="BOOLEAN_CONTEXT_LENGTH")
        exec(compile(_historical("bilqis_mlx/live_grade_b.py",
                                 frozenset(("_expression_prefix", "_encode_connective_record"))),
                     "<tagged-and-codec>", "exec"), names)

        def encode(logic, record, graph):
            native(logic, record, graph)
            return names["_encode_connective_record"](
                logic, dict(record, presentation="named-outer-operands/v1"),
                graph, "B.AND")
    else:
        names = dict(cg, PRESENTATION="proof-role-tree-landmarks/v1",
                     MAX_BOOLEAN_CONTEXT_TOKENS=96,
                     COMPOSITE_RECORD_INVALID="GRADE_B_COMPOSITE_RECORD_INVALID",
                     COMPOSITE_TOKEN_ABI_DRIFT="GRADE_B_COMPOSITE_TOKEN_ABI_DRIFT",
                     COMPOSITE_CONTEXT_LENGTH="GRADE_B_COMPOSITE_CONTEXT_LENGTH")
        source = _historical("bilqis_mlx/boolean_composite.py",
                             frozenset(("_encode_tree", "encode_record")))
        source = source.replace(
            "def encode_record(record: dict, legacy_root: Path, graph: dict)",
            "def encode_record(record: dict, logic, graph: dict)").replace(
                "    logic = _logic_source(legacy_root)\n", "")
        exec(compile(source, "<tagged-composite-codec>", "exec"), names)

        def encode(logic, record, graph):
            tokens = native(logic, record, graph)
            if _count(record["query"]) != 2:
                return tokens
            return names["encode_record"](
                dict(record, presentation="proof-role-tree-landmarks/v1"),
                logic, graph)

    with ExitStack() as stack:
        stack.enter_context(patch.object(public, "_encode_logic_record", encode))
        if capability == "B.AND":
            stack.enter_context(patch.dict(g, {
                "_encode_logic_record": encode, "_truth_expressions": _depth_zero,
            }))
        else:
            stack.enter_context(patch.dict(cg, {"_encode_logic_record": encode}))
        yield
