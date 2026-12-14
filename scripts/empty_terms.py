"""Empty and one-course terms inside plans: how often, and why.

    PYTHONPATH=src .venv/bin/python scripts/empty_terms.py      writes docs/analysis/empty_terms.md
                                                                 and data/processed/empty_terms_web.json

Testers said some plans show terms with no course, then a term with a single course. The pattern, in a plan's
list of terms: a term with 0 courses or exactly 1 course between the plan's first and last non-empty term (an
"interior" sparse term); a last term with exactly 1 course is counted apart ("final single"). A plan "has the
pattern" if it has at least one interior sparse term. Courses are the plan's own (required) courses; the
auto-fill suggestions are not counted.

Sources:
  - data/processed/planner_cases_e2e.json (6 plans; rebuilt here and checked identical);
  - the flowchart plans (data/processed/flowchart_check.json, 26 charts with a plan; rebuilt here from the same
    cases and checked identical);
  - a grid of students on the web planner: 8 majors x start Fall 2027 / Spring 2028 x 0-3 years of the major done
    (scripts/empty_terms.mjs, gridCourses);
  - the simulated students behind data/processed/simulation.json: simulation.json keeps only aggregates, the
    per-term course counts are in data/processed/features_<MAJOR>.csv. The cohorts are rerun here with
    prereq.analysis.simulate's own functions and the same seeds (checked identical to the CSV counts), keeping each
    student's state per term so every sparse term can be explained.

For every sparse term: the courses of the next non-empty term and every reason each could not be in the sparse
term, read from the plan (see scripts/empty_terms.mjs for the planner, sim_reasons below for the simulation). A
course of a later term with no reason at all is "movable": the scheduler could have put it in the sparse term,
which would be a planner bug. Writes docs/analysis/empty_terms.md and data/processed/empty_terms_web.json (the web
planner's cases and the harness's output for them, which tests/test_empty_terms.py checks the page against).
"""
import csv
import json
import random
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import prereq.analysis.simulate as S

ROOT = Path(__file__).resolve().parents[1]
E2E = ROOT / "data/processed/planner_cases_e2e.json"
FLOW = ROOT / "data/processed/flowchart_check.json"
SIM = ROOT / "data/processed/simulation.json"
FEATURES = ROOT / "data/processed/features_{}.csv"
HARNESS = ROOT / "scripts/empty_terms.mjs"
DOC = ROOT / "docs/analysis/empty_terms.md"
WEB_OUT = ROOT / "data/processed/empty_terms_web.json"     # the web planner's cases and plans, for tests/test_empty_terms.py
MAJORS = ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]
GRID_STARTS = ["F 2027", "SP 2028"]
TYPES = ["freshman", "transfer", "mid-degree"]
SEASON = {"F": "Fall", "SP": "Spring", "SU": "Summer"}

# Reason kinds, in the order a cause label lists them.
KINDS = ["failed-here", "standing", "prereq", "failed-prereq", "retake", "season", "coreq", "partner", "pairing", "option", "cap",
         "none"]
KIND_TEXT = {
    "failed-here": "the same course was taken and failed in that term; this is its retake (simulation)",
    "standing": "class standing not reached yet",
    "prereq": "a prerequisite is finished only in that term or later (chain)",
    "failed-prereq": "a prerequisite was failed and is not retaken yet (simulation)",
    "retake": "the course itself was failed and waits for its retake (simulation)",
    "season": "not offered in that season",
    "coreq": "a corequisite is taken later",
    "partner": "a \"Concurrent:\" partner is blocked",
    "pairing": "held back so the two capstone courses sit in consecutive terms (planner preference)",
    "option": "not on the plan yet in that term (a choose-one option changed later; simulation)",
    "cap": "unit cap",
    "none": "no constraint found: it could have gone earlier",
}


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, cwd=ROOT, **kw)


# ---------------------------------------------------------------- the web planner's plans

