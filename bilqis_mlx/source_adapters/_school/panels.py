"""Foundation source coverage for replayable instructional panels."""
from collections import Counter
from types import MappingProxyType

# The predicate and connective providers already stratify their six-row draws
# by world size and polarity, or by the complete outer operand truth table.
SIZES = MappingProxyType({"A.LINK": 8, "B.COMPOSITE": 8, "B.IDBOOLOPS": 12})
OPS = frozenset(("NOT", "AND", "OR", "XOR", "IMPLIES", "IFF"))


def covers(cap, rows):
    if cap == "A.LINK":
        directions = set()
        for row in rows:
            if row["gold"] == "TRUE":
                record = row["record"]
                a, b = (arg["name"] for arg in record["query"]["args"])
                directions.add((row["universe_size"], ["LINK", a, b] in record["world"]["facts"]))
        return directions == {(n, forward) for n in (3, 4) for forward in (True, False)}
    if cap == "B.IDBOOLOPS":
        return Counter(row["gold"] for row in rows) == dict.fromkeys(OPS, 2)
    if cap == "B.COMPOSITE":
        for width, count in ((2, 3), (3, 1)):
            group = [r for r in rows if r["composition_width"] == width]
            if (Counter(r["gold"] for r in group) != {"TRUE": count, "FALSE": count}
                    or {op for r in group for op in r["operators"]} != OPS):
                return False
    return True
