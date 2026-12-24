"""Quarter versus semester: node alignment from three sources, and the structural diff.

Part 1, alignment. Three independent statements of "quarter course q became semester course s":
  S1 official   the CSC requirement mappings (College of Engineering) and the MATH course
                mapping PDF, combined                    (prereq.graph.official_mapping)
  S2 formerly   "Formerly X." / "Replaced X." in semester course descriptions  (prereq.graph.quarter)
  S3 req-text   old-or-new pairs inside semester requirement text, e.g. "CPE/CSC 202 or CSC 2001"
For every pair of sources we report how often they agree where both say something.

Part 2, structure. The same CPM and dominance code runs on both catalogs, each with its own
degree requirements (semester: requirements.json; quarter: the 2022-26 curriculum sheet), and we
compare depth, float distribution and bottleneck ranking. Quarters and semesters are not the same
length, so every duration is also given in academic years (3 quarters or 2 semesters per year).

Run from the repo root (after build, quarter_graph and official_mapping):
    PYTHONPATH=src python -m prereq.analysis.q2s

Writes: data/processed/q2s.json, docs/analysis/q2s.md,
        web/q2s_data.js   (window.Q2S: for each semester course, the quarter courses that map to it
                           and which sources say so; plus the headline numbers)
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from prereq.analysis.choice import (branch_units, load_graph, choose_option, count_of, extra_units, finish_terms, is_elective,
                                    pick_branch, required_courses, sticky_set, units_of, with_major)
from prereq.analysis.dominance import DEGREE, UNSAT, Model, spearman
from prereq.graph.quarter import build_mapping

SEM_GRAPH = Path("data/processed/graph.json")
SEM_ROWS = Path("data/interim/courses_raw.json")
SEM_REQ = Path("web/requirements_data.js")
Q_GRAPH = Path("data/processed/quarter_graph.json")
Q_REQ = Path("data/raw/official/quarter_requirements_bscs_2022.json")
OFFICIAL = Path("data/processed/official_mapping.json")
OUT_JSON = Path("data/processed/q2s.json")
OUT_MD = Path("docs/analysis/q2s.md")
OUT_JS = Path("web/q2s_data.js")

SUBJECTS = ("CSC", "MATH")          # the two catalogs we scraped in both systems
LEVELS = ["freshman", "sophomore", "junior", "senior", "graduate"]


def load_js(path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].strip().rstrip(";"))


def is_quarter_code(code):
    return re.match(r"^[A-Z]+ \d{3}[A-Z]?$", code) is not None


# ======================= Part 1: three sources =======================

def canonical_semester(code, sem_ids):
    """'CSC 2300' is not a semester id but 'CPE 2300' is: cross-listed, same number."""
    if code in sem_ids:
        return code
    number = code.split()[1]
    same = [i for i in sem_ids if i.split()[1] == number and i.split()[0] in ("CSC", "CPE", "MATH", "DATA")]
    return same[0] if len(same) == 1 else code


def source_text_pairs(sem_graph):
    """S3: inside every OR of a semester requirement, pair old (3-digit) codes with new ones.

    Runs of old codes followed by runs of new codes are paired when the pairing is clear:
      one old, one new  "CSC 357 or CSC 2050"                     -> a pair
      one new code      "CSC 248, MATH 248, or MATH 2031"         -> every old code to it
      one old code      "CSC 202, CSC 2001, or CSC 2002"          -> it to every new code
    Two or more on both sides ("MATH 121, MATH 141, MATH 1261, or MATH 1264") cannot be paired
    without guessing, so they are skipped. Every occurrence is a vote; the answer for an old code
    is its most frequent partner(s), ties kept.
    """
    votes = defaultdict(Counter)
    ambiguous = 0

    def runs(codes):
        out = []
        for c in codes:
            kind = is_quarter_code(c)
            if out and out[-1][0] == kind:
                out[-1][1].append(c)
            else:
                out.append((kind, [c]))
        return out

    def walk(t):
        nonlocal ambiguous
        if "leaf" in t:
            return
        if t["op"] == "OR":
            codes = [a["code"] for a in t["args"] if a.get("leaf") == "COURSE"]
            rs = runs(codes)
            for (k1, olds), (k2, news) in zip(rs, rs[1:]):
                if not (k1 and not k2):
                    continue                      # only "old ... new" in that order
                if len(news) == 1:
                    pairs = [(o, news[0]) for o in olds]
                elif len(olds) == 1:
                    pairs = [(olds[0], n) for n in news]
                else:
                    ambiguous += 1
                    continue
                for o, n in pairs:
                    votes[o][n] += 1
        for a in t["args"]:
            walk(a)

    for n in sem_graph["nodes"]:
        if n.get("tree"):
            walk(n["tree"])
    mapping = {}
    for q, c in votes.items():
        top = max(c.values())
        mapping[q] = sorted(s for s, v in c.items() if v == top)
    return mapping, {q: dict(c) for q, c in votes.items()}, ambiguous


def compare(a, b, keys):
    """Agreement between two sources on the quarter codes both make a statement about."""
    shared = [q for q in keys if q in a and q in b]
    exact = [q for q in shared if set(a[q]) == set(b[q])]
    partial = [q for q in shared if set(a[q]) != set(b[q]) and set(a[q]) & set(b[q])]
    conflict = [q for q in shared if not set(a[q]) & set(b[q]) and set(a[q]) != set(b[q])]
    return {"shared": len(shared), "exact": len(exact), "partial": len(partial),
            "conflict": sorted(conflict), "partial_codes": sorted(partial),
            "agree_rate": round((len(exact) + len(partial)) / len(shared), 3) if shared else None,
            "exact_rate": round(len(exact) / len(shared), 3) if shared else None}


def alignment(sem_graph, sem_rows, q_graph, official):
    sem_ids = {n["id"] for n in sem_graph["nodes"]}
    canon = lambda m: {q: sorted({canonical_semester(s, sem_ids) for s in v}) for q, v in m.items()}
    s1 = canon(official["mapping"])
    two_official = compare(canon(official["csc"]), canon(official["math"]), sorted(official["both_cover"]))
    two_official["csc_only"] = len(set(official["csc"]) - set(official["math"]))
    two_official["math_only"] = len(set(official["math"]) - set(official["csc"]))
    # A cross-listed course is a row on each department's page (CSC 4431 and ART 4431, both "Formerly ART/CSC
    # 350."): both rows resolve to one id, kept once.
    s2 = {q: list(dict.fromkeys(canonical_semester(s, sem_ids) for s in v)) for q, v in build_mapping(sem_rows).items()}
    s3, s3_votes, s3_ambiguous = source_text_pairs(sem_graph)
    s3 = {q: [canonical_semester(s, sem_ids) for s in v] for q, v in s3.items()}

    quarter_ids = sorted(n["id"] for n in q_graph["nodes"]
                         if n["kind"] == "catalog" and n["id"].split()[0] in SUBJECTS)
    sources = {"official": s1, "formerly": s2, "req-text": s3}
    keys = quarter_ids
    pairwise = {f"{x} vs {y}": compare(sources[x], sources[y], keys)
                for x, y in [("official", "formerly"), ("official", "req-text"), ("formerly", "req-text")]}
    in_all = [q for q in keys if all(q in s for s in sources.values())]
    all_agree = [q for q in in_all if len({frozenset(s[q]) for s in sources.values()}) == 1]

    # Consolidated alignment: official first, then the most specific of the others.
    # One semester course per quarter course, for comparing graph positions (bottleneck ranking):
    # labs are dropped ("CSC 1001, CSC 1001L" -> CSC 1001), then the first source with a single
    # answer wins, in the order official (CSC doc, then MATH PDF), formerly, req-text.
    primary = {}
    order = [canon(official["csc"]), canon(official["math"]), s2, s3]
    for q in keys:
        for src in order:
            if q in src:
                t = [c for c in src[q] if not c.endswith("L")]
                if len(t) == 1:
                    primary[q] = t[0]
                    break

    aligned, provenance = {}, {}
    for q in keys:
        for name in ("official", "formerly", "req-text"):
            if q in sources[name]:
                aligned[q] = sources[name][q]
                provenance[q] = name
                break
    coverage = {name: sum(1 for q in keys if q in s) for name, s in sources.items()}
    return {
        "quarter_courses": len(keys),
        "coverage": coverage,
        "covered_by_any": len(aligned),
        "pairwise": pairwise,
        "three_way": {"in_all": len(in_all), "all_agree": len(all_agree),
                      "rate": round(len(all_agree) / len(in_all), 3) if in_all else None,
                      "disagree": sorted(set(in_all) - set(all_agree))},
        "req_text_ambiguous_lists": s3_ambiguous,
        "official_csc_vs_math": two_official,
        "official_csc": canon(official["csc"]),
        "official_math": canon(official["math"]),
        "sources": {name: {q: v for q, v in s.items() if q in keys} for name, s in sources.items()},
        "aligned": aligned,
        "primary": primary,
        "provenance": provenance,
        "s3_votes": {q: v for q, v in s3_votes.items() if q in keys},
    }


# ======================= Part 2: structure =======================

def placement_only(tree):
    """Is the prerequisite only a placement (one PLACEMENT leaf, or an AND / OR of them)?"""
    if not tree:
        return False
    if "leaf" in tree:
        return tree["leaf"] == "PLACEMENT"
    return all(placement_only(a) for a in tree["args"])


def transition_only(graph):
    """Bridge courses: a catalog course whose title starts with "Bridge" and whose prerequisite is only a
    placement. That is MATH 1263 "Bridge Calculus II" ("Prerequisite: Appropriate Math Placement. ...
    Intended for students with a 4 or a 5 on the AP Calculus BC exam.", data/raw/semester-2026/Mathematics
    Catalog 2026-2028.html:745); it does not catch CE 4457 "Bridge Engineering", which needs CE 3355 and
    CE 4356. For a student who has not taken one it is a shortcut the plan does not use: it cannot meet
    another course's prerequisite, is never pulled in as one, and is not an option of a requirement group.
    A student who has taken one gets credit for it as done. The web planner uses the same definition
    (isBridge in web/index.html; tests/test_web_planner.py checks that the two agree)."""
    return {n["id"] for n in graph["nodes"]
            if n.get("kind") == "catalog" and (n.get("title") or "").lower().startswith("bridge")
            and placement_only(n.get("tree"))}


class CPM:
    """The CPM of web/index.html (stepsTo, degreeTerms, plannedCourses, latestFinish), in Python,
    for a student starting from zero."""

    def __init__(self, graph, requirements, terms_per_level, retired, excluded=frozenset(), seasons=("F", "SP")):
        self.byid = {n["id"]: n for n in graph["nodes"]}
        self.out = defaultdict(list)
        for e in graph["edges"]:
            if e["type"] == "prereq":
                self.out[e["source"]].append(e["target"])
        self.groups = [g for g in requirements["groups"]
                       if g["kind"] != "note" and g["options"] and not is_elective(g)]
        self.required = required_courses(requirements["groups"])
        self.tpl = terms_per_level
        self.retired = retired
        self.excluded = set(excluded)      # courses a new student cannot use (bridge courses)
        self.seasons = list(seasons)       # the regular terms in order, from the student's first (fall) term
        self.memo = {}
        self.chosen_memo = {}
        self._have = None
        self._finish = None

    def offered(self, code, k):
        """Is the course offered in term k (0 = the first fall)? TBD or unlisted: every regular term."""
        term = (self.byid.get(code) or {}).get("term") or ""
        s = {x.strip() for x in term.split(",")} & set(self.seasons)
        return self.seasons[k % len(self.seasons)] in (s or set(self.seasons))

    def finish(self, code):
        """Term index in which a new student would finish the course: offerings and standing, no unit cap."""
        return self.finish_fn()(code)

    def finish_fn(self):
        if self._finish is None:
            self._finish = finish_terms(
                tree=lambda c: self.byid.get(c, {}).get("tree"), args=self.usable_args, offered=self.offered,
                standing_term=lambda lv: LEVELS.index(lv) * self.tpl)
        return self._finish

    def ready(self, t):
        """Term index from which a prerequisite tree is met for a new student: pick_branch's finish key."""
        return self.finish_fn().ready(t)

    def is_catalog(self, c):
        return c in self.byid and self.byid[c]["kind"] == "catalog"

    def usable(self, a):
        if a.get("leaf") == "CONSENT":
            return False
        if a.get("leaf") == "STANDING" and a.get("level") == "graduate":
            return False                   # not a path for an undergraduate
        if a.get("leaf") == "COURSE" and a["code"] in self.excluded:
            return False
        return not (a.get("leaf") == "COURSE" and not self.is_catalog(a["code"]))

    def usable_args(self, t):
        if t["op"] == "OR" and any(self.usable(a) for a in t["args"]):
            return [a for a in t["args"] if self.usable(a)]
        return t["args"]

    def steps(self, code, standing=True):
        key = (code, standing)
        if key in self.memo:
            return self.memo[key]
        self.memo[key] = float("inf")
        n = self.byid.get(code)
        tree = n.get("tree") if n else None
        self.memo[key] = 1 + (self.steps_tree(tree, standing) if tree else 0)
        return self.memo[key]

    def steps_tree(self, t, standing=True):
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                return self.steps(t["code"], standing)
            if t["leaf"] == "STANDING" and standing:
                return max(0, LEVELS.index(t["level"])) * self.tpl
            return 0
        vals = [self.steps_tree(a, standing) for a in self.usable_args(t)]
        return max(vals) if t["op"] == "AND" else min(vals)

    def known(self, opt):
        return all(self.is_catalog(c) for c in opt)

    def options(self, g):
        """Options a new student can take: catalog courses and no bridge course (excluded)."""
        known = [o for o in g["options"] if self.known(o) and not set(o) & self.excluded]
        return known or g["options"]

    def opt_steps(self, opt, standing=True):
        return max(self.steps(c, standing) for c in opt)

    def chosen(self, g):
        """The web planner's rule: fewest extra prerequisite units, then the earliest finishing term
        (offerings and standing), then catalog order. The plan takes this option whether or not standing
        is counted. A group that needs n > 1 options (choice.count_of): the courses of the n options the rule
        takes (choice.sticky_set, nothing started or chosen before)."""
        key = id(g)
        if key not in self.chosen_memo:
            rule = dict(extra=lambda o: extra_units(o, tree=lambda c: self.byid.get(c, {}).get("tree"),
                                                    args=self.usable_args, catalog=self.is_catalog,
                                                    units=lambda c: units_of(self.byid.get(c)),
                                                    free=lambda c: c in self.required),
                        finish=lambda o: max(self.finish(c) for c in o))
            if count_of(g) > 1:
                pick = sticky_set(self.options(g), count_of(g), started=lambda o: False, **rule)
                self.chosen_memo[key] = [c for o in pick for c in o]
            else:
                self.chosen_memo[key] = choose_option(self.options(g), **rule)
        return self.chosen_memo[key]

    def degree_terms(self, standing=True):
        """Terms until every group's chosen option is finished: the plan's own minimum, as degreeTerms."""
        return max(self.opt_steps(self.chosen(g), standing) for g in self.groups)

    def plan(self):
        return {c for g in self.groups for c in self.chosen(g)}

    def have(self):
        if self._have is None:
            self._have = self.plan()
        return self._have

    def used(self, t, out):
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                out.add(t["code"])
            return out
        args = self.usable_args(t)
        if t["op"] == "AND":
            for a in args:
                self.used(a, out)
            return out
        have = self.have()
        best = pick_branch(args, used=lambda a: self.used(a, set()), steps=self.steps_tree, have=have,
                           extra=lambda a: branch_units(a, tree=lambda c: self.byid.get(c, {}).get("tree"),
                                                        args=self.usable_args, catalog=self.is_catalog,
                                                        units=lambda c: units_of(self.byid.get(c)), have=have.__contains__),
                           finish=self.ready)
        return self.used(best, out)

    def floats(self):
        total, plan, memo = self.degree_terms(), self.plan(), {}

        def latest(c):
            if c in memo:
                return memo[c]
            v = total
            for nxt in self.out[c]:
                tree = self.byid.get(nxt, {}).get("tree")
                if nxt in plan and tree and c in self.used(tree, set()):
                    v = min(v, latest(nxt) - 1)
            memo[c] = v
            return v

        return total, {c: latest(c) - self.steps(c) for c in plan}

    def critical_chain(self):
        """One longest prerequisite chain to the degree, ignoring standing."""
        total = self.degree_terms(standing=False)
        g = max(self.groups, key=lambda g: self.opt_steps(self.chosen(g), False))
        cur = max(self.chosen(g), key=lambda c: self.steps(c, False))
        chain = [cur]
        while True:
            tree = self.byid.get(cur, {}).get("tree")
            if not tree:
                break
            prev = [c for c in self.used(tree, set()) if self.steps(c, False) == self.steps(cur, False) - 1]
            if not prev:
                break
            cur = sorted(prev)[0]
            chain.append(cur)
        return total, list(reversed(chain))


