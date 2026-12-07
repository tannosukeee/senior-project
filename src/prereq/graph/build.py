"""Build a FLAT course -> course graph from the split clauses.

"Flat" means an edge only records that course A is MENTIONED in course B's
requirement; AND vs OR is not distinguished. Good enough for upstream closure
("which courses are related"), NOT for critical depth ("which courses are the
minimum") - that needs the AND/OR tree (see parse/tree.py), attached per node.

Run from the repo root:
    PYTHONPATH=src python -m prereq.graph.build

Reads:  data/interim/courses_clauses.json
Writes: data/processed/graph.json   (canonical copy for later analysis)
        web/graph_data.js           (same data, wrapped so the page opens from disk)
"""

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

import networkx as nx

from prereq.parse.normalize import normalize
from prereq.parse.tree import parse as parse_tree

IN = Path("data/interim/courses_clauses.json")
OUT_JSON = Path("data/processed/graph.json")
OUT_JS = Path("web/graph_data.js")

# Subjects we scraped. A code in one of these subjects that is NOT in the catalog
# must be a retired code (usually an old quarter-system number). Filled in by build()
# from the catalog pages actually present.
SCRAPED_SUBJECTS = {"CSC", "MATH"}

# Cross-listed courses appear once per department page (CSC 2050 and CPE 2050, same title).
# They are one course: every code is mapped to a single canonical id, chosen by this order,
# so adding a department never renames a course that already existed.
SUBJECT_PRIORITY = ["CSC", "MATH", "CPE", "STAT", "DATA", "EE", "ME", "PHYS", "CHEM",
                    "ENGR", "IME", "MATE", "CE",
                    # Subjects scraped before December 2026 that were not listed: they used to tie after the list
                    # and fall back to alphabetical order, kept here so the new subjects cannot rank above them.
                    "ASTR", "CHE", "DAT", "ENVE", "GEOL", "PHY", "PSC",
                    # The 19 subjects added in December 2026 (courses in the majors' requirement groups that had
                    # no catalog node), last, so their cross-listings never rename an existing course.
                    "AERO", "ART", "BIO", "BMED", "BOT", "BUS", "COMS", "ECON", "ENGL", "GRC", "HLTH", "ISLA",
                    "ITP", "KINE", "MCRO", "MSCI", "PHIL", "PSY", "WGQS"]
ALIAS = {}   # code -> canonical code, filled in by crosslist_aliases()


CROSSLIST_RE = re.compile(r"Crosslisted as ((?:[A-Z]{2,4}\s*/\s*)+[A-Z]{2,4})\s*(\d{3,4}[A-Z]?)")


def crosslist_aliases(rows):
    """'Crosslisted as CPE/CSC 2050' in a description -> CPE 2050 and CSC 2050 are one course.

    Only this explicit note counts: two departments' "Special Problems" share a number and a
    title but are different courses."""
    rank = lambda code: (SUBJECT_PRIORITY.index(code.split()[0]) if code.split()[0] in SUBJECT_PRIORITY
                         else len(SUBJECT_PRIORITY), code)
    present = {r["code"] for r in rows}
    alias = {}
    for r in rows:
        m = CROSSLIST_RE.search(normalize(r["description"] or ""))
        if not m:
            continue
        codes = [f"{p.strip()} {m.group(2)}" for p in m.group(1).split("/")]
        codes = [c for c in codes if c in present]
        if len(codes) > 1:
            canonical = min(codes, key=rank)
            for c in codes:
                if c != canonical:
                    alias[c] = canonical
    return alias


# Which clause types become edges. "recommended" is deliberately absent:
# a recommended course is not a requirement, so it must not become an edge.
EDGE_TYPES = {"prereq": "prereq", "coreq": "coreq", "concurrent": "concurrent"}

# Course code, allowing cross-listed prefixes: "CPE/CSC 357", "DATA/MATH 1264", "MATH 141B".
CODE_RE = re.compile(r"\b((?:[A-Z]{2,4}/)*[A-Z]{2,4}) (\d{3,4}[A-Z]?)\b")


def resolve(prefixes, number, catalog):
    """Pick ONE id for a reference that may carry several prefixes.

    "CPE/CSC 202" is one course cross-listed in two departments. We want one id:
      1. if a prefix gives a code that exists in the catalog, use it
      2. otherwise prefer a prefix from a scraped subject
      3. otherwise use the first prefix
    """
    candidates = [ALIAS.get(f"{p} {number}", f"{p} {number}") for p in prefixes]
    for c in candidates:
        if c in catalog:
            return c
    # A retired cross-listed code ("CPE/CSC 202"): use the same subject order as for aliases,
    # so it stays "CSC 202" no matter which departments were scraped.
    order = lambda p: SUBJECT_PRIORITY.index(p) if p in SUBJECT_PRIORITY else len(SUBJECT_PRIORITY)
    for p in sorted(prefixes, key=order):
        if p in SCRAPED_SUBJECTS:
            return f"{p} {number}"
    return candidates[0]


