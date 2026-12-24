"""Bottleneck analysis by dominance over the AND/OR requirement graph.

A course d DOMINATES a target t when every valid way to complete t includes d.
"Valid way" means a derivation through the AND/OR trees: every branch of an AND,
any one branch of an OR. The target of interest is the degree itself (a virtual
node DEGREE = AND over the requirement groups), so Dom(DEGREE) is the set of
courses that lie on every valid path to the degree, for a student starting from zero.

Dataflow equations (greatest fixpoint, starting from "unsatisfiable"):
    Dom(course c) = {c} | D(tree of c)
    D(COURSE x)   = Dom(x)
    D(AND args)   = union of D(args)          every branch is taken
    D(OR args)    = intersection of D(args)   only what all alternatives share
    D(k OF args)  = the courses in more than (live - k) of the D(args), for a group that needs k distinct
                    options (STAT-g13: 3 of 10): a course is avoided only if k options avoid it; fewer than
                    k live options is unsatisfiable. For k = 1 it is the intersection
    D(other leaf) = {}                        placement, standing, GE, consent: no course needed
    an unsatisfiable branch is dropped from an OR and poisons an AND

ADR 0001 is applied to OR nodes: consent, graduate standing and retired quarter codes
(3-digit numbers) are ignored when a real alternative exists. Otherwise "or consent of instructor"
would make every course look bypassable.

Note: with AND nodes the dominance relation is a partial order, not a tree. A course
that needs A AND B has two incomparable immediate dominators. We therefore report the
Hasse diagram (immediate dominators) and say how often it is not a tree.

Run from the repo root:
    PYTHONPATH=src python -m prereq.analysis.dominance

Reads:  web/graph_data.js, web/requirements_data.js   (the exact data the website uses)
Writes: data/processed/dominance.json
        docs/analysis/dominance.md
        web/dominance_data.js
"""
import json
import re
from collections import Counter
from pathlib import Path

import networkx as nx

GRAPH_JS = Path("web/graph_data.js")
REQ_JS = Path("web/requirements_data.js")
OUT_JSON = Path("data/processed/dominance.json")
OUT_MD = Path("docs/analysis/dominance.md")
OUT_JS = Path("web/dominance_data.js")

DEGREE = "DEGREE"
UNSAT = None          # "no valid derivation"; acts as the top element (all courses)


def load_js(path):
    """window.X = {...};  ->  {...}"""
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].strip().rstrip(";"))


def is_retired(code):
    """Quarter codes have 3-digit numbers (CSC 202); semester codes have 4 (CSC 2001)."""
    m = re.match(r"^[A-Z]+ (\d+)", code)
    return bool(m) and len(m.group(1)) == 3


# ---------------- the AND/OR model ----------------

