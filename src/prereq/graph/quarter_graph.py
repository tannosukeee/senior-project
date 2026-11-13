"""Build the QUARTER prerequisite graph with exactly the same parser as the semester one.

Run from the repo root:
    PYTHONPATH=src python -m prereq.graph.quarter_graph

Reads:  data/interim/quarter_clauses.json
Writes: data/processed/quarter_graph.json
"""
import json
from collections import Counter
from pathlib import Path

from prereq.graph.build import build

IN = Path("data/interim/quarter_clauses.json")
OUT = Path("data/processed/quarter_graph.json")


def C(code):
    return {"leaf": "COURSE", "code": code}


# Requirement strings the parser reads wrongly. ADR 0002 ("or" binds tighter than "and") holds for
# every semester string, but this one quarter string uses ordinary boolean precedence:
#   "CPE/CSC 102 and CPE/CSC 103 or CPE/CSC 202 and CPE/CSC 203; ..."
# means (102 and 103) or (202 and 203). Read with ADR 0002 it would require the retired CSC 102,
# which makes CSC 349 and everything after it look impossible. It is the only string in either
# catalog with the pattern "A and B or C and D".
TREE_OVERRIDES = {
    "CSC 349": {"op": "AND", "args": [
        {"op": "OR", "args": [{"op": "AND", "args": [C("CSC 102"), C("CSC 103")]},
                              {"op": "AND", "args": [C("CSC 202"), C("CSC 203")]}]},
        C("MATH 142"),
        {"op": "OR", "args": [C("CSC 248"), C("CSC 348"), C("MATH 248")]},
    ]},
}


def main():
    rows = json.loads(IN.read_text(encoding="utf-8"))
    nodes, edges = build(rows)
    for n in nodes:
        if n["id"] in TREE_OVERRIDES:
            n["tree"], n["parse"] = TREE_OVERRIDES[n["id"]], "override"
    meta = {
        "source": str(IN),
        "node_kinds": dict(Counter(n["kind"] for n in nodes)),
        "edge_types": dict(Counter(e["type"] for e in edges)),
        "parse_status": dict(Counter(n.get("parse") for n in nodes if n["kind"] == "catalog")),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"meta": meta, "nodes": nodes, "edges": edges}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(nodes)} nodes, {len(edges)} edges -> {OUT}")
    print(f"  {meta}")


if __name__ == "__main__":
    main()