def extract_codes(text, catalog):
    if not text:
        return []
    out = []
    for m in CODE_RE.finditer(normalize(text)):
        code = resolve(m.group(1).split("/"), m.group(2), catalog)
        if code not in out:
            out.append(code)
    return out


def node_kind(code, catalog):
    if code in catalog:
        return "catalog"
    if code.split()[0] in SCRAPED_SUBJECTS:
        return "legacy"  # should be in the catalog but is not -> retired code
    return "external"  # another department, not scraped yet


def build(rows):
    ALIAS.clear()
    ALIAS.update(crosslist_aliases(rows))
    SCRAPED_SUBJECTS.update(r["code"].split()[0] for r in rows)
    rows = [r for r in rows if r["code"] not in ALIAS]        # keep one row per cross-listed course
    catalog = {r["code"]: r for r in rows}

    nodes = {}
    for code, r in catalog.items():
        nodes[code] = {
            "id": code,
            "title": r["title"],
            "units": r["hours"],
            "term": r["term"],
            "kind": "catalog",
            "prereq_text": normalize(r["clauses"]["prereq"]) if r["clauses"]["prereq"] else None,
        }
        # AND/OR tree for the personalized view. None = no prerequisite at all.
        if r["clauses"]["prereq"]:
            tree, status = parse_tree(r["clauses"]["prereq"], lambda p, n: resolve(p, n, catalog))
            nodes[code]["tree"], nodes[code]["parse"] = tree, status
        else:
            nodes[code]["tree"], nodes[code]["parse"] = None, "none"
        # Corequisites as an AND/OR tree too ("One of the following: BIO 1111, BIO 1113, ..."): the coreq edges
        # below lose the either/or. The planner and the simulation place a course in the same term as its
        # corequisite or after it (web/index.html withCoreqs, src/prereq/analysis/simulate.py with_coreqs).
        if r["clauses"]["coreq"]:
            nodes[code]["coreq"] = parse_tree(r["clauses"]["coreq"], lambda p, n: resolve(p, n, catalog))[0]

    edges = set()
    for code, r in catalog.items():
        for clause_key, edge_type in EDGE_TYPES.items():
            for dep in extract_codes(r["clauses"][clause_key], catalog):
                if dep == code:
                    continue
                if dep not in nodes:
                    nodes[dep] = {"id": dep, "title": None, "units": None, "term": None, "kind": node_kind(dep, catalog), "prereq_text": None}
                # Edge direction: prerequisite -> course that needs it ("take A before B")
                edges.add((dep, code, edge_type))

    edges = [{"source": s, "target": t, "type": ty} for s, t, ty in sorted(edges)]
    return list(nodes.values()), edges


def main():
    rows = json.loads(IN.read_text(encoding="utf-8"))
    nodes, edges = build(rows)

    # Check for cycles on prereq edges ONLY. Concurrent/coreq edges may loop
    # (MATH 900 <-> MATH 1000) because they mean "same term", not "before".
    G = nx.DiGraph()
    G.add_edges_from((e["source"], e["target"]) for e in edges if e["type"] == "prereq")
    cycles = list(nx.simple_cycles(G))

    touched = {e["source"] for e in edges} | {e["target"] for e in edges}
    kinds = Counter(n["kind"] for n in nodes)
    etypes = Counter(e["type"] for e in edges)

    meta = {
        "generated": date.today().isoformat(),
        "source": str(IN),
        "note": "Flat graph: an edge means 'mentioned in the requirement', not AND/OR yet.",
        "node_kinds": dict(kinds),
        "edge_types": dict(etypes),
        "prereq_cycles": len(cycles),
        "parse_status": dict(Counter(n.get("parse") for n in nodes if n["kind"] == "catalog")),
    }
    graph = {"meta": meta, "nodes": nodes, "edges": edges}

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(graph, indent=2, ensure_ascii=False), encoding="utf-8")
    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    OUT_JS.write_text("window.GRAPH = " + json.dumps(graph, ensure_ascii=False) + ";\n", encoding="utf-8")

    print(f"{len(nodes)} nodes, {len(edges)} edges -> {OUT_JSON}, {OUT_JS}")
    print(f"  node kinds: {dict(kinds)}")
    print(f"  edge types: {dict(etypes)}")
    print(f"  parse:      {meta['parse_status']}")
    print(f"  cycles on prereq edges: {len(cycles)}  {cycles[:3]}")
    print(f"  cross-listed codes merged: {len(ALIAS)}")
    print(f"  catalog courses with no edges: {sum(1 for n in nodes if n['kind']=='catalog' and n['id'] not in touched)}")
    legacy = sorted(n["id"] for n in nodes if n["kind"] == "legacy")
    print(f"  retired codes (scraped subject, missing from catalog): {len(legacy)}")
    print(f"    {legacy[:15]}")


if __name__ == "__main__":
    main()
