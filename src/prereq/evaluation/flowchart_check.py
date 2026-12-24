"""Our plans against the example flowcharts published by Cal Poly College of Engineering Student Services
(2026-2028 semester catalog), and those flowcharts against our prerequisite data.

    PYTHONPATH=src .venv/bin/python -m prereq.evaluation.flowchart_check

The charts are not official plans: each is headed "THIS IS AN UNOFFICIAL EXAMPLE" (three transfer charts: "THIS IS
AN EXAMPLE") and its note says it is "an example and not a template of your individualized plan". Each chart's own
two lines are in its JSON ("heading", "note") and quoted in data/raw/flowcharts/2026-28/SOURCE.md.

Inputs: the 28 hand transcriptions in data/raw/flowcharts/2026-28 (one JSON next to each image), graph.json,
programs.json, and the planner itself (scripts/flowchart_plans.mjs runs web/index.html's buildPlan in Node).
Outputs: data/processed/flowchart_check.json and docs/analysis/flowchart_check.md (generated from the JSON).

Settings: a 4-year chart is a freshman from Fall 2026 with no courses; a transfer chart is a junior from Fall 2026
with the chart's "potential transfer credit" panel entered as completed. That is our assumption: the panel says
these are courses "you may have transfer credit for". For a choice in the panel we take the option the chart
needs (a course leaf in the prerequisite or corequisite of a course on the chart or already taken from the panel);
when none is implied, the first option. Every pick is listed. All plans: cap 16, no summers, auto-fill off.

Metrics (mapped charts):
  a. validity, both must be 0: (i) our plan checked here, independently of the planner's code, for prerequisites,
     corequisites, standing, offering, the unit cap and "concurrent" bundles; (ii) order: no pair of courses that a
     prerequisite edge links and that is on both the plan and the chart is in the opposite order to the chart.
  b. reverse check (all 28 charts): each chart course placed before our prerequisite, corequisite, standing or
     offering data allows, with the catalog clause.
  c. coverage of the chart's course slots, one reason per difference, both ways.
  d. term shift (plan term minus chart term) for courses on both: distribution, mean, share earlier/same/later.
  e. total terms and units per term, plan against chart.

Rules shared with the planner and the analyses (consent, "<Name> major", usable either/or options, bundles,
standing at 15 units a term) are read from prereq.analysis.choice or re-implemented here from the definitions in
docs/dev/handoff.md; nothing in the planner or the analyses changes.
"""
import json
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from prereq.analysis import choice
from prereq.graph import build as B

CHARTS = Path("data/raw/flowcharts/2026-28")
GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")
CLAUSES = Path("data/interim/courses_clauses.json")
OUT = Path("data/processed/flowchart_check.json")
DOC = Path("docs/analysis/flowchart_check.md")
SCRIPT = Path("scripts/flowchart_plans.mjs")

START = "F 2026"
CAP = 16
LEVELS = ["freshman", "sophomore", "junior", "senior", "graduate"]
PUBLISHER = "example flowcharts published by Cal Poly College of Engineering Student Services (2026-2028 semester catalog)"
FULL_CHECK = ["4-Year/CSC/csc-general.json", "4-Year/CSC/csc-aiml.json"]
SAMPLE_SEED = 2026
# Checked in full after the sample was drawn: every term checked by the second reader and confirmed by the author
# (2026-12-09). Kept out of FULL_CHECK, which decides the draw: adding a file there would change the other samples.
FULL_CHECK_LATER = ["4-Year/EE/ee-power.json"]
# The author's result for the 26 sampled terms (after a first pass by a second reader), recorded 2026-12-09.
# A list of corrections, or [] for none.
SAMPLED_RESULT = []


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def charts():
    return [(str(p.relative_to(CHARTS)), load(p)) for p in sorted(CHARTS.rglob("*.json"))]


def sampled_terms():
    """The terms checked by hand: every term of FULL_CHECK, and one term per other file, drawn with
    random.Random(SAMPLE_SEED) over the files in sorted path order (as printed for the check)."""
    import random
    rng = random.Random(SAMPLE_SEED)
    out = {f: list(range(len(load(CHARTS / f)["terms"]))) for f in FULL_CHECK}
    for f, d in charts():
        if f not in FULL_CHECK:
            out[f] = [rng.randrange(len(d["terms"]))]
    return out


def checked_terms():
    """Every term checked against the images: the sample (sampled_terms) and every term of FULL_CHECK_LATER."""
    out = sampled_terms()
    for f in FULL_CHECK_LATER:
        out[f] = list(range(len(load(CHARTS / f)["terms"])))
    return out


