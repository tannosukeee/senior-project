"""Cross-major comparison: the same CPM and dominance pipeline on every major, and a
structural fragility index.

Fragility = how easily one problem (a failed, missed or unavailable course) turns into a later
graduation. Four components, each in [0, 1] so majors of different sizes compare:

  critical   share of planned courses with CPM float 0 (any slip delays graduation)
  essential  share of the course closure that lies on EVERY path to the degree (no alternative)
  spof       single point of failure: the largest share of the closure that one course dominates
  depth      longest prerequisite chain / 8 semesters (how little room the chain leaves)

index = mean of the four. Robustness: the ranking is recomputed leaving out each component in
turn, and compared with the full ranking by Kendall's tau.

"Plan" = the chosen option of every non-elective requirement group (as in the web app);
"closure" = the plan plus every prerequisite it needs, recursively (prerequisites outside the
degree list included). Every major starts from zero, general curriculum, no concentration.

Run from the repo root (after extract, clauses, build and programs):
    PYTHONPATH=src python -m prereq.analysis.crossmajor

Writes: data/processed/crossmajor.json, docs/analysis/crossmajor.md,
        docs/analysis/crossmajor.png   (stacked bar chart of the index, for the report and poster)
"""
import json
from itertools import combinations
from pathlib import Path

from prereq.analysis.choice import is_elective, load_graph, with_major
from prereq.analysis.dominance import DEGREE, UNSAT, Model, is_retired
from prereq.analysis.q2s import CPM, transition_only

GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")
OUT_JSON = Path("data/processed/crossmajor.json")
OUT_MD = Path("docs/analysis/crossmajor.md")
OUT_PNG = Path("docs/analysis/crossmajor.png")

NOMINAL_TERMS = 8                 # four years of semesters
COMPONENTS = ["critical", "essential", "spof", "depth"]


def closure(cpm, plan):
    """Plan plus every prerequisite actually used on the way to it."""
    out, stack = set(plan), list(plan)
    while stack:
        c = stack.pop()
        tree = cpm.byid.get(c, {}).get("tree")
        if not tree:
            continue
        for pre in cpm.used(tree, set()):
            if pre not in out and not is_retired(pre) and pre not in cpm.excluded:
                out.add(pre)
                stack.append(pre)
    return out


def analyse_major(graph, program):
    graph = with_major(graph, program["name"])          # "<Name> major" prerequisites (choice.for_major)
    groups = [g for g in program["groups"] if g["kind"] != "note" and g["options"]]
    req = {"groups": groups}
    excluded = transition_only(graph)

    cpm = CPM(graph, req, terms_per_level=2, retired=is_retired, excluded=excluded)
    cpm.groups = [g for g in groups if not is_elective(g)]
    total, floats = cpm.floats()
    chain_terms, chain = cpm.critical_chain()
    plan = cpm.plan()
    clos = closure(cpm, plan)

    model = Model(graph, req)
    model.takeable = lambda code: not is_retired(code) and code not in excluded
    dom = model.dominators()
    essential = set() if dom[DEGREE] is UNSAT else set(dom[DEGREE])
    weight = {d: sum(1 for c in clos if c != d and dom.get(c) not in (None, UNSAT) and d in dom[c])
              for d in clos}
    top = max(weight, key=lambda d: (weight[d], d)) if weight else None

    comp = {
        "critical": sum(1 for v in floats.values() if v == 0) / len(floats),
        "essential": len(essential & clos) / len(clos),
        "spof": weight[top] / len(clos) if top else 0.0,
        "depth": min(1.0, chain_terms / NOMINAL_TERMS),
    }
    return {
        "name": program["name"],
        "components": {k: round(v, 3) for k, v in comp.items()},
        "index": round(sum(comp.values()) / len(comp), 3),
        "plan_courses": len(plan),
        "closure_courses": len(clos),
        "hidden_prerequisites": sorted(clos - plan),
        "essential": sorted(essential),
        "critical_courses": sorted(c for c, v in floats.items() if v == 0),
        "min_terms_with_standing": total,
        "chain_terms": chain_terms,
        "critical_chain": chain,
        "top_bottleneck": [top, weight[top]] if top else None,
        "required_groups": len(cpm.groups),
        "elective_groups": sum(1 for g in groups if is_elective(g)),
        "unscraped_in_plan": sorted(c for c in plan if graph_kind(graph, c) != "catalog"),
    }


_KIND = {}


def graph_kind(graph, code):
    if not _KIND:
        _KIND.update({n["id"]: n["kind"] for n in graph["nodes"]})
    return _KIND.get(code, "external")


