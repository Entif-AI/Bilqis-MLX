"""Equivalent Boolean presentations for ordinary training only."""
from random import Random

_BINARY_ARITY = 2
_COMMUTATIVE = frozenset(("AND", "OR", "XOR", "IFF"))


def _permute(node, rng):
    if node.get("kind") != "apply":
        return node
    args = [_permute(child, rng) for child in node["args"]]
    if node["operator"] in _COMMUTATIVE and len(args) == _BINARY_ARITY and rng.getrandbits(1):
        args.reverse()
    return node if args == node["args"] else dict(node, args=args)


def operand_presentation(row, source_root, graph, step_seed):
    """Derive a numerical view without changing the source lesson or its gold."""
    record = row.get("record") or {}
    if record.get("task") != "evaluate" or row.get("answer_kind") != "binary":
        return row
    from ...live_grade_b import (
        GENERATOR, _encode_logic_record, _logic_source,
        capability_row_identity, source_record_identity,
    )
    from ...boolean_composite import GENERATOR as composite
    if row.get("generator") not in (GENERATOR, composite):
        return row
    original = record["expression"]
    expression = _permute(original, Random(f"operand-order/v1:{step_seed}:{row['id']}"))
    if expression is original:
        return row
    view = dict(record, expression=expression, query=expression)
    logic = _logic_source(source_root)
    if ("TRUE" if logic.gold(view, independent=True) else "FALSE") != row["gold"]:
        return row
    result = dict(row, record=view, tokens=_encode_logic_record(logic, view, graph),
                  id=capability_row_identity(row["capability"], view),
                  source_id=source_record_identity(view))
    if "operand_truths" in row:
        from ...grade_b_oracle import _direct_truth
        result["operand_truths"] = [_direct_truth(arg, view["assignments"])
                                    for arg in expression["args"]]
    if "operators" in row:
        operators = [expression["operator"]] + [
            child["operator"] for child in expression["args"] if child["kind"] == "apply"]
        if len(operators) == len(row["operators"]):
            result.update(operators=operators, operator_roots=["cogal.operator."+op for op in operators])
    return result