class Model:
    def __init__(self, graph, requirements):
        self.trees = {n["id"]: n.get("tree") for n in graph["nodes"]}
        self.kind = {n["id"]: n["kind"] for n in graph["nodes"]}
        self.groups = [g for g in requirements["groups"] if g["kind"] != "note"]
        req_codes = {c for g in self.groups for opt in g["options"] for c in opt}
        self.courses = sorted(set(self.trees) | req_codes)

    def takeable(self, code):
        """Can a semester student enroll in this course at all?"""
        return not is_retired(code)

    def usable(self, a):
        if a.get("leaf") == "CONSENT":
            return False
        # "...; or graduate standing in Statistics" is not a path for an undergraduate:
        # like consent, it would make every course before it look bypassable.
        if a.get("leaf") == "STANDING" and a.get("level") == "graduate":
            return False
        if a.get("leaf") == "COURSE" and not self.takeable(a["code"]):
            return False
        return True

    def usable_args(self, t):
        if t["op"] == "OR" and any(self.usable(a) for a in t["args"]):
            return [a for a in t["args"] if self.usable(a)]
        return t["args"]

    def degree_tree(self):
        """DEGREE = AND over groups; a group = OR over its options (k OF them for a group that needs k > 1,
        "count"); an option = AND of courses."""
        def opt_tree(opt):
            return {"op": "AND", "args": [{"leaf": "COURSE", "code": c} for c in opt]}
        args = []
        for g in self.groups:
            opts = [opt_tree(o) for o in g["options"]]
            k = g.get("count") or 1
            args.append({"op": "OF", "k": k, "args": opts} if k > 1 else
                        opts[0] if len(opts) == 1 else {"op": "OR", "args": opts})
        return {"op": "AND", "args": args}

    # ---- dominators (dataflow) ----

    def dominators(self):
        dom = {c: UNSAT for c in self.courses}

        def d_tree(t):
            if t.get("leaf"):
                if t["leaf"] == "COURSE":
                    return dom.get(t["code"], UNSAT) if self.takeable(t["code"]) else UNSAT
                return frozenset()
            parts = [d_tree(a) for a in self.usable_args(t)]
            if t["op"] == "AND":
                if any(p is UNSAT for p in parts):
                    return UNSAT
                return frozenset().union(*parts)
            live = [p for p in parts if p is not UNSAT]
            if t["op"] == "OF":                   # k distinct options: in more than len(live) - k of them
                if len(live) < t["k"]:
                    return UNSAT
                seen = Counter(c for p in live for c in p)
                return frozenset(c for c, n in seen.items() if n > len(live) - t["k"])
            if not live:
                return UNSAT
            out = live[0]
            for p in live[1:]:
                out = out & p
            return out

        changed = True
        while changed:
            changed = False
            for c in self.courses:
                if not self.takeable(c):
                    continue
                tree = self.trees.get(c)
                inner = d_tree(tree) if tree else frozenset()
                new = UNSAT if inner is UNSAT else inner | {c}
                if new != dom[c]:
                    dom[c] = new
                    changed = True
        dom[DEGREE] = d_tree(self.degree_tree())
        return dom

    # ---- brute-force check: remove one course, see what is still achievable ----

    def achievable(self, removed=None):
        done = set()

        def sat(t):
            if t.get("leaf"):
                return t["code"] in done if t["leaf"] == "COURSE" else True
            args = self.usable_args(t)
            if t["op"] == "OF":
                return sum(1 for a in args if sat(a)) >= t["k"]
            return all(sat(a) for a in args) if t["op"] == "AND" else any(sat(a) for a in args)

        changed = True
        while changed:
            changed = False
            for c in self.courses:
                if c in done or c == removed or not self.takeable(c):
                    continue
                tree = self.trees.get(c)
                if tree is None or sat(tree):
                    done.add(c)
                    changed = True
        return done, sat(self.degree_tree())


def immediate_dominators(dom, node):
    """Closest strict dominators: those not strictly dominating another strict dominator."""
    strict = dom[node] - {node}
    return sorted(d for d in strict
                  if not any(d in dom[e] and d != e for e in strict if e != d))


# ---------------- conventional metrics on the flat graph ----------------

def flat_metrics(graph):
    """Betweenness and articulation points on the flat prerequisite graph, the way they are
    usually computed: every course mentioned in a requirement is an edge, AND or OR alike."""
    g = nx.DiGraph()
    g.add_nodes_from(n["id"] for n in graph["nodes"])
    g.add_edges_from((e["source"], e["target"]) for e in graph["edges"] if e["type"] == "prereq")
    betweenness = nx.betweenness_centrality(g, normalized=True)
    articulation = set(nx.articulation_points(g.to_undirected()))
    return betweenness, articulation


# ---------------- report ----------------