def ranking(results, components):
    score = {m: sum(r["components"][c] for c in components) / len(components) for m, r in results.items()}
    return sorted(score, key=lambda m: (-score[m], m))


def kendall_tau(a, b):
    pos_a = {m: i for i, m in enumerate(a)}
    pos_b = {m: i for i, m in enumerate(b)}
    concordant = discordant = 0
    for x, y in combinations(a, 2):
        s = (pos_a[x] - pos_a[y]) * (pos_b[x] - pos_b[y])
        concordant += s > 0
        discordant += s < 0
    n = len(a) * (len(a) - 1) / 2
    return round((concordant - discordant) / n, 3)


def write_report(results, full, robust):
    L = ["# Cross-major comparison and structural fragility", "",
         f"Generated by `prereq.analysis.crossmajor`. {len(results)} majors, semester catalog 2026-28, "
         "general curriculum (no concentration), student starting from zero. Same parser, CPM and "
         "dominance code as the CS analysis.", "",
         "## Fragility ranking (most fragile first)", "",
         "| Rank | Major | Index | Critical | Essential | Single point of failure | Depth | Top bottleneck |",
         "|---|---|---|---|---|---|---|---|"]
    for i, m in enumerate(full, 1):
        r, c = results[m], results[m]["components"]
        tb = r["top_bottleneck"]
        L.append(f"| {i} | {r['name']} | {r['index']:.3f} | {c['critical']:.2f} | {c['essential']:.2f} | "
                 f"{c['spof']:.2f} | {c['depth']:.2f} | {tb[0]} ({tb[1]} courses) |")
    L += ["", "Components: **critical** = share of planned courses with float 0; **essential** = share of the "
          "course closure on every path to the degree; **single point of failure** = the largest share of the "
          "closure one course dominates; **depth** = longest prerequisite chain / 8 semesters. Index = mean.", "",
          "## Robustness: leave one component out", "",
          "| Left out | Ranking | Kendall tau vs. full |", "|---|---|---|"]
    for comp, (rank, tau) in robust.items():
        L.append(f"| {comp} | {', '.join(rank)} | {tau} |")
    tops = [set(full[:3])] + [set(r[:3]) for r, _ in robust.values()]
    stable = [m for m in full[:3] if all(m in t for t in tops)]
    rest = [m for m in full if m not in stable]
    spread = max(results[m]["index"] for m in rest) - min(results[m]["index"] for m in rest)
    calc = [results[m]["name"] for m in full if results[m]["critical_chain"][:2] == ["MATH 1261", "MATH 1262"]]
    st = results.get("STAT")
    L += ["", "## Findings", "",
          f"1. **Two tiers, not a strict order.** {', '.join(results[m]['name'] for m in stable)} are in the top three "
          f"under the full index and under every leave-one-out variant. The other {len(rest)} majors lie within "
          f"{spread:.3f} of each other and swap places depending on the weighting, so their order should not be "
          "read as meaningful.",
          f"2. **Calculus is the shared root of fragility.** The longest chain starts MATH 1261 -> MATH 1262 in "
          f"{len(calc)} of {len(full)} majors ({', '.join(calc)}). MATH 1261 is also the single "
          "course that dominates the most of the plan in Mechanical and Electrical Engineering: missing it blocks the largest share of those degrees.",
          "3. **Standing, not prerequisites, decides the minimum time for most majors.** The critical share is "
          f"low everywhere (at most {max(r['components']['critical'] for r in results.values()):.2f}): with senior "
          "standing gating the senior project, nearly every course has slack, and the majors differ mainly in chain "
          "depth and in how much of the plan is unavoidable.",
          ]
    if st:
        L.append(f"{len(L) - L.index('## Findings') - 1}. **Statistics is fragile in a different way.** "
                 f"{st['components']['essential']:.0%} of its plan is unavoidable, yet no single course dominates more "
                 f"than {st['top_bottleneck'][1]} other: its upper-division courses accept many alternative "
                 "prerequisites, so risk is spread instead of concentrated. A single index hides this; the components "
                 "should be reported alongside it.")
    if "CS" in results and "DATA 4401" in results["CS"]["hidden_prerequisites"]:
        L.append(f"{len(L) - L.index('## Findings') - 1}. **A catalog shortcut for Computer Science.** The CS degree "
                 "lists DATA 4460 as a senior project option. It has no standing requirement, so the fastest CS plan "
                 "goes through it (DATA 4401, CSC 4610, DATA 3301) and finishes a semester earlier than with the CSC "
                 "senior project options. Whether a CS student can actually enroll in it is not in the catalog data.")
    L += ["", "## Per major", "",
          "| Major | Plan / closure | Min terms (standing) | Chain | Longest chain |", "|---|---|---|---|---|"]
    for m in full:
        r = results[m]
        L.append(f"| {r['name']} | {r['plan_courses']} / {r['closure_courses']} | {r['min_terms_with_standing']} | "
                 f"{r['chain_terms']} | {' -> '.join(r['critical_chain'])} |")
    L += ["", "Prerequisites outside each degree list that the plan needs (hidden prerequisites):", ""]
    for m in full:
        h = results[m]["hidden_prerequisites"]
        L.append(f"- {results[m]['name']}: {', '.join(h) if h else 'none'}")
    L += ["", "## Limitations", "",
          "- Bridge courses (MATH 1263 Bridge Calculus II, for students with AP Calculus BC credit) need "
          "only a placement, so for a student starting from zero they meet no prerequisite, are never pulled in "
          "and are not an option of a requirement group, as in the web planner.",
          "- 'Or graduate standing' alternatives are ignored, like consent (ADR 0001).",
          "- General curriculum only; concentrations change the plan, especially for CPE, EE and ME.",
          ("- Courses from departments that were not scraped have no prerequisite data and count as available "
           "immediately: " + "; ".join(f"{results[m]['name']}: {', '.join(results[m]['unscraped_in_plan'])}"
                                       for m in full if results[m]["unscraped_in_plan"]) + "."
           if any(results[m]["unscraped_in_plan"] for m in full) else
           "- Every course on the plans has catalog data: the 19 departments with requirement courses and no "
           "catalog page (BIO, PHIL, PSY, WGQS, ...) were scraped in December 2026. A prerequisite that is a GE "
           "area counts as met."),
          "- Elective lists are left out of the CPM: the groups flagged \"elective\" in the requirement data, "
          "i.e. choice groups that list no fixed units (the catalog states them in a \"Select ...\" row or a "
          "footnote) or whose label says \"elective\" and that have more than five options. Every other "
          "choose-one group counts, with the web app's option rule (fewest extra prerequisite units, then "
          "the earliest finishing term given offerings and standing, then catalog order); "
          "they never contain an essential course.",
          "- The index weights its four components equally; the robustness table shows how much the ranking "
          "depends on that choice."]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")