def planner_cases():
    cases = []
    for c in json.loads(E2E.read_text(encoding="utf-8"))["cases"]:
        cases.append({"id": c["id"], "source": "e2e", "type": "freshman" if c["standing"] == "freshman" and not c["courses"]
                      else "mid-degree", "major": c["major"], "concentration": c["concentration"], "courses": c["courses"],
                      "standing": c["standing"], "start": c["start"], "settle": True, "rule": c["rule"],
                      "expect": [t["courses"] for t in c["terms"]]})
    flow = json.loads(FLOW.read_text(encoding="utf-8"))
    for ch in flow["charts"]:
        if "plan" not in ch:
            continue
        transfer = ch["kind"] == "transfer"
        cases.append({"id": ch["file"].split("2026-28/")[1], "source": "flowchart",
                      "type": "transfer" if transfer else "freshman", "major": ch["major"],
                      "concentration": ch["concentration"], "courses": ch["panel_courses"] if transfer else [],
                      "standing": "junior" if transfer else "freshman", "start": flow["settings"]["start"],
                      "settle": False, "expect": [t["courses"] for t in ch["plan"]]})
    for m in MAJORS:
        for start in GRID_STARTS:
            for y in range(4):
                cases.append({"id": f"{m} {start} {y}y", "source": "grid", "type": "freshman" if y == 0 else "mid-degree",
                              "major": m, "concentration": None, "start": start, "progress": y, "settle": True})
    with tempfile.TemporaryDirectory() as tmp:
        cin, cout = Path(tmp) / "cases.json", Path(tmp) / "plans.json"
        cin.write_text(json.dumps(cases))
        run(["node", str(HARNESS), "--cases", str(cin), "--out", str(cout)])
        plans = json.loads(cout.read_text())
    WEB_OUT.write_text(json.dumps({"source": "scripts/empty_terms.py", "cases": cases, "plans": plans}, indent=1) + "\n",
                       encoding="utf-8")
    for p in plans:
        if "expect" in p:
            got = [t["courses"] for t in p["terms"]]
            if got != p["expect"]:
                raise SystemExit(f"{p['source']} {p['id']}: rebuilt plan differs from the stored one")
    return plans


# ---------------------------------------------------------------- the simulation

def leaves(t, out):
    if "leaf" in t:
        if t["leaf"] == "COURSE":
            out.add(t["code"])
        return out
    for a in t["args"]:
        leaves(a, out)
    return out


def blockers(state, t, have, term_of, out):
    """The leaves keeping tree t from being met (as blockers() in empty_terms.mjs)."""
    if state.satisfied(t, have):
        return out
    if "leaf" in t:
        if t["leaf"] == "COURSE":
            out["courses"].append(t["code"])
        elif t["leaf"] == "STANDING":
            out["standing"] = t["level"]
        return out
    args = state.args(t)
    if t["op"] == "AND":
        for a in args:
            blockers(state, a, have, term_of, out)
        return out

    def when(a):
        cs = leaves(a, set())
        return max([term_of.get(c, -1) for c in cs] or [-1]) if all(c in have or c in term_of for c in cs) else float("inf")
    return blockers(state, min(args, key=when), have, term_of, out)