# ---------------------------------------------------------------- codes and the graph

def aliases():
    """Cross-listed codes to our graph id ("CPE 2050" -> "CSC 2050"), as prereq.graph.build makes them."""
    return B.crosslist_aliases(load(CLAUSES))


def resolver(nodes, alias):
    def resolve(printed):
        """A code as printed on a chart ("CSC/CPE 2050", "STAT 3210") to our graph id; unknown codes stay as printed."""
        m = re.fullmatch(r"((?:[A-Z]{2,4}/)*[A-Z]{2,4}) (\d{4}[A-Z]?)", printed)
        if not m:
            return printed
        cands = [alias.get(f"{p} {m.group(2)}", f"{p} {m.group(2)}") for p in m.group(1).split("/")]
        return next((c for c in cands if c in nodes and nodes[c].get("kind") == "catalog"), cands[0])
    return resolve


def term_index(t):
    return (t["year"] - 1) * 2 + (0 if t["season"] == "F" else 1)


def lo(u):
    if u is None:
        return 0
    if isinstance(u, list):
        return sum(lo(x) for x in u)
    return int(str(u).split("-")[0])


def hi(u):
    if u is None:
        return 0
    if isinstance(u, list):
        return sum(hi(x) for x in u)
    return int(str(u).split("-")[-1])


def slot_options(slot, resolve):
    """A course or choice slot as a list of options, each a list of our ids; [] for GE and elective slots."""
    if slot["type"] == "course":
        return [[resolve(c) for c in slot["codes"]]]
    if slot["type"] in ("choice", "senior_project_choice"):
        return [[resolve(c) for c in opt] for opt in slot["options"]]
    return []


def clean(text):
    return re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s+", " ", (text or "").replace("\u00a0", " "))).strip() or None


class Rules:
    """Prerequisite logic with the planner's rules, on graph.json resolved for one major."""

    COREQ_TEXT = None

    def __init__(self, major_name):
        if Rules.COREQ_TEXT is None:
            Rules.COREQ_TEXT = {r["code"]: clean(r["clauses"].get("coreq")) for r in load(CLAUSES)}
        g = choice.with_major(choice.load_graph(GRAPH), major_name)
        self.nodes = {n["id"]: n for n in g["nodes"]}
        self.concurrent = choice.concurrent_partner(g)
        self.prereq_edges = [(e["source"], e["target"]) for e in g["edges"] if e["type"] == "prereq"]
        placement = lambda t: t.get("leaf") == "PLACEMENT" if "leaf" in t else all(placement(a) for a in t["args"])
        self.bridge = {i for i, n in self.nodes.items() if n.get("kind") == "catalog" and
                       re.match(r"bridge", n.get("title") or "", re.I) and n.get("tree") and placement(n["tree"])}

    def catalog(self, c):
        return c in self.nodes and self.nodes[c].get("kind") == "catalog"

    def usable(self, a, done):
        if a.get("leaf") == "CONSENT":
            return False
        if a.get("leaf") == "COURSE":
            c = a["code"]
            if (not self.catalog(c) or c in self.bridge) and c not in done:
                return False
        return True

    def args(self, t, done):
        if t["op"] == "OR" and any(self.usable(a, done) for a in t["args"]):
            return [a for a in t["args"] if self.usable(a, done)]
        return t["args"]

    def sat(self, t, done, level):
        """Unparsed leaves (OTHER, GE, PLACEMENT, CONSENT, ...) count as met, as in the planner."""
        if not t:
            return True
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                return t["code"] in done
            if t["leaf"] == "STANDING":
                return level >= LEVELS.index(t["level"])
            return True
        parts = [self.sat(a, done, level) for a in self.args(t, done)]
        return all(parts) if t["op"] == "AND" else any(parts)

    def unmet(self, t, done, level):
        """The parts of t that are not met, as text: every unmet branch of an AND, an unmet OR whole."""
        if self.sat(t, done, level):
            return []
        if "leaf" in t:
            return [t["code"] if t["leaf"] == "COURSE" else f"{t['level']} standing"]
        if t["op"] == "AND":
            return [x for a in self.args(t, done) for x in self.unmet(a, done, level)]
        alts = [" + ".join(self.unmet(a, done, level)) for a in self.args(t, done)]
        return ["one of: " + " | ".join(alts)]

    def leaves(self, t, kind):
        if not t:
            return []
        if "leaf" in t:
            return [t] if t["leaf"] == kind else []
        return [x for a in t["args"] for x in self.leaves(a, kind)]

    def seasons(self, c):
        n = self.nodes.get(c) or {}
        s = [x.strip() for x in (n.get("term") or "").split(",") if x.strip() in ("F", "SP", "SU")]
        return s or ["F", "SP"]

    def units(self, c):
        n = self.nodes.get(c)
        m = n and re.search(r"\d+", n.get("units") or "")
        return int(m.group(0)) if m else None