def write_chart(results, full):
    """Horizontal stacked bars: each component's share of the index, most fragile major on top."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed: skipping the chart")
        return
    labels = {"critical": "Critical share", "essential": "Essential share",
              "spof": "Single point of failure", "depth": "Depth ratio"}
    colors = {"critical": "#2a6f97", "essential": "#61a5c2", "spof": "#e09f3e", "depth": "#9e2a2b"}
    majors = list(reversed(full))
    fig, ax = plt.subplots(figsize=(8, 4.2))
    left = [0.0] * len(majors)
    for c in COMPONENTS:
        part = [results[m]["components"][c] / len(COMPONENTS) for m in majors]
        ax.barh([results[m]["name"] for m in majors], part, left=left, color=colors[c], label=labels[c])
        left = [a + b for a, b in zip(left, part)]
    for i, m in enumerate(majors):
        ax.text(left[i] + 0.005, i, f"{results[m]['index']:.2f}", va="center", fontsize=9)
    ax.set_xlabel("Structural fragility index (mean of four components)")
    ax.set_xlim(0, max(left) * 1.15)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    fig.tight_layout()
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PNG, dpi=200)
    plt.close(fig)


def main():
    graph = load_graph(GRAPH)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    results = {m: analyse_major(graph, p) for m, p in programs.items()}
    full = ranking(results, COMPONENTS)
    robust = {}
    for c in COMPONENTS:
        rank = ranking(results, [x for x in COMPONENTS if x != c])
        robust[c] = (rank, kendall_tau(full, rank))

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"results": results, "ranking": full,
                                    "robustness": {c: {"ranking": r, "kendall_tau": t} for c, (r, t) in robust.items()}},
                                   indent=2), encoding="utf-8")
    write_report(results, full, robust)
    write_chart(results, full)
    for i, m in enumerate(full, 1):
        r = results[m]
        print(f"{i}. {m:5} index {r['index']:.3f}  {r['components']}  terms {r['min_terms_with_standing']}  "
              f"chain {r['chain_terms']}  top {r['top_bottleneck']}")
    print("robustness:", {c: t for c, (_, t) in robust.items()})
    print(f"-> {OUT_JSON}, {OUT_MD}, {OUT_PNG}")


if __name__ == "__main__":
    main()