def sim_reasons(cur, st, c, term_of, opts, partners=True):
    """Every reason course c could not be taken in the term whose start state is st."""
    R, node = [], cur.byid.get(c)
    if c in st["taken"]:                  # attempted in that very term and failed: the next term retakes it
        return [{"kind": "failed-here"}]
    if st["season"] not in S.seasons_of(node):
        R.append({"kind": "season", "offered": ", ".join(sorted(S.seasons_of(node)))})
    state = S.State(cur, st["done"], st["level"], st["season"], opts["summers"], st["earned"], st["prev"],
                    st["failed_open"])
    if c in st["failed_open"]:
        R.append({"kind": "retake"})
    t = cur.tree(c)
    if t and not state.satisfied(t):
        b = blockers(state, t, st["done"], term_of, {"courses": [], "standing": None})
        for x in b["courses"]:
            R.append({"kind": "failed-prereq" if x in st["failed_open"] else "prereq", "course": x,
                      "term": term_of.get(x)})
        if b["standing"]:
            R.append({"kind": "standing", "need": b["standing"], "have": S.LEVELS[st["level"]]})
    ct = cur.coreq(c)
    if ct:
        have = st["done"] | st["failed_open"] | set(st["taken"]) | {c}
        if not state.satisfied(ct, have):
            for x in blockers(state, ct, have, term_of, {"courses": [], "standing": None})["courses"]:
                R.append({"kind": "coreq", "course": x, "term": term_of.get(x)})
    plan = state.plan()
    if c not in plan:
        R.append({"kind": "option"})
    elif c in state.hold_back(plan):
        R.append({"kind": "pairing"})
    for s_, t_ in (cur.partner if partners else []):
        p = t_ if s_ == c else s_ if t_ == c else None
        if p and p in plan and p not in st["done"]:
            w = [r["kind"] for r in sim_reasons(cur, st, p, term_of, opts, partners=False)]
            if w:
                R.append({"kind": "partner", "course": p, "reasons": w})
    if not R:
        units = sum(S.units_of(cur.byid.get(x)) for x in st["taken"])
        if st["taken"] and units + S.units_of(node) > (opts["cap"] if st["season"] != "SU" else opts["cap"] // 2):
            R.append({"kind": "cap"})
    return R


def simulate(cur_cache, graph, programs, rates, opts):
    out = {}
    for m in MAJORS:
        cur = S.Curriculum(graph, programs[m], S.transition_only(graph))
        cur_cache[m] = cur
        crit = S.critical_set(cur)
        rng = random.Random(f"{opts['seed']}-{m}-{opts['base_pass']}")
        students = []
        for i in range(opts["cohort"]):
            st = []
            S.simulate_student(cur, crit, rates, rng, opts, None, i, states=st)
            students.append(st)
        csv_counts = defaultdict(list)
        with open(str(FEATURES).format(m), encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                csv_counts[int(row["student"])].append(int(row["taken"]))
        if any([len(s["taken"]) for s in st] != csv_counts[i] for i, st in enumerate(students)):
            raise SystemExit(f"{m}: rerun simulation differs from {FEATURES.name.format(m)}")
        det = []
        S.simulate_student(cur, crit, {}, random.Random(0), {**opts, "base_pass": 0.999999, "ability_sd": 0}, None, -1,
                           states=det)
        out[m] = {"students": students, "deterministic": det}
    return out


def sim_plan(cur, states, opts, sid):
    terms = []
    for i, s in enumerate(states):
        nxt = states[i + 1] if i + 1 < len(states) else None
        failed = [c for c in s["taken"] if nxt is not None and c in nxt["failed_open"]]
        terms.append({"label": f"term {i + 1}, {SEASON[s['season']]}", "season": s["season"], "courses": list(s["taken"]),
                      "level": S.LEVELS[s["level"]], "failed": failed})
    term_of = {}
    for i, t in enumerate(terms):
        for c in t["courses"]:
            if c not in t["failed"]:
                term_of[c] = i
    non = [i for i, t in enumerate(terms) if t["courses"]]
    sparse, movable, end = [], [], None
    if non:
        f, l = non[0], non[-1]

        def look(k, kind):
            target = l if kind == "final-single" else next(i for i in range(k + 1, len(terms)) if terms[i]["courses"])
            at = l - 1 if kind == "final-single" else k
            sparse.append({"k": k, "kind": kind, "at": at, "next": target,
                           "waiting": [{"course": c, "reasons": sim_reasons(cur, states[at], c, term_of, opts)}
                                       for c in terms[target]["courses"]]})
        for k in range(f + 1, l):
            n = len(terms[k]["courses"])
            if n == 0:
                look(k, "empty")
            elif n == 1:
                look(k, "single")
        if l > f and len(terms[l]["courses"]) == 1:
            look(l, "final-single")
        for s in sparse:                  # movable: a waiting course with no reason
            movable += [{"k": s["at"], "course": w["course"], "from": s["next"]} for w in s["waiting"] if not w["reasons"]]
    return {"id": sid, "terms": terms, "sparse": sparse, "movable": movable, "end": end}


# ---------------------------------------------------------------- counting and causes

def pattern_counts(counts):
    """The pattern on a bare list of course counts per term."""
    non = [i for i, n in enumerate(counts) if n]
    return bool(non) and any(counts[k] in (0, 1) for k in range(non[0] + 1, non[-1]))


def has(plan, kind):
    return any(s["kind"] == kind for s in plan["sparse"])


def pattern(plan):
    return has(plan, "empty") or has(plan, "single")


def kinds_of(reasons):
    return [r["kind"] for r in reasons] or ["none"]


def label(s):
    """Cause group of a sparse term: every reason kind of the courses the next non-empty term holds."""
    ks = {k for w in s["waiting"] for k in kinds_of(w["reasons"])}
    return " + ".join(k for k in KINDS if k in ks)


FAILURE = {"failed-here", "retake", "failed-prereq"}
CHAIN = {"prereq", "coreq", "partner", "option"}
PRIMARY = ["failure", "standing", "pairing", "chain + season", "chain", "season", "cap", "none"]
PRIMARY_TEXT = {
    "failure": "A failure (simulation only): the course, or one of its prerequisites, was failed and is retaken; "
               "a retake waits for the next term the course is offered.",
    "standing": "Class standing: the next course needs senior (or junior) standing, which the planner reaches only "
                "after a fixed number of terms (each fall or spring term counts 15 units, 30 per level: a freshman "
                "is a senior from term 7).",
    "pairing": "The capstone pairing: the first capstone course is held back to sit in the term right before the "
               "second (`buildPlan`, `CAPSTONE_PAIRS`); a planner preference, applied only when it does not delay "
               "graduation.",
    "chain + season": "A prerequisite chain ending in a course offered once a year: the next course needs a course "
                      "finished in (or after) the sparse term, and is not offered in that season either.",
    "chain": "A prerequisite chain: the next course needs the course taken in the one-course term (or a "
             "corequisite or \"Concurrent:\" partner that is itself waiting).",
    "season": "Offered once a year: everything the next course needs is done, but it is offered only in the other "
              "season.",
    "cap": "Unit cap: the course was ready but the earlier term was full.",
    "none": "No constraint found: the course could have gone earlier.",
}


def primary(s):
    """One cause per sparse term, by precedence: failure, standing, pairing, chain + season, chain, season, cap."""
    ks = {k for w in s["waiting"] for k in kinds_of(w["reasons"])}
    if ks & FAILURE:
        return "failure"
    if "standing" in ks:
        return "standing"
    if "pairing" in ks:
        return "pairing"
    if ks & CHAIN:
        return "chain + season" if "season" in ks else "chain"
    for g in ("season", "cap"):
        if g in ks:
            return g
    return "none"


def count_table(plans, key):
    rows = defaultdict(Counter)
    for p in plans:
        r = rows[key(p)]
        r["plans"] += 1
        r["empty"] += has(p, "empty")
        r["single"] += has(p, "single")
        r["pattern"] += pattern(p)
        r["final"] += has(p, "final-single")
        r["terms_empty"] += sum(s["kind"] == "empty" for s in p["sparse"])
        r["terms_single"] += sum(s["kind"] == "single" for s in p["sparse"])
    return rows


def reason_text(r):
    k = r["kind"]
    if k == "season":
        return f"offered {r['offered']} only" if r.get("offered") else "not offered"
    if k in ("prereq", "failed-prereq"):
        when = f" (finished in term {r['term'] + 1})" if r.get("term") is not None else " (not finished in the plan)"
        return f"needs {r['course']}{when}" + (", failed earlier" if k == "failed-prereq" else "")
    if k == "standing":
        return f"needs {r['need']} standing (student is {r['have']})"
    if k == "coreq":
        return f"corequisite {r['course']} taken later"
    if k == "partner":
        return f"partner {r['course']} blocked ({', '.join(r['reasons'])})"
    if k == "pairing":
        return "held for the capstone pairing"
    return KIND_TEXT[k]


# ---------------------------------------------------------------- the report

def md_counts(L, title, plans, key, order):
    rows = count_table(plans, key)
    L += [f"**{title}**", "",
          "| Group | Plans | With the pattern | With an empty interior term | With a 1-course interior term | Empty interior terms | 1-course interior terms | Last term with 1 course |",
          "|---|---|---|---|---|---|---|---|"]
    tot = Counter()
    for g in order:
        if g not in rows:
            continue
        r = rows[g]
        tot.update(r)
        L.append(f"| {g} | {r['plans']} | {r['pattern']} | {r['empty']} | {r['single']} | {r['terms_empty']} | {r['terms_single']} | {r['final']} |")
    L.append(f"| all | {tot['plans']} | {tot['pattern']} | {tot['empty']} | {tot['single']} | {tot['terms_empty']} | {tot['terms_single']} | {tot['final']} |")
    L.append("")


def md_primary(L, title, plans):
    by = defaultdict(Counter)
    for p in plans:
        for s in p["sparse"]:
            by[primary(s)][s["kind"]] += 1
    L += [f"**{title}**", "", "| Cause | Empty interior terms | 1-course interior terms | Last term with 1 course |",
          "|---|---|---|---|"]
    tot = Counter()
    for g in PRIMARY:
        if g in by:
            c = by[g]
            tot.update(c)
            L.append(f"| {g} | {c['empty']} | {c['single']} | {c['final-single']} |")
    L += [f"| all | {tot['empty']} | {tot['single']} | {tot['final-single']} |", ""]
    return by


def md_causes(L, title, plans):
    by = defaultdict(Counter)
    course_kinds = Counter()
    for p in plans:
        for s in p["sparse"]:
            by[label(s)][s["kind"]] += 1
            for w in s["waiting"]:
                for k in set(kinds_of(w["reasons"])):
                    course_kinds[(s["kind"] != "final-single", k)] += 1
    L += [f"**{title}**", "", "| Reason kinds (all reasons of the next term's courses) | Empty interior terms | 1-course interior terms | Last term with 1 course |", "|---|---|---|---|"]
    for g, c in sorted(by.items(), key=lambda kv: (-(kv[1]["empty"] + kv[1]["single"]), -kv[1]["final-single"], kv[0])):
        L.append(f"| {g} | {c['empty']} | {c['single']} | {c['final-single']} |")
    L += ["", "Reason kinds over the waiting courses of interior sparse terms (a course with several reasons counts in each):", ""]
    L += ["| Reason | Waiting courses |", "|---|---|"]
    for k in KINDS:
        if course_kinds[(True, k)]:
            L.append(f"| {k}: {KIND_TEXT[k]} | {course_kinds[(True, k)]} |")
    L.append("")
    return by


def md_example(L, p, s, src):
    terms = p["terms"]
    head = (f"{src} `{p['id']}`" + (f", {p['major']}" if p.get("major") else "")
            + (f", start {p['start']}" if p.get("start") else "")
            + (f", {len(p['courses'])} courses done, {p['standing']}" if p.get("courses") is not None else ""))
    L += [head + f": sparse term {s['k'] + 1} ({s['kind']}).", "",
          "| Term | Standing at start | Courses |", "|---|---|---|"]
    for i, t in enumerate(terms):
        cs = ", ".join(c + (" (failed)" if c in t.get("failed", []) else "") for c in t["courses"]) or "(none)"
        mark = " **<-**" if i == s["k"] else ""
        L.append(f"| {i + 1}. {t['label']}{mark} | {t['level']} | {cs} |")
    L += ["", f"Waiting in term {s['next'] + 1}, checked against term {s['at'] + 1}:", ""]
    for w in s["waiting"]:
        L.append(f"- {w['course']}: " + ("; ".join(reason_text(r) for r in w["reasons"]) or KIND_TEXT["none"]) + ".")
    L.append("")


def main():
    graph = S.load_graph(S.GRAPH)
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    rates = json.loads(S.PASS_RATES.read_text(encoding="utf-8")) if S.PASS_RATES.exists() else {}
    sim_opts = json.loads(SIM.read_text(encoding="utf-8"))["options"]
    opts = S.default_opts(cohort=sim_opts["cohort"], base_pass=sim_opts["base_pass"], ability_sd=sim_opts["ability_sd"],
                          cap=sim_opts["cap"], summers=sim_opts["summers"], seed=sim_opts["seed"])

    web = planner_cases()
    curs = {}
    sims = simulate(curs, graph, programs, rates, opts)
    sim_plans, det_plans = [], []
    for m in MAJORS:
        for i, st in enumerate(sims[m]["students"]):
            p = sim_plan(curs[m], st, opts, f"{m} student {i}")
            p.update(major=m, type="freshman", source="simulation")
            sim_plans.append(p)
        p = sim_plan(curs[m], sims[m]["deterministic"], opts, f"{m} deterministic")
        p.update(major=m, type="freshman", source="simulation (everyone passes)")
        det_plans.append(p)

    L = ["# Empty and one-course terms in plans", "",
         "Generated by `scripts/empty_terms.py` (with `scripts/empty_terms.mjs`); do not edit by hand. Rerun: "
         "`PYTHONPATH=src .venv/bin/python scripts/empty_terms.py`.", "",
         "Testers said some plans show terms with no course, then a term with a single course. Pattern searched for: "
         "a term with 0 courses or exactly 1 course between a plan's first and last non-empty term (an *interior* "
         "sparse term). A plan *has the pattern* if it has at least one. A last term with exactly 1 course is "
         "counted apart. Courses are the plan's required courses (the auto-fill suggestions are not counted). All "
         "plans use a 16-unit cap and no summers.", "",
         "## Sources", "",
         f"- `data/processed/planner_cases_e2e.json`: {sum(p['source'] == 'e2e' for p in web)} plans, rebuilt with the "
         "planner and checked identical.",
         f"- The flowchart plans (`data/processed/flowchart_check.json`): {sum(p['source'] == 'flowchart' for p in web)} "
         "charts with a plan, rebuilt from the same cases (4-year: freshman with no courses; transfer: junior with the "
         "chart's transfer panel done; Fall 2026) and checked identical.",
         f"- A grid on the web planner's `buildPlan`: {sum(p['source'] == 'grid' for p in web)} students, the 8 majors "
         "(no concentration) x start Fall 2027 / Spring 2028 x 0, 1, 2, 3 years of the major done. *n years done*: "
         "the courses the freshman plan schedules, walked in catalog order (requirement groups and options as "
         "`requirements_data.js` lists them), taking each course whose prerequisites are already taken (class "
         "standing of year n-1), with its \"Concurrent:\" partners and corequisites, until n/4 of the plan's units; "
         "standing freshman, sophomore, junior, senior for 0-3 years.",
         f"- The simulated students: `data/processed/simulation.json` keeps only aggregates; the per-term course counts "
         f"are in `data/processed/features_<MAJOR>.csv` ({opts['cohort']} students per major, all freshmen from a Fall "
         f"start, pass rate {opts['base_pass']}, seed {opts['seed']}). Rerun here with `prereq.analysis.simulate`'s "
         "functions and the same seeds (identical to the CSV counts) to keep each student's state per term. Also the "
         "simulation's deterministic student (everyone passes) per major.", "",
         "Student types: *freshman* (no courses), *transfer* (the flowchart transfer cases), *mid-degree* (the CS "
         "sample student, grid students with 1-3 years done).", "",
         "## Counts", ""]
    head_at = len(L) - 2                  # the summary goes before "## Counts"
    md_counts(L, "Web planner, by source and type", web, lambda p: f"{p['source']}, {p['type']}",
              [f"{s}, {t}" for s in ("e2e", "flowchart", "grid") for t in TYPES])
    md_counts(L, "Web planner, by major (all sources)", web, lambda p: p["major"], MAJORS)
    md_counts(L, "Grid only, by major and years done", [p for p in web if p["source"] == "grid"],
              lambda p: f"{p['major']} {p['progress']}y", [f"{m} {y}y" for m in MAJORS for y in range(4)])
    md_counts(L, "Simulation (all freshmen), by major", sim_plans, lambda p: p["major"], MAJORS)
    md_counts(L, "Simulation, deterministic student (everyone passes), by major", det_plans, lambda p: p["major"], MAJORS)

    L += ["## Causes", "",
          "For each sparse term: the courses of the next non-empty term (for a last term with 1 course: that course, "
          "checked one term earlier), and every reason each could not be in the sparse term, read from the plan: "
          "the season it is offered, prerequisites not finished before that term (and the term the plan finishes "
          "them), class standing as the planner counts it, a corequisite taken later, the capstone pairing, a "
          "blocked \"Concurrent:\" partner, the unit cap; in the simulation also failures and retakes. Each sparse "
          "term gets one cause, the first that applies in this order:", ""]
    for g in PRIMARY:
        L.append(f"- **{g}**: {PRIMARY_TEXT[g]}")
    L.append("")
    web_by = md_primary(L, "Web planner (all sources)", web)
    md_primary(L, "Web planner, freshman plans only (e2e, flowchart 4-year, grid 0 years)", [p for p in web if p["type"] == "freshman"])
    det_by = md_primary(L, "Simulation, deterministic student (everyone passes)", det_plans)
    sim_by = md_primary(L, "Simulation (with failures)", sim_plans)
    L += ["The full combination of reasons behind each cause is in the appendix.", ""]

    L += ["## One worked example per cause", "",
          "The first case found, web planner first. **<-** marks the sparse term; standing is the planner's (or the "
          "simulation's) at the start of the term.", ""]
    for g in PRIMARY:
        ex = None
        web_first = sorted(web, key=lambda p: p["type"] != "freshman")      # freshman plans first (stable)
        for src, plans in (("Web planner", web_first), ("Simulation (everyone passes)", det_plans), ("Simulation", sim_plans)):
            for p in plans:
                for s_ in p["sparse"]:
                    if s_["kind"] != "final-single" and primary(s_) == g:
                        ex = (src + (f" ({p['source']})" if src == "Web planner" else ""), p, s_)
                        break
                if ex:
                    break
            if ex:
                break
        if ex:
            L += [f"### {g}", ""]
            md_example(L, ex[1], ex[2], ex[0])

    # Does the pattern lengthen the plan, and is the empty time really empty?
    pat = [p for p in web if pattern(p)]
    ends = Counter(primary(p["end"]) if p["end"] else "none" for p in pat)
    counts = lambda p: [len(t["courses"]) for t in p["terms"]]
    moved = [p for p in web if p["noPairing"] != counts(p)]
    adds = sum(1 for p in moved if pattern(p) and not pattern_counts(p["noPairing"]))
    removes = sum(1 for p in moved if not pattern(p) and pattern_counts(p["noPairing"]))
    longer = sum(1 for p in moved if len(counts(p)) != len(p["noPairing"]))
    fresh = [p for p in pat if p["type"] == "freshman"]
    lengths = Counter(len(p["terms"]) for p in fresh)
    over = [p for p in fresh if len(p["terms"]) > 8]
    fill = []
    for p in fresh:
        if not p.get("catalogTotal"):
            continue
        sched = sum(t["units"] for t in p["terms"])
        sparse_room = sum(p["terms"][s_["k"]]["cap"] - p["terms"][s_["k"]]["units"] for s_ in p["sparse"]
                          if s_["kind"] in ("empty", "single"))
        left = p["catalogTotal"]["min"] - sched - p["doneUnits"]
        fill.append((p, sched, sparse_room, left))
    fits = sum(1 for _, _, room, left in fill if left >= room)
    L += ["## Does the pattern make the estimate longer?", "",
          f"Of the {len(pat)} web-planner plans with the pattern, the last term's courses could not move one term "
          "earlier because of: " + ", ".join(f"{g} {ends[g]}" for g in PRIMARY if ends[g]) + ". So the plan's end is "
          "set by a real constraint (as the planner models it), and the sparse terms sit before that end: they "
          "do not add terms by themselves.",
          "",
          f"Freshman plans with the pattern have " + ", ".join(f"{n} terms: {k}" for n, k in sorted(lengths.items()))
          + " (8 terms = four years)." + "".join(
              f" Longer than 8: {p['source']} `{p['id']}` ({len(p['terms'])} terms; last courses: "
              + "; ".join(f"{w['course']}: " + ", ".join(reason_text(r) for r in w["reasons"]) for w in p["end"]["waiting"])
              + f", checked against term {p['end']['k']}; " + "; ".join(
                  f"term {s_['k'] + 1} ({s_['kind']}) waits for " + ", ".join(
                      f"{w['course']} ({', '.join(reason_text(r) for r in w['reasons'])})" for w in s_["waiting"])
                  for s_ in p["sparse"] if s_["kind"] != "final-single") + ")." for p in over),
          "",
          f"The capstone pairing changes the per-term course counts of {len(moved)} of the {len(web)} web-planner "
          f"plans (compared with `schedulePlan` alone, the same plan without the pairing): it adds the pattern to {adds}, "
          f"removes it from {removes}, and changes the number of terms of {longer}. It moves where the sparse term falls:",
          ""]
    L += ["| Plan | Courses per term | Without the pairing |", "|---|---|---|"]
    L += [f"| {p['source']} `{p['id']}` | {' '.join(map(str, counts(p)))} | {' '.join(map(str, p['noPairing']))} |" for p in moved]
    L += ["",
          "The plan lists only the degree's required courses: general education and free electives are not "
          "scheduled, and class standing assumes every term is full (`schedulePlan`: \"Each term is assumed full: "
          "required courses plus GE/electives up to the cap\"). For each freshman plan with the pattern (nothing done "
          "yet, so the figure is exact), the catalog total minus the units scheduled is what the student still has "
          f"to place: in {fits} of {len(fill)} plans it is at least the free room in the sparse terms, so the "
          "\"empty\" terms are where general education and electives would go, not time off. (For transfer and "
          "mid-degree students the general education already done is not known, so they are left out.)",
          ""]
    L += ["| Plan | Terms (courses per term) | Units scheduled | Catalog total (min) | Units still to place | Free room in sparse terms |",
          "|---|---|---|---|---|---|"]
    for p, sched, room, left in fill:
        L.append(f"| {p['source']} `{p['id']}` | {' '.join(str(len(t['courses'])) for t in p['terms'])} | {sched} | "
                 f"{p['catalogTotal']['min']} | {left} | {room} |")
    L.append("")

    movable = [(p, m) for p in web + det_plans + sim_plans for m in p["movable"]]
    L += ["## Planner bug or real constraint?", ""]
    if not movable:
        L.append("No case looks like a scheduler bug. In the web planner's plans, no course of any later term could "
                 "have been placed in a sparse term (prerequisites finished, standing reached, offered that season, "
                 "corequisites and \"Concurrent:\" partners available, room under the cap); in the simulation, every "
                 "course of the next non-empty term has a reason. The capstone pairing is the only planner choice "
                 "involved, and it is a stated preference that never lengthens a plan.")
    else:
        L.append(f"{len(movable)} waiting courses have no reason found (they could have gone earlier):")
        L.append("")
        for p, m in movable[:40]:
            L.append(f"- {p.get('source')} `{p['id']}`: {m['course']} (term {m['from'] + 1}) could go in term {m['k'] + 1}.")
    L += ["", "## Assumptions behind the constraints", "",
          "- Class standing is counted, not read: each fall or spring term adds 15 units toward standing whatever is "
          "taken, 30 units per level, and a student starts at the beginning of the level entered (a sophomore with 55 "
          "units counts as 30). Senior standing therefore arrives in term 7 for a freshman (and the count reads \"graduate\" after 8 terms, as in a 9-term plan above; no course needs it). Senior-standing "
          "capstones (CSC 4460, CSC 4161, CPE 4460, ...) are the main source of empty terms; a student with AP or "
          "transfer units, or more units than the level's start, would reach standing earlier than the plan shows.",
          "- Offerings are the catalog's term field (`F`, `SP`); a course with no term or \"TBD\" counts as offered "
          "in both.",
          "- The grid's \"n years done\" follows catalog listing order, which lists the major's own courses before "
          "support courses: a grid student can have an upper-division course done before a lower-division math "
          "course. Grid results are for coverage of start terms and progress, not typical transcripts.",
          ""]

    L += ["## Appendix: full reason combinations", ""]
    md_causes(L, "Web planner (all sources)", web)
    md_causes(L, "Simulation, deterministic student", det_plans)
    md_causes(L, "Simulation (with failures)", sim_plans)

    # summary, computed
    cnt = lambda ps: (sum(pattern(p) for p in ps), len(ps))
    by_type = {t: cnt([p for p in web if p["type"] == t]) for t in TYPES}
    top = sorted(((g, c["empty"] + c["single"]) for g, c in web_by.items()), key=lambda x: -x[1])
    stop = sorted(((g, c["empty"] + c["single"]) for g, c in sim_by.items()), key=lambda x: -x[1])
    summ = ["## Summary", "",
            f"- Web planner: {cnt(web)[0]} of {cnt(web)[1]} plans have the pattern ("
            + "; ".join(f"{t} {a} of {b}" for t, (a, b) in by_type.items()) + "). "
            f"Interior sparse terms: {sum(c['empty'] for c in web_by.values())} empty, "
            f"{sum(c['single'] for c in web_by.values())} with one course.",
            f"- Simulation: {cnt(sim_plans)[0]} of {cnt(sim_plans)[1]} simulated freshmen; the deterministic student "
            f"(everyone passes) in {cnt(det_plans)[0]} of {cnt(det_plans)[1]} majors.",
            "- Causes of the web planner's interior sparse terms: " + ", ".join(f"{g} {n}" for g, n in top) + ".",
            "- Causes in the simulation: " + ", ".join(f"{g} {n}" for g, n in stop if n) + ".",
            "- Planner bug: " + ("none found." if not movable else f"{len(movable)} courses could have gone earlier (see below)."),
            ""]
    L[head_at:head_at] = summ
    DOC.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("->", DOC.relative_to(ROOT))


if __name__ == "__main__":
    sys.exit(main())