def dominance_counts(graph, requirements, retired):
    req = {"groups": [g for g in requirements["groups"] if g["kind"] == "note" or g["options"]]}
    model = Model(graph, req)
    model.takeable = lambda code: not retired(code)
    dom = model.dominators()
    reach = [c for c in model.courses if dom.get(c) is not UNSAT and model.kind.get(c) == "catalog"]
    counts = {c: sum(1 for x in reach if x != c and c in dom[x]) for c in reach}
    essential = sorted(dom[DEGREE]) if dom[DEGREE] is not UNSAT else []
    return counts, essential


def distribution(floats, per_year):
    vals = sorted(floats.values())
    hist = Counter(vals)
    return {
        "courses": len(vals),
        "critical": hist.get(0, 0),
        "critical_share": round(hist.get(0, 0) / len(vals), 3) if vals else None,
        "median_terms": median(vals) if vals else None,
        "median_years": round(median(vals) / per_year, 2) if vals else None,
        "histogram_terms": dict(sorted(hist.items())),
    }


def structure(sem_graph, sem_req, q_graph, q_req, aligned, primary):
    sem_retired = lambda c: is_quarter_code(c)
    q_kind = {n["id"]: n["kind"] for n in q_graph["nodes"]}
    q_retired = lambda c: q_kind.get(c) == "legacy"

    sem = CPM(sem_graph, sem_req, terms_per_level=2, retired=sem_retired, excluded=transition_only(sem_graph))
    qtr = CPM(q_graph, q_req, terms_per_level=3, retired=q_retired, seasons=("F", "W", "SP"))

    out = {}
    for name, cpm, per_year in [("semester", sem, 2), ("quarter", qtr, 3)]:
        chain_terms, chain = cpm.critical_chain()
        total, floats = cpm.floats()
        out[name] = {
            "terms_per_year": per_year,
            "depth_with_standing_terms": total,
            "depth_with_standing_years": round(total / per_year, 2),
            "depth_chain_terms": chain_terms,
            "depth_chain_years": round(chain_terms / per_year, 2),
            "critical_chain": chain,
            "required_groups": len(cpm.groups),
            "float": distribution(floats, per_year),
            "floats": floats,
        }
        # Which requirement sets the minimum, and what the senior project options cost.
        driver = max(cpm.groups, key=lambda g: cpm.opt_steps(cpm.chosen(g)))
        out[name]["degree_driver"] = {"label": driver["label"], "chosen": cpm.chosen(driver),
                                      "terms": cpm.opt_steps(cpm.chosen(driver))}
        sp = [g for g in cpm.groups if g["label"].lower().startswith("senior project")]
        if sp:
            out[name]["senior_project_options"] = {" & ".join(o): cpm.opt_steps(o) for o in cpm.options(sp[0])}

    sem_counts, sem_ess = dominance_counts(sem_graph, sem_req, sem_retired)
    q_counts, q_ess = dominance_counts(q_graph, q_req, q_retired)

    # Bottleneck ranking: compare dominance weights of aligned 1-1 pairs.
    pairs = [(q, s) for q, s in primary.items() if q in q_counts and s in sem_counts]
    xs = [q_counts[q] for q, _ in pairs]
    ys = [sem_counts[s] for _, s in pairs]
    top = 10
    q_top = sorted(q_counts, key=lambda c: (-q_counts[c], c))[:top]
    s_top = sorted(sem_counts, key=lambda c: (-sem_counts[c], c))[:top]
    q_top_mapped = {primary[q] for q in q_top if q in primary}
    movers = sorted(pairs, key=lambda p: -abs(q_counts[p[0]] - sem_counts[p[1]]))[:12]
    out["bottlenecks"] = {
        "aligned_pairs": len(pairs),
        "spearman": spearman(xs, ys) if len(pairs) > 2 else None,
        "quarter_top": [(c, q_counts[c], aligned.get(c), primary.get(c)) for c in q_top],
        "semester_top": [(c, sem_counts[c]) for c in s_top],
        "top_overlap": len(q_top_mapped & set(s_top)),
        "movers": [(q, s, q_counts[q], sem_counts[s]) for q, s in movers],
        "essential_quarter": q_ess,
        "essential_semester": sem_ess,
        "essential_quarter_mapped": sorted({primary[q] for q in q_ess if q in primary}),
    }
    return out