# ---------------------------------------------------------------- transfer panel

def panel_courses(chart, resolve, rules):
    """The panel's courses entered as completed, and each choice pick with its reason."""
    plan_codes = {c for t in chart["terms"] for s in t["slots"] for o in slot_options(s, resolve) for c in o}
    fixed, choices = [], []
    for s in chart.get("transfer_credit", []):
        opts = slot_options(s, resolve)
        if s["type"] == "course":
            fixed += opts[0]
        elif opts:
            choices.append((s, opts))
    picks, taken = [], list(fixed)
    for s, opts in choices:
        need = {}
        for c in sorted(plan_codes | set(taken)):
            n = rules.nodes.get(c) or {}
            for t in (n.get("tree"), n.get("coreq")):
                for leaf in rules.leaves(t, "COURSE"):
                    need.setdefault(leaf["code"], c)
        implied = [o for o in opts if all(c in need for c in o)]
        pick = implied[0] if implied else opts[0]
        reason = (f"needed by {need[pick[0]]}" if implied else "none implied: first option")
        picks.append({"slot": s.get("label"), "options": [" & ".join(o) for o in opts], "picked": " & ".join(pick),
                      "reason": reason})
        taken += [c for c in pick if rules.catalog(c)]
    return [c for c in taken if rules.catalog(c)], picks


# ---------------------------------------------------------------- the plans

def plan_cases(items):
    cases = [{"id": f, "major": d["major"], "concentration": d["concentration"], "courses": courses,
              "standing": "junior" if d["kind"] == "transfer" else "freshman", "start": START}
             for f, d, courses in items]
    with tempfile.TemporaryDirectory() as tmp:
        cin, cout = Path(tmp) / "cases.json", Path(tmp) / "plans.json"
        cin.write_text(json.dumps(cases))
        subprocess.run(["node", str(SCRIPT), "--cases", str(cin), "--out", str(cout)], check=True)
        return {p["id"]: p for p in load(cout)}


# ---------------------------------------------------------------- (a) validity

def validity(plan, rules):
    """Our plan, checked independently of the planner's code. Every violation, by kind."""
    out = []
    done = set(plan["courses"])
    level, earned = LEVELS.index(plan["standing"]), 0
    on_plan = {c for t in plan["terms"] for c in t["courses"]}
    seen = set()
    for k, t in enumerate(plan["terms"]):
        here = set(t["courses"])
        units = 0
        for c in t["courses"]:
            n = rules.nodes.get(c) or {}
            u = rules.units(c)
            units += u if u is not None else plan["units"][c]
            if c in seen or c in plan["courses"]:
                out.append({"kind": "repeat", "term": t["label"], "course": c})
            if t["season"] not in rules.seasons(c):
                out.append({"kind": "offering", "term": t["label"], "course": c, "offered": rules.seasons(c)})
            if not rules.sat(n.get("tree"), done, level):
                kind = "standing" if rules.sat(n.get("tree"), done, len(LEVELS) - 1) else "prerequisite"
                out.append({"kind": kind, "term": t["label"], "course": c, "unmet": rules.unmet(n.get("tree"), done, level),
                            "clause": n.get("prereq_text")})
            if not rules.sat(n.get("coreq"), done | here, level):
                out.append({"kind": "corequisite", "term": t["label"], "course": c,
                            "unmet": rules.unmet(n.get("coreq"), done | here, level)})
            for a, b in rules.concurrent:
                if c == a and b in on_plan and b not in here:
                    out.append({"kind": "bundle", "term": t["label"], "course": c, "partner": b})
        if units != t["units"]:
            out.append({"kind": "units", "term": t["label"], "ours": units, "planner": t["units"]})
        if units > t["cap"]:
            out.append({"kind": "cap", "term": t["label"], "units": units, "cap": t["cap"]})
        seen |= here
        done |= here
        earned += min(t["cap"], 15)
        while earned >= 30 and level < len(LEVELS) - 1:
            earned -= 30
            level += 1
    for c in plan["unscheduled"]:
        out.append({"kind": "unscheduled", "course": c})
    return out