def analyse(graph, requirements):
    model = Model(graph, requirements)
    dom = model.dominators()

    # 1. Check the dataflow answer against brute force (remove each course, re-run).
    base_done, base_ok = model.achievable()
    assert base_ok, "the degree must be achievable with nothing removed"
    mismatches = []
    blocked_by = {}          # d -> catalog courses that become impossible without d
    for d in model.courses:
        done, ok = model.achievable(removed=d)
        lost = sorted(c for c in base_done if c != d and c not in done)
        blocked_by[d] = lost
        if (not ok) != (dom[DEGREE] is not UNSAT and d in dom[DEGREE]):
            mismatches.append((DEGREE, d))
        for c in base_done:
            if c != d and (c not in done) != (d in dom[c]):
                mismatches.append((c, d))

    essential = sorted(dom[DEGREE])
    catalog = [c for c in model.courses if model.kind.get(c) == "catalog"]
    reachable = [c for c in catalog if dom[c] is not UNSAT]

    idom = {c: immediate_dominators(dom, c) for c in reachable}
    multi_idom = sorted(c for c in reachable if len(idom[c]) > 1)

    # Immediate dominators of the degree, among the essential courses.
    degree_idom = [d for d in essential if not any(d in dom[e] and d != e for e in essential if e != d)]

    betweenness, articulation = flat_metrics(graph)
    rank = {c: i + 1 for i, c in enumerate(sorted(catalog, key=lambda c: -betweenness.get(c, 0)))}

    rows = []
    for c in catalog:
        rows.append({
            "course": c,
            "essential": c in dom[DEGREE],
            "dominates": len([x for x in reachable if x != c and c in dom[x]]),
            "betweenness": round(betweenness.get(c, 0.0), 4),
            "betweenness_rank": rank[c],
            "articulation": c in articulation,
        })
    # Courses listed on their own as a required group: essential by definition.
    listed = {g["options"][0][0] for g in model.groups if len(g["options"]) == 1 and len(g["options"][0]) == 1}
    listed |= {c for g in model.groups if len(g["options"]) == 1 for c in g["options"][0]}
    k = len(essential)
    top_k = {c for c in catalog if rank[c] <= k}
    deg_relevant = {c for c in catalog if dom[c] is not UNSAT}
    stats = {
        "k": k,
        "betweenness_top_k_hits": len(top_k & set(essential)),
        "articulation_total": len(articulation & set(catalog)),
        "articulation_hits": len(articulation & set(essential)),
        "spearman_betweenness_vs_dominates": spearman(
            [betweenness.get(c, 0.0) for c in sorted(deg_relevant)],
            [len([x for x in reachable if x != c and c in dom[x]]) for c in sorted(deg_relevant)]),
    }
    return {
        "partial_parses": sum(1 for n in graph["nodes"] if n.get("parse") == "partial"),
        "essential": essential,
        "hidden_essential": sorted(set(essential) - listed),
        "stats": stats,
        "degree_immediate_dominators": degree_idom,
        "dominators": {c: sorted(dom[c]) for c in reachable},
        "immediate_dominators": idom,
        "multi_idom": multi_idom,
        "unreachable": sorted(c for c in catalog if dom[c] is UNSAT),
        "blocked_by": {d: v for d, v in blocked_by.items() if v},
        "rows": rows,
        "check": {"pairs_checked": len(model.courses) * (len(base_done) + 1), "mismatches": mismatches},
    }