# ======================= report =======================

def pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def standing_needed(graph, codes):
    """Class standing each course's own prerequisite tree asks for, e.g. {"CSC 4161": "senior"} (highest level)."""
    byid = {n["id"]: n for n in graph["nodes"]}
    out = {}

    def walk(t, code):
        if "leaf" in t:
            if t["leaf"] == "STANDING" and t.get("level") in LEVELS[:4]:
                if code not in out or LEVELS.index(t["level"]) > LEVELS.index(out[code]):
                    out[code] = t["level"]
            return
        for a in t["args"]:
            walk(a, code)

    for c in codes:
        tree = (byid.get(c) or {}).get("tree")
        if tree:
            walk(tree, c)
    return out


def write_report(al, st, sem_graph):
    L = []
    L += ["# Quarter versus semester: alignment and structural diff", "",
          "Generated by `prereq.analysis.q2s`. Quarter = 2022-26 catalog, semester = 2026-28 catalog, "
          "both CSC and MATH, BS Computer Science (general curriculum).", "",
          "## 1. Node alignment from three sources", "",
          f"Quarter CSC and MATH courses: {al['quarter_courses']}. Covered by at least one source: "
          f"{al['covered_by_any']} ({pct(al['covered_by_any'] / al['quarter_courses'])}).", "",
          "| Source | What it is | Quarter courses covered |", "|---|---|---|",
          f"| official | CSC requirement mappings (College of Engineering), then the MATH course-mapping PDF | {al['coverage']['official']} |",
          f"| formerly | \"Formerly/Replaced\" notes in semester descriptions | {al['coverage']['formerly']} |",
          f"| req-text | Old-or-new pairs inside semester requirement text | {al['coverage']['req-text']} |", "",
          "Agreement is measured only on the courses both sources make a statement about. "
          "\"Exact\" means the same semester course(s); \"partial\" means the targets overlap "
          "(one source names extra courses, e.g. a split).", "",
          "| Sources | Both cover | Exact | Partial | Conflict | Agreement (exact + partial) |",
          "|---|---|---|---|---|---|"]
    for name, c in al["pairwise"].items():
        L.append(f"| {name} | {c['shared']} | {c['exact']} | {c['partial']} | {len(c['conflict'])} | "
                 f"{pct(c['agree_rate'])} (exact {pct(c['exact_rate'])}) |")
    oo = al["official_csc_vs_math"]
    L += ["", f"The two official documents overlap on {oo['shared']} quarter courses: exact agreement "
              f"{oo['exact']}, partial {oo['partial']} ({', '.join(oo['partial_codes'])}), conflict "
              f"{len(oo['conflict'])} ({', '.join(oo['conflict']) or 'none'}). Partial agreements are labs "
              f"(CSC 1001L, CSC 2001L) and the calculus sequence; see the disagreement table."]
    tw = al["three_way"]
    L += ["", f"All three sources cover {tw['in_all']} courses and agree exactly on {tw['all_agree']} "
              f"({pct(tw['rate'])}).", ""]
    L += ["### Disagreements", "",
          "| Quarter course | official (CSC doc) | official (MATH PDF) | formerly | req-text |",
          "|---|---|---|---|---|"]
    dis = set(tw["disagree"])
    for c in al["pairwise"].values():
        dis |= set(c["conflict"]) | set(c["partial_codes"])
    S = al["sources"]
    fmt = lambda s, q: ("-" if q not in s else (", ".join(s[q]) or "no equivalent"))
    dis |= set(oo["conflict"]) | set(oo["partial_codes"])
    for q in sorted(dis):
        L.append(f"| {q} | {fmt(al['official_csc'], q)} | {fmt(al['official_math'], q)} | "
                 f"{fmt(S['formerly'], q)} | {fmt(S['req-text'], q)} |")
    L += ["", f"Requirement lists too ambiguous to pair (e.g. two old and three new codes in one OR): "
              f"{al['req_text_ambiguous_lists']}.", ""]

    s, q = st["semester"], st["quarter"]
    driver_standing = standing_needed(sem_graph, s["degree_driver"]["chosen"])
    L += ["## 2. Change in depth", "",
          "Minimum time to the degree for a student starting from zero (CPM lower bound: every course "
          "offered every term, no unit cap).", "",
          "| | Quarter | Semester |", "|---|---|---|",
          f"| Longest prerequisite chain | {q['depth_chain_terms']} quarters ({q['depth_chain_years']} yr) | "
          f"{s['depth_chain_terms']} semesters ({s['depth_chain_years']} yr) |",
          f"| With class standing | {q['depth_with_standing_terms']} quarters ({q['depth_with_standing_years']} yr) | "
          f"{s['depth_with_standing_terms']} semesters ({s['depth_with_standing_years']} yr) |",
          f"| Required groups (non-elective) | {q['required_groups']} | {s['required_groups']} |", "",
          f"Longest chain, quarter: {' -> '.join(q['critical_chain'])}.  ",
          f"Longest chain, semester: {' -> '.join(s['critical_chain'])}.", "",
          "## 3. Change in float distribution", "",
          "Float = how many terms a required course can slip without delaying graduation (fresh student, "
          "with standing).", "",
          "| | Quarter | Semester |", "|---|---|---|",
          f"| Courses on the plan | {q['float']['courses']} | {s['float']['courses']} |",
          f"| Critical (float 0) | {q['float']['critical']} ({pct(q['float']['critical_share'])}) | "
          f"{s['float']['critical']} ({pct(s['float']['critical_share'])}) |",
          f"| Median float | {q['float']['median_terms']} quarters ({q['float']['median_years']} yr) | "
          f"{s['float']['median_terms']} semesters ({s['float']['median_years']} yr) |", "",
          f"Histogram (float in terms: courses). Quarter: {q['float']['histogram_terms']}. "
          f"Semester: {s['float']['histogram_terms']}.", ""]
    b = st["bottlenecks"]
    L += ["## 4. Change in bottleneck ranking (dominance)", "",
          f"Bottleneck weight = number of catalog courses that become impossible without the course. "
          f"Compared over {b['aligned_pairs']} aligned pairs (one primary semester course per quarter course): Spearman {b['spearman']}. "
          f"Top-10 overlap after alignment: {b['top_overlap']} of 10.", "",
          "| Rank | Quarter | Weight | Becomes | Semester | Weight |", "|---|---|---|---|---|---|"]
    for i in range(10):
        qc, qw, qa, _ = b["quarter_top"][i]
        sc, sw = b["semester_top"][i]
        becomes = "not aligned" if qa is None else (", ".join(qa) or "no equivalent")
        L.append(f"| {i + 1} | {qc} | {qw} | {becomes} | {sc} | {sw} |")
    L += ["", "Largest changes in weight among aligned pairs:", "",
          "| Quarter | Semester | Weight before | Weight after |", "|---|---|---|---|"]
    for qc, sc, a, c in b["movers"]:
        L.append(f"| {qc} | {sc} | {a} | {c} |")
    L += ["", f"On every path to the degree, quarter ({len(b['essential_quarter'])}): {', '.join(b['essential_quarter'])}.  ",
          f"Same, mapped to semester codes: {', '.join(b['essential_quarter_mapped'])}.  ",
          f"On every path to the degree, semester ({len(b['essential_semester'])}): {', '.join(b['essential_semester'])}.", ""]
    pw = al["pairwise"]
    seq = [x for x in sorted(dis) if x.startswith("MATH") and len(S["formerly"].get(x, [])) > 1]
    L += ["## Findings", "",
          f"1. **The sources agree on content and disagree where a mapping is about credit.** Pairwise "
          f"agreement is {pct(pw['official vs formerly']['agree_rate'])}, {pct(pw['official vs req-text']['agree_rate'])} "
          f"and {pct(pw['formerly vs req-text']['agree_rate'])}. Almost every disagreement is one of two kinds. "
          f"(a) Requirement credit versus course equivalence: the CSC document sends CSC 323 and CSC 325 to "
          f"CSC 3201 and MATH 244 to MATH 1151 because they satisfy the same requirement, while the Formerly "
          f"notes say their content became CSC 3203, CSC 3250 and MATH 2341. (b) Three-quarter sequences that "
          f"became two semester courses ({', '.join(seq)}). Here even the two official documents disagree: "
          f"for the CS degree, MATH 141-142-143 together count as MATH 1261-1262, while the MATH department "
          f"maps 141 and 143 one to one and says MATH 142 has no equivalent.",
          f"2. **The degree got longer, mostly through class standing.** The longest prerequisite chain went "
          f"from {q['depth_chain_years']} to {s['depth_chain_years']} years, and the minimum with class standing "
          f"from {q['depth_with_standing_years']} to {s['depth_with_standing_years']} years. The quarter senior "
          f"project (CSC 491, CSC 497) had no standing requirement; the CSC senior project options in the semester "
          f"catalog (CSC 4161, CSC 4460, CSC 4461) require senior standing and take "
          f"{min(v for k, v in s.get('senior_project_options', {}).items() if k.startswith('CSC'))} semesters. "
          f"The semester minimum is set by '{s['degree_driver']['label']}' through "
          f"{' & '.join(s['degree_driver']['chosen'])} ({s['degree_driver']['terms']} semesters), the option the plan "
          f"takes: " + (
              "; ".join(f"{c} requires {lvl} standing" for c, lvl in driver_standing.items()) + "."
              if driver_standing else
              "the catalog lists it as an option and it has no standing requirement, only a prerequisite chain."),
          f"3. **Almost all float moved into standing.** In the quarter catalog {pct(q['float']['critical_share'])} "
          f"of the planned courses were critical; in the semester catalog {pct(s['float']['critical_share'])} "
          f"are, and the median float rose from {q['float']['median_years']} to {s['float']['median_years']} "
          f"years. For a new student the prerequisite chains no longer decide the graduation date; senior "
          f"standing does.",
          f"4. **The calculus bottleneck disappeared.** MATH 141/142/143 were on every path to the quarter "
          f"degree and each blocked {min(w for c, w, _, _ in b['quarter_top'] if c in ('MATH 141', 'MATH 142', 'MATH 143'))} to {max(w for c, w, _, _ in b['quarter_top'] if c in ('MATH 141', 'MATH 142', 'MATH 143'))} courses; the semester catalog offers two calculus "
          f"tracks (MATH 1261/1262 or MATH 1264/1265), so neither is a bottleneck any more. The CS core "
          f"(CSC 101/202 -> CSC 1001/2001) stays at the top, and software engineering became one "
          f"(CSC 307/308 blocked 0-1 courses; CSC 3100 blocks 12). Rank correlation of bottleneck weight over aligned courses: {b['spearman']}.",
          ""]
    L += ["## Limitations", "",
          "- The CSC requirement mappings were transcribed by hand from screenshots of a Canva page "
          "watermarked UNOFFICIAL; they are requirement-level (several quarter courses to one requirement), "
          "so each quarter course in a row is mapped to every semester course of that row.",
          "- The quarter degree requirements were transcribed by hand from the 2022-26 curriculum sheet; "
          "technical electives and GE are excluded in both systems.",
          "- Standing: 45 quarter units or 30 semester units per level, i.e. 3 quarters or 2 semesters.",
          "- Both graphs use the same parser; quarter requirement strings parse 'ok' less often (see "
          "data/processed/quarter_graph.json meta), so a few quarter courses may look more bypassable "
          "than they are."]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")