def order_violations(plan_at, chart_at, rules):
    """Pairs linked by a prerequisite edge, on both, in the opposite order on the plan to the chart."""
    out = []
    for a, b in rules.prereq_edges:
        if a in plan_at and b in plan_at and a in chart_at and b in chart_at:
            if (plan_at[a] - plan_at[b]) * (chart_at[a] - chart_at[b]) < 0:
                out.append({"prerequisite": a, "course": b, "plan": [plan_at[a], plan_at[b]],
                            "chart": [chart_at[a], chart_at[b]]})
    return out


# ---------------------------------------------------------------- (b) reverse check

def reverse_check(chart, resolve, rules, panel):
    """Each chart course placed before our data allows. A choice slot is checked per option: "all options" when no
    option can go there, "some options" when only some cannot. Earlier choice slots count with every option
    (the most favourable reading of the chart)."""
    findings, unparsed = [], []
    terms = sorted(chart["terms"], key=term_index)
    level0 = LEVELS.index("junior" if chart["kind"] == "transfer" else "freshman")
    done, earned = set(panel), 0
    season = lambda k: "F" if k % 2 == 0 else "SP"
    for t in terms:
        k = term_index(t)
        level = min(level0 + earned // 30, len(LEVELS) - 1)
        here = {c for s in t["slots"] for o in slot_options(s, resolve) for c in o}
        for s in t["slots"]:
            opts = slot_options(s, resolve)
            if not opts:
                continue
            per_opt = []
            for o in opts:
                problems = []
                for c in o:
                    if not rules.catalog(c):
                        problems.append({"course": c, "check": "unknown", "detail": "not a course in our catalog data"})
                        continue
                    n = rules.nodes[c]
                    if season(k) not in rules.seasons(c):
                        problems.append({"course": c, "check": "offering",
                                         "detail": f"offered {', '.join(rules.seasons(c))}; the chart has it in {season(k)}"})
                    if not rules.sat(n.get("tree"), done, level):
                        miss = rules.unmet(n.get("tree"), done, level)
                        kind = "standing" if rules.sat(n.get("tree"), done, len(LEVELS) - 1) else "prerequisite"
                        problems.append({"course": c, "check": kind, "unmet": miss, "clause": n.get("prereq_text"),
                                         "where": where(miss, terms, k, resolve), "level": LEVELS[level]})
                    if not rules.sat(n.get("coreq"), done | here, level):
                        miss = rules.unmet(n.get("coreq"), done | here, level)
                        problems.append({"course": c, "check": "corequisite", "unmet": miss,
                                         "clause": Rules.COREQ_TEXT.get(c), "where": where(miss, terms, k, resolve)})
                    for leaf in rules.leaves(n.get("tree"), "OTHER") + rules.leaves(n.get("coreq"), "OTHER"):
                        unparsed.append({"term": label(t), "course": c, "text": leaf.get("text")})
                per_opt.append(problems)
            bad = [p for p in per_opt if p]
            if bad:
                findings.append({"term": label(t), "slot": slot_text(s), "options": len(opts),
                                 "scope": "all options" if len(bad) == len(opts) else "some options",
                                 "problems": [x for p in bad for x in p]})
        done |= here
        earned += lo(t["units"])
    return findings, unparsed


def where(miss, terms, k, resolve):
    """For each course named in the unmet parts: where the chart has it (later term, same term, not on the chart)."""
    at = {}
    for t in terms:
        for s in t["slots"]:
            for o in slot_options(s, resolve):
                for c in o:
                    at.setdefault(c, term_index(t))
    out = {}
    for m in miss:
        for c in re.findall(r"[A-Z]{2,4} \d{3,4}[A-Z]?", m):
            out[c] = ("not on the chart" if c not in at else "same term" if at[c] == k
                      else "later term" if at[c] > k else "earlier term")
    return out


# Our reading of each kind of reverse-check finding: a judgment, not data. Keyed by (course, check).
JUDGMENT = {
    ("MCRO 2221", "prerequisite"): "chart and catalog disagree for one option: the chart offers MCRO 2221 in the first "
        "term, and the catalog asks for a CHEM course the CPE charts do not have; the other options are fine",
    ("STAT 3310", "prerequisite"): "chart and catalog disagree for one option: STAT 3310 needs MATH 1265 or MATH 2263, "
        "which these charts do not have; STAT 3210 is fine",
    ("STAT 3310", "corequisite"): "chart and catalog disagree for one option: STAT 3310 has the corequisite EE 2328, "
        "which this chart has later or not at all; STAT 3210 is fine",
    ("WGQS 3351", "offering"): "offering: the catalog lists WGQS 3351 for spring only; WGQS 3350 is fine in fall",
    ("CPE 4280", "offering"): "offering: the catalog lists CPE 4280 for spring only; the other options are fine",
    ("IME 1149", "offering"): "offering: the catalog lists IME 1149 for spring only; IME 1141 and IME 1142 are fine",
    ("EE 2328", "corequisite"): "probably met on the chart: the corequisite MATH 2341 can be the chart's \"Linear "
        "Algebra & Differential Equations Elective\" (an elective slot, which this check cannot read as a course)",
    ("PHIL 3323", "standing"): "standing counted from the chart's own printed units (57 before Year 3 Fall); a "
        "student with 3 more units is a junior; the chart's GE double counting keeps its printed totals low",
    ("CPE 4460", "standing"): "standing counted from the chart's own printed units from junior standing (28 after "
        "two terms); a transfer student with more units is a senior; our assumption of junior standing decides it",
    ("ME 3302", "prerequisite"): "our parser error: \"ME 211 and CE 204 or ME 2204 and ME 2210, or ENGR 2211\" is "
        "read as AND(ME 211, CE 204 or ME 2204, ME 2210) or ENGR 2211; the intended reading, (ME 211 and CE 204) or "
        "(ME 2204 and ME 2210) or ENGR 2211, is met on this chart (ME 2210 from the panel, ME 2204 in Year 1 Fall). "
        "Not fixed here (no parser change on this branch)",
}


def label(t):
    return f"Y{t['year']} {'Fall' if t['season'] == 'F' else 'Spring'}"


def slot_text(s):
    if s["type"] == "course":
        return " & ".join(s["codes"])
    if s["type"] in ("choice", "senior_project_choice"):
        return "one of " + " / ".join(" & ".join(o) for o in s["options"])
    return s.get("label") or s.get("area")


# ---------------------------------------------------------------- (c) coverage, (d) shift, (e) terms and units

def coverage(chart, plan, resolve, rules, panel):
    on_plan = {c for t in plan["terms"] for c in t["courses"]}
    have = on_plan | set(panel)
    groups = plan["groups"]
    chart_codes = {c for t in chart["terms"] for s in t["slots"] for o in slot_options(s, resolve) for c in o} | set(panel)
    items, missing = 0, []
    for t in sorted(chart["terms"], key=term_index):
        for s in t["slots"]:
            opts = slot_options(s, resolve)
            if not opts:
                continue
            items += 1
            if any(all(c in have for c in o) for o in opts):
                continue
            codes = [c for o in opts for c in o if c not in have]
            missing.append({"term": label(t), "slot": slot_text(s), "reason": miss_reason(s, codes, groups, rules)})
    extra = []
    for k, t in enumerate(plan["terms"]):
        for c in t["courses"]:
            if c not in chart_codes:
                extra.append({"term": t["label"], "course": c, "reason": extra_reason(c, plan, groups, chart_codes)})
    return {"items": items, "covered": items - len(missing), "share": round((items - len(missing)) / items, 3) if items else None,
            "missing": missing, "extra": extra}


def miss_reason(slot, codes, groups, rules):
    note = slot.get("note") or ""
    if re.search(r"Fulfills|Completes", note):
        return f"transfer course standing in for ours ({note.strip()})"
    if not all(rules.catalog(c) for c in codes):
        return "not a course in our catalog data"
    for g in groups:
        if g["elective"]:
            continue
        if any(c in o for o in g["options"] for c in codes):
            return f"option rule chose another option of {g['id']}: {' & '.join(g['chosen']) or '(group done)'}"
    if any(any(c in o for o in g["options"] for c in codes) for g in groups if g["elective"]):
        return "elective list (not planned with auto-fill off)"
    return "not in our requirement groups for this program (GE or a course the catalog does not list)"


def extra_reason(c, plan, groups, chart_codes):
    if c not in plan["planned"]:
        return "prerequisite or corequisite pulled in from outside the degree list"
    for g in groups:
        if any(c in o for o in g["options"]):
            other = sorted({x for o in g["options"] for x in o if x in chart_codes and x != c})
            if other:
                return f"same requirement group as the chart's {', '.join(other)} ({g['id']})"
            if len(g["options"]) > 1:
                return f"choose-one group {g['id']} the chart fills with an elective or GE slot, or leaves out"
            return f"required course in our data ({g['id']}), not on the chart"
    return "on our plan, not on the chart"


def shift_stats(shifts):
    if not shifts:
        return {"n": 0}
    n = len(shifts)
    return {"n": n, "mean": round(sum(shifts) / n, 2), "distribution": {str(k): v for k, v in sorted(Counter(shifts).items())},
            "earlier": round(sum(s < 0 for s in shifts) / n, 3), "same": round(sum(s == 0 for s in shifts) / n, 3),
            "later": round(sum(s > 0 for s in shifts) / n, 3)}


# ---------------------------------------------------------------- run

def run():
    names = {k: v["name"] for k, v in load(PROGRAMS).items()}
    alias = aliases()
    rules_for = {}
    items, prep = [], {}
    for f, d in charts():
        rules = rules_for.setdefault(d["major"], Rules(names[d["major"]]))
        resolve = resolver(rules.nodes, alias)
        panel, picks = panel_courses(d, resolve, rules) if d["kind"] == "transfer" else ([], [])
        prep[f] = (d, rules, resolve, panel, picks)
        if d["maps"]:
            items.append((f, d, panel))
    plans = plan_cases(items)
    out = []
    for f, (d, rules, resolve, panel, picks) in prep.items():
        rev, unparsed = reverse_check(d, resolve, rules, panel)
        rec = {"file": d["file"], "major": d["major"], "concentration": d["concentration"], "label": d["label"],
               "kind": d["kind"], "maps": d["maps"], "heading": d["heading"], "note": d["note"],
               "panel_courses": panel, "panel_picks": picks, "reverse": rev,
               "unparsed_counted_met": unparsed}
        if d["maps"]:
            p = plans[f]
            chart_at = {}
            for t in d["terms"]:
                for s in t["slots"]:
                    for o in slot_options(s, resolve):
                        for c in o:
                            chart_at.setdefault(c, term_index(t))
            plan_at = {c: k for k, t in enumerate(p["terms"]) for c in t["courses"]}
            both = sorted(set(chart_at) & set(plan_at))
            terms_sorted = sorted(d["terms"], key=term_index)
            rec.update({
                "plan": [{"label": t["label"], "units": t["units"], "courses": t["courses"]} for t in p["terms"]],
                "validity": validity(p, rules),
                "order": order_violations(plan_at, chart_at, rules),
                "coverage": coverage(d, p, resolve, rules, panel),
                "shift": {"courses": {c: plan_at[c] - chart_at[c] for c in both},
                          **shift_stats([plan_at[c] - chart_at[c] for c in both])},
                "terms": {"chart": len(terms_sorted), "plan": len(p["terms"]),
                          "chart_units": [t["units"] for t in terms_sorted],
                          "plan_units": [t["units"] for t in p["terms"]]},
            })
        out.append(rec)
    mapped = [r for r in out if r["maps"]]
    pooled = lambda rs: shift_stats([s for r in rs for s in r["shift"]["courses"].values()])
    summary = {
        "charts": len(out), "mapped": len(mapped),
        "validity_violations": sum(len(r["validity"]) for r in mapped),
        "order_violations": sum(len(r["order"]) for r in mapped),
        "reverse_findings": sum(len(r["reverse"]) for r in out),
        "reverse_findings_all_options": sum(f["scope"] == "all options" for r in out for f in r["reverse"]),
        "coverage": {"items": sum(r["coverage"]["items"] for r in mapped),
                     "covered": sum(r["coverage"]["covered"] for r in mapped)},
        "shift": {"all": pooled(mapped), "4-year": pooled([r for r in mapped if r["kind"] == "4-year"]),
                  "transfer": pooled([r for r in mapped if r["kind"] == "transfer"])},
    }
    hand = sampled_terms()
    checked = checked_terms()
    return {"source": PUBLISHER,
            "settings": {"start": START, "cap": CAP, "summer": False, "auto_fill": False,
                         "4-year": "freshman, no courses", "transfer": "junior, the panel's courses as completed (our assumption)"},
            "hand_check": {"full": FULL_CHECK, "sampled_terms": {f: v for f, v in hand.items() if f not in FULL_CHECK},
                           "full_later": FULL_CHECK_LATER,
                           "terms_checked": sum(len(v) for v in checked.values()),
                           "terms_total": sum(len(d["terms"]) for _, d in charts())},
            "summary": summary, "charts": out}


# ---------------------------------------------------------------- report

def short(f):
    return f.replace("data/raw/flowcharts/2026-28/", "").replace(".png", "")


def report(res):
    s = res["summary"]
    L = []
    w = L.append
    w("# Plans against the example flowcharts (2026-2028)")
    w("")
    w(f"Generated by `prereq.evaluation.flowchart_check` from `{OUT}`; do not edit by hand.")
    w("")
    w("## Source")
    w("")
    w(f"The reference is the set of {PUBLISHER}, 28 charts, transcribed by hand from screenshots "
      "(`data/raw/flowcharts/2026-28/`, `SOURCE.md`). They are not official plans, and nothing here calls them that. "
      "Each chart says so itself:")
    w("")
    heads = Counter(r["heading"] for r in res["charts"])
    notes = Counter(r["note"] for r in res["charts"])
    for h, n in heads.most_common():
        w(f"- Heading on {n} charts: \"{h}\"" + ("" if n == len(res["charts"]) else
          " (" + ", ".join(short(r["file"]) for r in res["charts"] if r["heading"] == h) + ")" if n < 10 else ""))
    for t, n in notes.most_common():
        w(f"- Note on {n} charts: \"{t}\"" + (" (" + ", ".join(short(r["file"]) for r in res["charts"] if r["note"] == t) + ")" if n < 10 else ""))
    w("")
    w("So a difference between a chart and our plan is a difference from one example sequence, not an error on "
      "either side. The charts' own unit totals sometimes disagree with their boxes; those are recorded in each "
      "chart JSON (`unit_mismatch`, `unit_mismatch_review`) and not corrected.")
    w("")
    hc = res["hand_check"]
    w("## Transcription check")
    w("")
    w(f"- In full: {', '.join(f.split('/')[-1].replace('.json', '') for f in hc['full'])}, checked against the images "
      "by the author after a first pass by a second reader; no corrections.")
    w(f"- Sampled: one term in each of the other 26 files, drawn with `random.Random({SAMPLE_SEED})` over the files in "
      "sorted path order. " + ("Result: not recorded yet." if SAMPLED_RESULT is None else
      "Result: checked against the images by the author after a first pass by a second reader; " +
      ("no corrections." if not SAMPLED_RESULT else "corrections: " + "; ".join(SAMPLED_RESULT) + ".")))
    if hc["full_later"]:
        w(f"- Also in full: {', '.join(f.split('/')[-1].replace('.json', '') for f in hc['full_later'])} (every term, "
          "including its sampled one), checked against the images by the second reader and confirmed by the author.")
    w(f"- Coverage: {hc['terms_checked']} of {hc['terms_total']} terms checked by hand; the rest is unchecked "
      "transcription. `tests/test_flowchart_check.py` pins the checked terms.")
    w("")
    w("## Settings")
    w("")
    st = res["settings"]
    w(f"- Start {st['start']}, cap {st['cap']}, no summers, auto-fill electives off; the planner's own `buildPlan` "
      "(`scripts/flowchart_plans.mjs`).")
    w(f"- 4-year charts: {st['4-year']}. Transfer charts: {st['transfer']}.")
    w("- Transfer: the \"Potential Cal Poly equivalent (transfer) credit\" panel lists courses a student \"may have\" "
      "transfer credit for. We assume the student has all of them, at junior standing. For a choice in the panel we "
      "take the option a course on the chart (or one already taken from the panel) needs; when none is implied, the "
      "first option. Each pick is listed below.")
    w("- EE Electronics, Controls, and Communications and EE Power are not compared with a plan (their transcriptions "
      "are marked as not mapping; `programs.json` reads the EE concentrations since fix c, "
      "docs/report/changes_since_report.md): reverse check only.")
    w("")
    w("## Summary")
    w("")
    w(f"- Charts: {s['charts']}; compared with a plan: {s['mapped']}.")
    w(f"- (a) Validity: {s['validity_violations']} violations of prerequisites, corequisites, standing, offering, the cap "
      f"or bundles in our plans; {s['order_violations']} prerequisite-linked pairs in the opposite order to the chart.")
    w(f"- (b) Reverse check: {s['reverse_findings']} chart slots placed before our data allows "
      f"({s['reverse_findings_all_options']} where no option of the slot can go there).")
    c = s["coverage"]
    w(f"- (c) Coverage: {c['covered']} of {c['items']} chart course slots are on our plan "
      f"({c['covered'] / c['items']:.1%}).")
    for k in ("4-year", "transfer", "all"):
        x = s["shift"][k]
        w(f"- (d) Term shift, {k}: {x['n']} courses on both; mean {x['mean']:+}; earlier {x['earlier']:.1%}, same "
          f"{x['same']:.1%}, later {x['later']:.1%}; distribution {fmt_dist(x['distribution'])}.")
    w("")
    w("## Per chart")
    w("")
    w("| Chart | Terms (chart / plan) | Coverage | Shift mean | Earlier / same / later | Validity | Order | Reverse |")
    w("|---|---|---|---|---|---|---|---|")
    for r in res["charts"]:
        if not r["maps"]:
            w(f"| {short(r['file'])} | - | - | - | - | - | - | {len(r['reverse'])} |")
            continue
        x = r["shift"]
        w(f"| {short(r['file'])} | {r['terms']['chart']} / {r['terms']['plan']} | {r['coverage']['covered']}/"
          f"{r['coverage']['items']} | {x['mean']:+} | {x['earlier']:.0%} / {x['same']:.0%} / {x['later']:.0%} | "
          f"{len(r['validity'])} | {len(r['order'])} | {len(r['reverse'])} |")
    w("")
    w("## (e) Units per term")
    w("")
    w("Chart: the units printed under each term. Plan: required courses only (GE and electives are not planned), "
      "so plan terms are lighter by design. A 0 is an empty term: the plan waits there (standing or a prerequisite "
      "chain), and the term still counts in the plan's length.")
    w("")
    for r in res["charts"]:
        if r["maps"]:
            t = r["terms"]
            w(f"- {short(r['file'])}: chart {', '.join(str(u) for u in t['chart_units'])}; plan "
              f"{', '.join(str(u) for u in t['plan_units'])}")
    w("")
    w("## (a) Validity")
    w("")
    bad = [(r, v) for r in res["charts"] if r["maps"] for v in r["validity"]]
    w("None." if not bad else "\n".join(f"- {short(r['file'])}: {json.dumps(v)}" for r, v in bad))
    w("")
    bad = [(r, v) for r in res["charts"] if r["maps"] for v in r["order"]]
    w("Order: " + ("none." if not bad else "") )
    for r, v in bad:
        w(f"- {short(r['file'])}: {v['prerequisite']} before {v['course']}: chart terms {v['chart']}, plan terms {v['plan']}")
    w("")
    w("## (b) Reverse check")
    w("")
    w("Each chart slot in a term before our data allows it. Earlier choice slots count with every option. "
      "\"where\" says where the chart puts each course the clause still needs. Unparsed clauses (OTHER) count as "
      "met and are listed after.")
    w("")
    for r in res["charts"]:
        if not r["reverse"]:
            continue
        w(f"### {short(r['file'])}")
        w("")
        for f in r["reverse"]:
            for p in f["problems"]:
                extra = ""
                if p.get("unmet"):
                    extra = f" needs {'; '.join(p['unmet'])}"
                    if p.get("where"):
                        extra += " (" + ", ".join(f"{k}: {v}" for k, v in p["where"].items()) + ")"
                if p.get("detail"):
                    extra = " " + p["detail"]
                clause = f" Catalog: \"{p['clause']}\"" if p.get("clause") else ""
                j = JUDGMENT.get((p["course"], p["check"]))
                w(f"- {f['term']}, {f['slot']} [{f['scope']}]: {p['course']} {p['check']}:{extra}.{clause}"
                  + (f" Our reading (judgment): {j}." if j else " Our reading: none recorded."))
        w("")
    un = [(r, u) for r in res["charts"] for u in r["unparsed_counted_met"]]
    w("Unparsed clauses counted as met (course: text), each once:")
    w("")
    seen = set()
    for r, u in un:
        if (u["course"], u["text"]) not in seen:
            seen.add((u["course"], u["text"]))
            w(f"- {u['course']}: \"{u['text']}\"")
    w("")
    w("## (c) Coverage differences")
    w("")
    for r in res["charts"]:
        if not r["maps"]:
            continue
        cv = r["coverage"]
        w(f"### {short(r['file'])} ({cv['covered']}/{cv['items']})")
        w("")
        for m in cv["missing"]:
            w(f"- Chart only, {m['term']}, {m['slot']}: {m['reason']}")
        for e in cv["extra"]:
            w(f"- Plan only, {e['term']}, {e['course']}: {e['reason']}")
        w("")
    w("## Transfer panel picks")
    w("")
    for r in res["charts"]:
        if r["kind"] != "transfer":
            continue
        w(f"- {short(r['file'])}: entered as completed: {', '.join(r['panel_courses'])}.")
        for p in r["panel_picks"]:
            w(f"  - {p['slot']} ({' / '.join(p['options'])}): {p['picked']}, {p['reason']}")
    w("")
    return "\n".join(L)


def fmt_dist(d):
    return ", ".join(f"{int(k):+}: {v}" for k, v in d.items())


def main():
    res = run()
    OUT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    DOC.write_text(report(res), encoding="utf-8")
    s = res["summary"]
    print(json.dumps(s, indent=1))
    print("->", OUT, DOC)


if __name__ == "__main__":
    main()