def spearman(xs, ys):
    """Spearman rank correlation with average ranks for ties."""
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for m in range(i, j + 1):
                r[order[m]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    n = len(xs)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = sum((a - mx) ** 2 for a in rx) ** 0.5
    sy = sum((b - my) ** 2 for b in ry) ** 0.5
    return round(cov / (sx * sy), 3) if sx and sy else 0.0


def category(r, top):
    central = r["betweenness_rank"] <= top
    if r["essential"] and not central and not r["articulation"]:
        return "essential, missed by both metrics"
    if r["essential"] and not central:
        return "essential, missed by betweenness"
    if r["essential"]:
        return "agree: essential and central"
    if central and r["articulation"]:
        return "false alarm: central and articulation, but bypassable"
    if central:
        return "false alarm: central but bypassable"
    if r["articulation"]:
        return "false alarm: articulation point, but bypassable"
    return ""


def write_report(res, top=15):
    rows = {r["course"]: r for r in res["rows"]}
    # Articulation points that dominate nothing are summarised in one line, not listed.
    shown = sorted({c for c, r in rows.items()
                    if r["essential"] or r["betweenness_rank"] <= top or (r["articulation"] and r["dominates"] > 0)},
                   key=lambda c: (not rows[c]["essential"], rows[c]["betweenness_rank"]))
    quiet_ap = sorted(c for c, r in rows.items() if r["articulation"] and c not in shown)
    st = res["stats"]
    lines = [
        "# Bottleneck analysis by dominance",
        "",
        f"Generated by `prereq.analysis.dominance`. Student starting from zero, BS Computer Science, "
        f"general curriculum. Dataflow result checked against brute-force removal: "
        f"{res['check']['pairs_checked']} pairs, {len(res['check']['mismatches'])} mismatches.",
        "",
        f"## Courses on every valid path to the degree ({len(res['essential'])})",
        "",
        ", ".join(res["essential"]),
        "",
        f"Immediate dominators of the degree: {', '.join(res['degree_immediate_dominators'])}.",
        "",
        f"Dominance is a partial order here, not a tree: {len(res['multi_idom'])} courses have more than "
        f"one immediate dominator (an AND with two independent prerequisites).",
        "",
        f"Courses on every path that are NOT listed as a required course themselves: "
        f"{', '.join(res['hidden_essential']) or 'none'}.",
        "",
        "## How well the conventional metrics find them",
        "",
        f"- Betweenness, top {st['k']} (same size as the essential set): {st['betweenness_top_k_hits']} of {st['k']} are essential.",
        f"- Articulation points: {st['articulation_total']} catalog courses, of which {st['articulation_hits']} are essential.",
        f"- Spearman correlation between betweenness and the number of courses a course dominates: "
        f"{st['spearman_betweenness_vs_dominates']}.",
        "",
        f"## Disagreement table (essential courses, betweenness top {top}, articulation points that dominate something)",
        "",
        "| Course | On every path | Courses it dominates | Betweenness (rank) | Articulation point | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for c in shown:
        r = rows[c]
        lines.append(f"| {c} | {'yes' if r['essential'] else 'no'} | {r['dominates']} | "
                     f"{r['betweenness']:.4f} ({r['betweenness_rank']}) | {'yes' if r['articulation'] else 'no'} | "
                     f"{category(r, top)} |")
    lines += ["", f"Other articulation points, all dominating nothing and not essential ({len(quiet_ap)}): "
              + ", ".join(quiet_ap) + "."]

    zero_b = sorted(c for c in res["essential"] if rows.get(c) and rows[c]["betweenness"] == 0)
    central_free = sorted((c for c, r in rows.items() if r["betweenness_rank"] <= st["k"] and not r["essential"]),
                          key=lambda c: rows[c]["betweenness_rank"])
    lines += [
        "",
        "## Why the conventional metrics mislead here",
        "",
        "1. **Centrality measures importance to the whole catalog, not to this degree.** Betweenness and "
        "articulation points run on the flat graph of every scraped department, where any course mentioned in a "
        "requirement is an edge, AND or OR alike. "
        f"MATH 1262 ranks #{rows['MATH 1262']['betweenness_rank']} by betweenness and is an articulation point; across "
        f"the catalog it really does block {rows['MATH 1262']['dominates']} courses (mostly engineering). Yet it is "
        f"{'on' if rows['MATH 1262']['essential'] else 'not on'} every path to the CS degree, because the CS support "
        "courses accept the other calculus track (MATH 1264 and MATH 1265), an OR that the flat graph cannot see.",
        "2. **Betweenness measures being in the middle, not being needed.** It counts how often a course lies "
        "strictly between two others. Required courses at the start or end of a chain score zero: "
        f"{', '.join(zero_b)} are on every path to the degree and have betweenness 0.",
        "3. **Betweenness averages over every pair of courses, and most pairs do not matter.** Paths from one "
        "elective to another count as much as the path to the degree, so courses with many electives below them "
        f"rank high. Of the betweenness top {st['k']}, these are not required on any path: {', '.join(central_free)}.",
        "4. **Articulation points ignore direction and ask the wrong question.** Removing an articulation point "
        "splits the undirected catalog graph, which mostly means it is the only link to some elective leaf. "
        f"{st['articulation_total']} catalog courses are articulation points; {st['articulation_hits']} are essential.",
        "5. **Dominance answers the advising question directly:** \"can I graduate without this course?\" "
        "Its weight (how many courses become impossible without it) ranks the courses that are both unavoidable "
        "and far-reaching: " + ", ".join(f"{c} ({rows[c]['dominates']})" for c in sorted(
            (c for c in res["essential"] if c in rows), key=lambda c: -rows[c]["dominates"])[:4]) + ".",
        "",
        f"Limitations: one degree (BS CS, general curriculum); {res['partial_parses']} requirement strings in the "
        "catalog were parsed only partially, so a few courses may look more bypassable than they are; placement, "
        "GE and standing are treated as always reachable.",
    ]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    from prereq.analysis.choice import with_major      # "<Name> major" prerequisites (choice.for_major)
    res = analyse(with_major(load_js(GRAPH_JS), "Computer Science"), load_js(REQ_JS))
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(res, indent=2), encoding="utf-8")
    OUT_JS.write_text("window.DOMINANCE = " + json.dumps({
        "essential": res["essential"],
        "dominates": {r["course"]: r["dominates"] for r in res["rows"]},
        "immediate_dominators": res["immediate_dominators"],
    }) + ";\n", encoding="utf-8")
    write_report(res)
    print(f"essential for the degree: {len(res['essential'])} -> {', '.join(res['essential'])}")
    print(f"multiple immediate dominators: {len(res['multi_idom'])}; unreachable catalog courses: {len(res['unreachable'])}")
    print(f"brute-force check: {res['check']['pairs_checked']} pairs, {len(res['check']['mismatches'])} mismatches")
    print(f"-> {OUT_JSON}, {OUT_MD}, {OUT_JS}")


if __name__ == "__main__":
    main()