def write_web(al, st):
    """Data for the website: semester course -> [{quarter, sources}], and the summary numbers."""
    names = {"official_csc": "CSC mapping", "official_math": "MATH mapping",
             "formerly": "Formerly note", "req-text": "requirement text"}
    srcs = {"official_csc": al["official_csc"], "official_math": al["official_math"],
            "formerly": al["sources"]["formerly"], "req-text": al["sources"]["req-text"]}
    by_sem = defaultdict(lambda: defaultdict(list))
    for key, m in srcs.items():
        for q, targets in m.items():
            for t in targets:
                by_sem[t][q].append(names[key])
    no_equiv = {q: [names[k] for k, m in srcs.items() if q in m and not m[q]]
                for q in al["aligned"] if not al["aligned"][q]}
    s, q = st["semester"], st["quarter"]
    data = {
        "bySemester": {t: [{"quarter": qc, "sources": v} for qc, v in sorted(d.items())]
                       for t, d in sorted(by_sem.items())},
        "noEquivalent": no_equiv,
        "summary": {
            "agreement": {k: v["agree_rate"] for k, v in al["pairwise"].items()},
            "depthYears": {"quarter": q["depth_with_standing_years"], "semester": s["depth_with_standing_years"]},
            "chainYears": {"quarter": q["depth_chain_years"], "semester": s["depth_chain_years"]},
            "criticalShare": {"quarter": q["float"]["critical_share"], "semester": s["float"]["critical_share"]},
            "spearman": st["bottlenecks"]["spearman"],
        },
    }
    OUT_JS.parent.mkdir(parents=True, exist_ok=True)
    OUT_JS.write_text("window.Q2S = " + json.dumps(data) + ";\n", encoding="utf-8")


def main():
    sem_graph = load_graph(SEM_GRAPH)
    sem_rows = json.loads(SEM_ROWS.read_text(encoding="utf-8"))
    sem_req = load_js(SEM_REQ)
    q_graph = json.loads(Q_GRAPH.read_text(encoding="utf-8"))
    q_req = json.loads(Q_REQ.read_text(encoding="utf-8"))
    official = json.loads(OFFICIAL.read_text(encoding="utf-8"))

    al = alignment(sem_graph, sem_rows, q_graph, official)
    # The structure compares the two CS degrees: "<Name> major" prerequisites for a CS student (choice.for_major).
    st = structure(with_major(sem_graph, "Computer Science"), sem_req, with_major(q_graph, "Computer Science"), q_req,
                   al["aligned"], al["primary"])
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"alignment": al, "structure": st}, indent=2, default=list), encoding="utf-8")
    write_report(al, st, sem_graph)
    write_web(al, st)

    print(f"alignment: {al['covered_by_any']}/{al['quarter_courses']} quarter courses covered; coverage {al['coverage']}")
    for k, v in al["pairwise"].items():
        print(f"  {k}: {v['shared']} shared, agree {v['agree_rate']}, exact {v['exact_rate']}, conflicts {v['conflict']}")
    print(f"  three-way: {al['three_way']}")
    for name in ("quarter", "semester"):
        x = st[name]
        print(f"{name}: chain {x['depth_chain_terms']} ({x['depth_chain_years']} yr), with standing "
              f"{x['depth_with_standing_terms']} ({x['depth_with_standing_years']} yr), float {x['float']}")
    b = st["bottlenecks"]
    print(f"bottlenecks: {b['aligned_pairs']} pairs, spearman {b['spearman']}, top-10 overlap {b['top_overlap']}")
    print(f"-> {OUT_JSON}, {OUT_MD}, {OUT_JS}")


if __name__ == "__main__":
    main()
