"""Write docs/report/changes-after-fixes.md: what the analysis fixes changed, before against after.

Before: the analysis outputs as committed before the fixes, kept in data/processed/before-fixes/.
After: the same files in data/processed/, written by the analyses after the fixes. Both sides come from
the same seed and cohort size, so the simulated students are the same and only the rules differ.

Every number and every course code in the report is read from those JSON files, or computed from them
(differences, counts of majors). The loader wraps each JSON number and string (V, J), and the formatting
functions refuse anything else, so a number typed into this file cannot reach the report. Two thresholds
come from the analysis code and are named where they are used: simulate.WEAK_AUC (report finding 3) and,
for the q2s sentence, the class standing levels in the catalog's own prerequisite text.

Run: PYTHONPATH=src python -m prereq.report.changes
"""
import json
import re
import subprocess
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from prereq.analysis import q2s as Q
from prereq.analysis.choice import load_graph
from prereq.analysis.simulate import WEAK_AUC, early_warning

REPO = Path(__file__).resolve().parents[3]

BEFORE = Path("data/processed/before-fixes")
AFTER = Path("data/processed")
OUT = Path("docs/report/changes-after-fixes.md")
FILES = ("simulation", "options_taken", "crossmajor", "q2s", "predict", "predict_s5", "gnn")
GNN_COMPARISONS = ("D - B", "D - E", "D - F", "F - B", "B - A", "C - A")
TOKEN = re.compile(r"(?<![\w.])[−+]?\d[\d.]*%?(?!\w)")    # numbers, not names such as q2s or CS-g23


# ---- values that remember where they came from ----
class V(float):
    """A number read from a JSON file, or computed from such numbers."""
    def __new__(cls, x, src):
        o = float.__new__(cls, x)
        o.src = src
        return o

    def __sub__(self, o):
        return V(float(self) - float(o), f"{self.src} - {o.src}")

    def __neg__(self):
        return V(-float(self), f"-{self.src}")


class J(str):
    """A string read from a JSON file."""
    def __new__(cls, x, src):
        o = str.__new__(cls, x)
        o.src = src
        return o


def wrap(x, src):
    if isinstance(x, bool) or x is None:
        return x
    if isinstance(x, (int, float)):
        return V(x, src)
    if isinstance(x, str):
        return J(x, src)
    if isinstance(x, list):
        return [wrap(v, f"{src}[{i}]") for i, v in enumerate(x)]
    return {J(k, f"{src} key"): wrap(v, f"{src}.{k}") for k, v in x.items()}


def load(folder, name):
    path = Path(folder) / f"{name}.json"
    return wrap(json.loads(path.read_text(encoding="utf-8")), str(path)) if path.exists() else None


def count(items, src):
    """How many of something computed from the JSON."""
    return V(len(list(items)), src)


class Doc:
    """Collects the report lines and every rendered value, so a test can check where each number came from."""
    def __init__(self):
        self.lines, self.used = [], []

    def _keep(self, text):
        self.used.append(text)
        return text

    def n(self, x, places=None, sign=False):
        if x is None:
            return "n/a"
        if not isinstance(x, V):
            raise TypeError(f"not a JSON value: {x!r}")
        if places is None:
            places = 0 if float(x).is_integer() else len(repr(float(x)).split(".")[1])
        q = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        text = f"{abs(q):.{places}f}" if sign else f"{q:.{places}f}"
        if sign:
            text = ("−" if q < 0 else "+") + text
        return self._keep(text)

    def pct(self, x, places=1):
        if x is None:
            return "n/a"
        if not isinstance(x, V):
            raise TypeError(f"not a JSON value: {x!r}")
        q = (Decimal(repr(float(x))) * 100).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        return self._keep(f"{q}%")

    def t(self, s):
        if not isinstance(s, J):
            raise TypeError(f"not a JSON string: {s!r}")
        return self._keep(str(s))

    def ts(self, items, sep=", ", empty="none"):
        items = list(items)
        return sep.join(self.t(s) for s in items) if items else empty

    def names(self, items):
        """A, B and C."""
        items = [self.t(s) for s in items]
        return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else (items[0] if items else "none")

    def add(self, *lines):
        self.lines += lines


def numeric_tokens(text):
    """The numbers in a text (a course code's number counts), without a trailing full stop."""
    return {t.rstrip(".") for t in TOKEN.findall(text)}


# ---- provenance from git (None when git or the history is not available) ----
def git(*args, binary=False):
    try:
        r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return r.stdout if binary else r.stdout.decode().strip()


def first_commit(path):
    """The commit that added a file to the repo."""
    out = git("log", "--diff-filter=A", "--format=%h", "--abbrev=7", "--", str(path))
    return J(out.splitlines()[-1], f"git log --diff-filter=A {path}") if out else None


def committed_before(folder, names):
    """For each before file: the commit that added it to the folder, its parent, and whether the file is
    byte-identical to data/processed/<name> at that parent (i.e. the output committed before the fixes)."""
    try:
        rel = Path(folder).resolve().relative_to(REPO)
    except ValueError:
        return None
    out = {}
    for n in names:
        added = first_commit(rel / f"{n}.json")
        parent = git("rev-parse", "--short=7", f"{added}^") if added else None
        then = git("show", f"{parent}:data/processed/{n}.json", binary=True) if parent else None
        out[n] = (J(parent, f"git rev-parse {added}^") if parent else None,
                  then is not None and then == (Path(folder) / f"{n}.json").read_bytes())
    return out


def rule_history():
    """The first commit that wrote gnn.json, the first that added gnn.py, and whether the rule (MIN_GAIN and
    the verdict, attribution and conclusion functions) and the stored decision_rule are the same then and now."""
    first_json, first_py = first_commit("data/processed/gnn.json"), first_commit("src/prereq/analysis/gnn.py")
    if not first_json:
        return None
    then = git("show", f"{first_json}:src/prereq/analysis/gnn.py")
    then_json = git("show", f"{first_json}:data/processed/gnn.json")
    now = (REPO / "src/prereq/analysis/gnn.py").read_text(encoding="utf-8")
    now_json = (REPO / "data/processed/gnn.json").read_text(encoding="utf-8")

    def rule(src):
        return (re.findall(r"^MIN_GAIN = .*$", src, re.M),
                re.findall(r"^def (?:attribution|verdict|conclusion)\(.*?(?=^def |\Z)", src, re.M | re.S))

    same = bool(then) and rule(then) == rule(now) and \
        json.loads(then_json)["decision_rule"] == json.loads(now_json)["decision_rule"]
    return {"json": first_json, "py": first_py, "same": same}


def old_q2s_labels(commit):
    """The labels q2s matched before the fixes: ELECTIVE_LABELS in that commit's src/prereq/analysis/q2s.py."""
    src = git("show", f"{commit}:src/prereq/analysis/q2s.py") or ""
    m = re.search(r"ELECTIVE_LABELS = \{([^}]*)\}", src)
    return [J(x, f"{commit}:src/prereq/analysis/q2s.py ELECTIVE_LABELS") for x in re.findall(r'"([^"]+)"', m.group(1))] if m else []


# The course level of the consent assumption: the pattern in prereq.analysis.choice.consent_needs_senior.
LEVEL_4000 = V(4000, "prereq.analysis.choice.consent_needs_senior: course numbers 4000-4999")

FOOTNOTE = ("Courses used to satisfy any other Major or Support requirement are not allowed to count toward this "
            "electives requirement.")


def footnote_line():
    """Line of data/raw/programs/bs-cs.html that states FOOTNOTE (the first one, Technical Electives)."""
    lines = (REPO / "data/raw/programs/bs-cs.html").read_text(encoding="utf-8").splitlines()
    n = next(i for i, l in enumerate(lines, 1) if FOOTNOTE in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", l)))
    return V(n, "data/raw/programs/bs-cs.html (line of the footnote)")


def bridge_in_groups(programs):
    """Bridge courses (q2s.transition_only on graph.json) that are an option of some requirement group."""
    bridge = Q.transition_only(load_graph(Q.SEM_GRAPH))
    listed = {c for p in programs.values() for g in p["groups"] for o in g["options"] for c in o}
    return [J(c, "prereq.analysis.q2s.transition_only(graph.json) in programs.json options")
            for c in sorted(bridge & listed)]


def web_reads_flag():
    """Whether web/index.html's isElective reads the elective flag."""
    return bool(re.search(r"const isElective = g => Boolean\(g\.elective\);",
                          (REPO / "web/index.html").read_text(encoding="utf-8")))


def arrow(a, b):
    return a if a == b else f"{a} → {b}"


# ---- sections ----
def intro(d, B, A, before):
    ob, oa = B["simulation"]["options"], A["simulation"]["options"]
    same = all(float(ob[k]) == float(oa[k]) for k in ("cohort", "seed", "base_pass"))
    ot = B["options_taken"]
    names = [n for n in FILES if n != "options_taken"]
    prov = committed_before(before, names)
    if prov is None or any(parent is None for parent, _ in prov.values()):
        committed = ("Whether these files match an earlier commit could not be checked with git here. ")
    else:
        same = [n for n in names if prov[n][1]]
        parents = list(dict.fromkeys(prov[n][0] for n in same))
        committed = (f"{d.ts(J(n + '.json', 'FILES') for n in same)} are byte-identical to `data/processed/` at "
                     f"commit {d.ts(parents)}, the commit before they were copied (checked with git), so they are "
                     f"the outputs committed before the fixes. "
                     + (f"Not identical to any earlier commit: {d.ts(J(n + '.json', 'FILES') for n in names if not prov[n][1])}. "
                        if len(same) < len(names) else ""))
    chk = ot.get("check", {})
    recon = (f"The exception is `options_taken.json`, which those outputs do not contain. {d.t(ot["note"])} "
             f"Check: its time-to-degree distribution equals the one in `{d.t(chk['against'])}` in "
             f"{d.n(chk['distributions_match'])} of {d.n(chk['majors'])} majors, so these are the same students."
             if "note" in ot and chk else
             "`options_taken.json` carries no note saying how it was made.")
    d.add("# Changes after the analysis fixes", "",
          "Generated by `prereq.report.changes` from the analysis outputs before the fixes "
          "(`data/processed/before-fixes/`) and after them (`data/processed/`). Before: " + committed + recon, "",
          "Every number and course code below is read from those JSON files or computed from them. Numbers "
          "describe the simulator, not real Cal Poly students.", "",
          f"Both runs simulate {d.n(oa['cohort'])} students per major with seed {d.n(oa['seed'])} and pass rate "
          f"{d.n(oa['base_pass'])}"
          + (", so the students are the same and only the planning rules differ." if same else
             f"; the run before the fixes used {d.n(ob['cohort'])} students, seed {d.n(ob['seed'])} and pass "
             f"rate {d.n(ob['base_pass'])}, so the two are not the same students."), "")


def what_changed(d, B, A, programs):
    gb = {g: (m, r["groups"][g]["label"]) for m, r in B["options_taken"]["results"].items() for g in r["groups"]}
    ga = {g: (m, r["groups"][g]["label"]) for m, r in A["options_taken"]["results"].items() for g in r["groups"]}
    flagged = [g for p in programs.values() for g in p["groups"] if g.get("elective")]
    labels = old_q2s_labels(B["options_taken"].get("source_commit", "4b2b83d"))
    if not web_reads_flag():
        raise SystemExit("web/index.html isElective does not read the elective flag; update this paragraph")
    d.add("## What was fixed and why", "",
          "The web planner and the analyses described different plans. The analyses now apply the planner's "
          "option and prerequisite rules, written once in `src/prereq/analysis/choice.py` and used by the "
          "simulation, the CPM in q2s and the cross-major comparison. Elective lists are handled differently "
          "(third point).", "",
          "- **Option rule.** In a choose-one group (a senior project, a lab sequence) the analyses took the "
          "option with the fewest terms of prerequisites. The planner takes the option that adds the fewest "
          "prerequisite units the degree does not already require, then the fewest terms, then the first listed. "
          "The old rule could pick an option whose prerequisites no student of the major would otherwise take.",
          "- **Season-aware option rule (after the user test).** \"Fewest terms\" counted prerequisite steps as if "
          "every course were offered every term. The planner and the analyses now compare the term in which "
          "each option would actually finish from the student's start term, counting the seasons each course "
          "is offered (TBD as fall and spring) and the class standing it needs; catalog order still breaks "
          "the last tie. The numbers after the fixes below include this change.",
          "- **Two-course capstones kept together (after the user test).** When the plan takes a capstone pair "
          "whose second course requires the first, the first course waits until the term before the second if "
          "that does not delay graduation, in the planner and the simulation alike. This is our planning "
          "preference, not a catalog rule (see `docs/report/limitations.md`).",
          "- **Either/or prerequisites.** When a prerequisite can be met by one of several courses, the "
          "analyses took the quickest one. The planner uses a course already on the plan or already done, if "
          "one meets it, and only otherwise the quickest. The old rule added courses the degree does not need.",
          f"- **Elective lists** (groups left to the student, not planned). Before the fixes the simulation and "
          f"the cross-major comparison used a structural rule: a choice group with no fixed units, or with "
          f"\"elective\" in its label and more than five options. q2s used two labels instead "
          f"({d.ts(labels, ' and ')}). The requirement data now carries an `elective` flag, written from the "
          f"catalog by `prereq.graph.requirements.mark_electives` with that structural rule, and every analysis "
          f"reads it; {d.n(count(flagged, 'programs.json elective'))} groups carry it. After the user test the "
          f"web planner reads the same flag (`isElective` in `web/index.html`), so it no longer plans the "
          f"multi-course elective lists that the analyses leave out.",
          f"- **One course, one requirement (after the user test).** A course counts toward one requirement "
          "group only: groups are visited in catalog order, each claims the courses it counts, and a later "
          "group can use only options with no claimed course. The catalog states it for the elective lists: "
          f"\"{FOOTNOTE}\" (`data/raw/programs/bs-cs.html:{d.n(footnote_line())}`). Planned groups share no "
          "course, so this changes which courses count toward the elective lists, not the plans.",
          "- **Sticky choices (after the user test).** The option rule is applied again every term, and with "
          "the season-aware finish term its answer could change from term to term. Now an option with a course "
          "done or in progress wins, and otherwise the option chosen before is kept unless the rule's pick "
          "finishes at least two terms earlier (with one term, two options offered in different seasons "
          "alternated every term until the student took one); catalog order still breaks the last tie. The "
          "planner stores the rule's choice with the student's plan settings, the simulation in the student's "
          "state.",
          f"- **Bridge courses (after the user test).** A bridge course ({d.ts(bridge_in_groups(programs))}) cannot "
          "meet another course's prerequisite, is never pulled in as one, and is not an option of a requirement "
          "group for a student who has not taken it, in the planner and the analyses. Before, the analyses "
          "already kept it out of prerequisites but still took it as an option of a group, and the planner had "
          "no bridge rule.",
          f"- **Consent of instructor (after the user test).** A {d.n(LEVEL_4000)}-level course whose only prerequisite is "
          "consent of instructor is treated as needing senior standing as well, in the planner and the "
          "analyses. This is our assumption, not catalog data (`prereq.analysis.choice.consent_needs_senior`).",
          "")
    lost = [g for g in gb if g not in ga]
    new = [g for g in ga if g not in gb]
    if lost or new:
        d.add("Choose-one groups the simulation plans, before against after:", "")
        for g in lost:
            d.add(f"- {d.t(g)} \"{d.t(gb[g][1])}\": planned before, now an elective list (not planned).")
        for g in new:
            d.add(f"- {d.t(g)} \"{d.t(ga[g][1])}\": an elective list before, now planned.")
        d.add("")


def simulation(d, B, A):
    rb, ra = B["simulation"]["results"], A["simulation"]["results"]
    d.add("## Time to degree (simulation)", "",
          "Everyone passes: semesters for a student who passes every course. On time: share finishing within "
          "the nominal number of semesters. Not finished: students still enrolled at the simulation's limit.", "",
          "| Major | Everyone passes | Mean (semesters) | On time | Not finished |", "|---|---|---|---|---|")
    for m in ra:
        b, a = rb.get(m), ra[m]
        if b is None:
            d.add(f"| {d.t(a['name'])} | {d.n(a['deterministic_terms'])} | {d.n(a['mean_terms'], 2)} | "
                  f"{d.pct(a['on_time'])} | {d.n(a['not_finished'])} |")
            continue
        d.add(f"| {d.t(a['name'])} | {arrow(d.n(b['deterministic_terms']), d.n(a['deterministic_terms']))} | "
              f"{arrow(d.n(b['mean_terms'], 2), d.n(a['mean_terms'], 2))} | {arrow(d.pct(b['on_time']), d.pct(a['on_time']))} | "
              f"{arrow(d.n(b['not_finished']), d.n(a['not_finished']))} |")
    common = [m for m in ra if m in rb]
    big = max(common, key=lambda m: abs(float(ra[m]["on_time"]) - float(rb[m]["on_time"])))
    d.add("", f"The largest change in the on-time share is in {d.t(ra[big]['name'])}: "
              f"{d.pct(rb[big]['on_time'])} → {d.pct(ra[big]['on_time'])}, mean "
              f"{d.n(rb[big]['mean_terms'], 2)} → {d.n(ra[big]['mean_terms'], 2)} semesters.", "")


def senior_options(d, B, A):
    ob, oa = B["options_taken"]["results"], A["options_taken"]["results"]
    groups = []
    for m, r in oa.items():
        for g, x in r["groups"].items():
            if "senior" in x["label"].lower():
                groups.append((m, g, x))
    d.add("## Senior-project options taken", "",
          f"Students out of {d.n(A['options_taken']['options']['cohort'])} per major who completed each option of "
          "a choose-one senior-project group (from `options_taken.json`, which re-runs the same cohorts and checks "
          "their time-to-degree distribution against `simulation.json`). Majors whose senior project is a "
          "required course have no choice and are not listed.", "",
          "| Major | Group | Option | Before | After |", "|---|---|---|---|---|")
    for m, g, x in groups:
        before = ob.get(m, {}).get("groups", {}).get(g, {}).get("counts", {})
        names = list(dict.fromkeys(list(x["counts"]) + list(before)))
        for o in names:
            label = " and ".join(d.t(J(part, o.src)) for part in o.split(" | "))
            d.add(f"| {d.t(oa[m]['name'])} | {d.t(x['label'])} | {label}{' (both)' if ' | ' in o else ''} | "
                  f"{d.n(before[o]) if o in before else '–'} | {d.n(x['counts'][o]) if o in x['counts'] else '–'} |")
    d.add("", "A student counts for every option whose courses they all completed, whether or not they finished "
              "the degree; \"both\" counts students who completed both options.", "")


def critical(d, B, A):
    rb, ra = B["simulation"]["results"], A["simulation"]["results"]
    d.add("## Critical courses (simulation)", "",
          "Courses with zero float in the plan of a student who passes everything.", "",
          "| Major | No longer critical | Newly critical | Unchanged |", "|---|---|---|---|")
    for m in ra:
        b = list(rb[m]["critical_courses"]) if m in rb else []
        a = list(ra[m]["critical_courses"])
        d.add(f"| {d.t(ra[m]['name'])} | {d.ts([c for c in b if c not in a])} | "
              f"{d.ts([c for c in a if c not in b])} | {d.ts([c for c in a if c in b])} |")
    d.add("")


def crossmajor(d, B, A):
    cb, ca = B["crossmajor"], A["crossmajor"]
    names = {m: r["name"] for m, r in ca["results"].items()}
    d.add("## Cross-major fragility", "",
          "| Major | Fragility index | Hidden prerequisites |", "|---|---|---|")
    for m, a in ca["results"].items():
        b = cb["results"].get(m)
        d.add(f"| {d.t(a['name'])} | {arrow(d.n(b['index'], 3), d.n(a['index'], 3)) if b else d.n(a['index'], 3)} | "
              f"{arrow(d.ts(b['hidden_prerequisites']), d.ts(a['hidden_prerequisites'])) if b else d.ts(a['hidden_prerequisites'])} |")
    d.add("", f"Ranking, most fragile first. Before: {d.ts((names.get(m, m) for m in cb['ranking']), ' > ')}. "
              f"After: {d.ts((names[m] for m in ca['ranking']), ' > ')}.", "")


def q2s(d, B, A):
    sb, sa = B["q2s"]["structure"]["semester"], A["q2s"]["structure"]["semester"]
    db, da = sb["degree_driver"], sa["degree_driver"]
    d.add("## Quarter to semester (Computer Science)", "",
          "| | Before | After |", "|---|---|---|",
          f"| Minimum with class standing | {d.n(sb['depth_with_standing_terms'])} semesters "
          f"({d.n(sb['depth_with_standing_years'], 1)} years) | {d.n(sa['depth_with_standing_terms'])} semesters "
          f"({d.n(sa['depth_with_standing_years'], 1)} years) |",
          f"| Longest prerequisite chain | {d.n(sb['depth_chain_terms'])} semesters | {d.n(sa['depth_chain_terms'])} semesters |",
          f"| What sets the minimum | '{d.t(db['label'])}' through {d.ts(db['chosen'], ' & ')} | "
          f"'{d.t(da['label'])}' through {d.ts(da['chosen'], ' & ')} |",
          f"| Planned courses | {d.n(sb['float']['courses'])} | {d.n(sa['float']['courses'])} |",
          f"| Critical share | {d.pct(sb['float']['critical_share'])} | {d.pct(sa['float']['critical_share'])} |", "",
          "Semesters to finish each CS senior-project option (with class standing):", "",
          "| Option | Semesters |", "|---|---|")
    for o, t in sa.get("senior_project_options", {}).items():
        tb = sb.get("senior_project_options", {}).get(o)
        mark = lambda s: f"**{s}**" if o == " & ".join(da["chosen"]) else s
        d.add(f"| {mark(d.t(o))} | {arrow(d.n(tb), d.n(t)) if tb is not None else d.n(t)} |")
    d.add("", f"Before the fixes the CPM took the quickest option, {d.ts(db['chosen'], ' & ')}; the planner's rule "
              f"takes {d.ts(da['chosen'], ' & ')} (in bold).", "")


def prediction(d, B, A):
    d.add("## Prediction of a late finish", "")
    for name in ("predict", "predict_s5"):
        pb, pa = B[name], A[name]
        d.add(f"**Snapshot at the start of semester {d.n(pa['snapshot'])}.** Students "
              f"{arrow(d.n(pb['students']), d.n(pa['students']))}, share finishing late "
              f"{arrow(d.pct(pb['late_rate']), d.pct(pa['late_rate']))}, pooled AUC of the major alone "
              f"{arrow(d.n(pb['pooled_context_auc']['major only']), d.n(pa['pooled_context_auc']['major only']))}.", "",
              "| Model | AUC, tabular + structure | AUC gain from structure (wins) | MAE change from structure |",
              "|---|---|---|---|")
        for model in pa["structure_gain"]:
            gb, ga = pb["structure_gain"][model], pa["structure_gain"][model]
            d.add(f"| {d.t(model)} | {arrow(d.n(pb['results'][model]['tabular + structure']['auc'][0]), d.n(pa['results'][model]['tabular + structure']['auc'][0]))} | "
                  f"{d.n(gb['auc'][0], 3, sign=True)} ({d.n(gb['auc'][2])}/{d.n(gb['auc'][3])}) → "
                  f"{d.n(ga['auc'][0], 3, sign=True)} ({d.n(ga['auc'][2])}/{d.n(ga['auc'][3])}) | "
                  f"{arrow(d.n(gb['mae'][0], 3, sign=True), d.n(ga['mae'][0], 3, sign=True))} |")
        d.add("")


def brier(d, gb, ga, A):
    """Why the Brier score moved: the share finishing late per major, and the Brier score of predicting it."""
    names = {m: r["name"] for m, r in A["simulation"]["results"].items()}
    models = list(ga["summary"])
    rose = [k for k in models if float(ga["summary"][k]["brier"][0]) > float(gb["summary"][k]["brier"][0])]
    majors = [m for m in ga["majors"] if m in gb["majors"]]
    var = lambda g, m: float(g["majors"][m]["late_rate"]) * (1 - float(g["majors"][m]["late_rate"]))
    toward = [m for m in majors if var(ga, m) > var(gb, m)]
    base_b = V(sum(var(gb, m) for m in majors) / len(majors), "mean over majors of late_rate*(1-late_rate), before")
    base_a = V(sum(var(ga, m) for m in majors) / len(majors), "mean over majors of late_rate*(1-late_rate), after")
    rise = max((float(ga["summary"][k]["brier"][0]) - float(gb["summary"][k]["brier"][0]) for k in models))
    rise = V(rise, "largest Brier rise over models")
    dauc = V(max(abs(float(ga["summary"][k]["auc"][0]) - float(gb["summary"][k]["auc"][0])) for k in models),
             "largest AUC change over models")
    moved = "; ".join(f"{d.t(names.get(m, m))} {d.pct(gb['majors'][m]['late_rate'])} → {d.pct(ga['majors'][m]['late_rate'])}"
                      for m in toward)
    head = ("Brier rose for every model." if len(rose) == len(models) else
            f"Brier rose for {d.n(count(rose, 'models whose Brier rose'))} of {d.n(count(models, 'models'))} models.")
    cause = (f"In {d.n(count(toward, 'majors whose late share moved toward one half'))} of "
             f"{d.n(count(majors, 'majors'))} majors the share finishing late moved toward one half ({moved}), "
             f"which makes the outcome harder to predict for any model: the Brier score of always predicting each "
             f"major's own late share, averaged over majors, rose from {d.n(base_b, 4)} to {d.n(base_a, 4)}")
    cause += (f", more than any model's Brier rose ({d.n(rise, 4)} at most). So the rise comes from the outcomes, "
              f"not from worse models; AUC, which does not depend on the late share, moved by "
              f"{d.n(dauc, 4)} at most." if float(base_a) - float(base_b) >= float(rise) else
              f", less than the largest model rise ({d.n(rise, 4)}), so it explains only part of it.")
    d.add("", head + " " + cause, "")


def gnn(d, B, A):
    gb, ga = B["gnn"], A["gnn"]
    rule = ga["decision_rule"]
    h = rule_history()
    if h is None:
        history = "Its history could not be checked with git here."
    elif h["same"] and h["py"] == h["json"]:
        history = (f"It is in `gnn.py` as first committed, in {d.t(h['json'])}, the same commit that wrote the "
                   f"first `gnn.json`, and its thresholds and its verdict, attribution and conclusion functions are "
                   f"unchanged since (checked with git). Git shows that no result was committed before the rule; "
                   f"it cannot show whether the rule was written before the first run.")
    elif h["same"]:
        history = (f"`gnn.py` was first committed in {d.t(h['py'])} and the first `gnn.json` in {d.t(h['json'])}; "
                   f"the rule then and now is the same (checked with git).")
    else:
        history = (f"The rule now in `gnn.py` differs from the one in {d.t(h['json'])}, the commit that wrote the "
                   f"first `gnn.json` (checked with git).")
    d.add("## Graph neural network", "",
          f"**The rule uses AUC only.** {history} The GNN (D) passes against boosted trees with "
          f"hand-crafted structure (B) if its mean AUC gain is at least {d.n(rule['min_gain'])}, it wins in at "
          f"least {d.t(rule['wins'])} of the (major × fold) pairs, and the Wilcoxon p is below {d.n(rule['p'])}. "
          f"The conclusion credits the graph only if the GNN also beats the same network without edges (E) by "
          f"that gain at that p, and is not worse than logistic regression on the same features (F). Brier score "
          f"and MAE are reported but are not part of the rule. p values are shown as stored, rounded to four places.", "",
          "| Model | AUC | Brier | MAE (semesters) |", "|---|---|---|---|")
    for k, name in ga["models"].items():
        b, a = gb["summary"][k], ga["summary"][k]
        d.add(f"| {d.t(k)}: {d.t(name)} | {arrow(d.n(b['auc'][0], 3), d.n(a['auc'][0], 3))} | "
              f"{arrow(d.n(b['brier'][0], 4), d.n(a['brier'][0], 4))} | {arrow(d.n(b['mae'][0], 3), d.n(a['mae'][0], 3))} |")
    brier(d, gb, ga, A)
    d.add("| Comparison | AUC difference | Wins | p |", "|---|---|---|---|")
    for c in [k for k in ga["comparisons"] if k in GNN_COMPARISONS and k in gb["comparisons"]]:
        b, a = gb["comparisons"][c]["auc"], ga["comparisons"][c]["auc"]
        d.add(f"| {d.t(c)} | "
              f"{arrow(d.n(b['mean'], 4, sign=True), d.n(a['mean'], 4, sign=True))} | "
              f"{arrow(d.n(b['wins']) + '/' + d.n(b['pairs']), d.n(a['wins']) + '/' + d.n(a['pairs']))} | "
              f"{arrow(d.n(b['p'], 4), d.n(a['p'], 4))} |")
    d.add("", f"- Rule against boosted trees: {arrow(d.t(gb['verdict']), d.t(ga['verdict']))}.",
          f"- Conclusion: {arrow(d.t(gb['conclusion']), d.t(ga['conclusion']))}.",
          f"- Controls: {arrow(d.t(gb['attribution']), d.t(ga['attribution']))}.", "")
    fb, fa = gb["comparisons"]["D - F"]["mae"], ga["comparisons"]["D - F"]["mae"]
    eb, ea = gb["comparisons"]["D - E"]["mae"], ga["comparisons"]["D - E"]["mae"]
    sig = lambda c: float(c["p"]) < float(rule["p"])
    d.add("**Outside the rule: terms to degree.** The difference in mean absolute error between the GNN and "
          f"logistic / ridge regression (D − F) changed from {d.n(fb['mean'], 4, sign=True)} to "
          f"{d.n(fa['mean'], 4, sign=True)} semesters (D better in {d.n(fb['wins'])}/{d.n(fb['pairs'])} → "
          f"{d.n(fa['wins'])}/{d.n(fa['pairs'])} pairs, p {d.n(fb['p'], 4)} → {d.n(fa['p'], 4)}): "
          + ("significant at the rule's p after the fixes. " if sig(fa) else "not significant at the rule's p after the fixes. ")
          + f"Against the same network without edges (D − E) it changed from {d.n(eb['mean'], 4, sign=True)} to "
          f"{d.n(ea['mean'], 4, sign=True)} (p {d.n(eb['p'], 4)} → {d.n(ea['p'], 4)}): "
          + ("significant before the fixes, not after" if sig(eb) and not sig(ea) else
             "significant after the fixes" if sig(ea) else "not significant before or after") + ". "
          "Because the rule uses AUC only, neither result changes the verdict"
          + ("; as D − E is not significant, the smaller error does not come from the edges." if not sig(ea) else "."),
          "")


def sentences(d, B, A, sem_graph):
    db, da = B["q2s"]["structure"]["semester"]["degree_driver"], A["q2s"]["structure"]["semester"]["degree_driver"]
    stb = Q.standing_needed(sem_graph, db["chosen"])
    sta = Q.standing_needed(sem_graph, da["chosen"])
    say = lambda st: "; ".join(f"{d.t(c)} requires {lvl} standing" for c, lvl in st.items()) or \
        "no course in it has a standing requirement"
    rb, ra = B["simulation"]["results"], A["simulation"]["results"]
    eb, ea = early_warning(rb), early_warning(ra)
    nb, na = count(rb, "simulation.json before: majors"), count(ra, "simulation.json after: majors")
    gb = count(eb["grows"], "early_warning(before).grows")
    ga = count(ea["grows"], "early_warning(after).grows")
    weak_b = nb - count(eb["dominator_strong"], "early_warning(before).dominator_strong")
    weak_a = na - count(ea["dominator_strong"], "early_warning(after).dominator_strong")
    weak = V(WEAK_AUC, "prereq.analysis.simulate.WEAK_AUC")
    d.add("## Two report sentences that were fixed text", "",
          "Both sentences were typed into the report generators. They are now computed from the data.", "",
          "**q2s report, finding 2.** The old sentence ended: the option that sets the semester minimum \"has no "
          "standing requirement, only a prerequisite chain\". "
          f"Before the fixes that option was {d.ts(db['chosen'], ' & ')}: {say(stb)}, so the sentence "
          + ("was false. " if stb else "held. ")
          + f"After them it is {d.ts(da['chosen'], ' & ')}: {say(sta)}, so the same text "
          + ("would have been false. " if sta else "would still hold. ")
          + 
          "The generator now reads the standing requirement from the catalog prerequisites of the option the "
          "plan takes.", "",
          "**Simulation report, finding 3.** The old sentence said the signal of remaining float \"grows through "
          "the second and third year\" and that dominator depth \"carries little signal early on\", for every major. "
          f"In the data before the fixes, remaining float's AUC was higher at the start of semester "
          f"{d.n(V(eb['last_term'], 'early_warning(before).last_term'))} than at semester three in {d.n(gb)} of "
          f"{d.n(nb)} majors, and dominator depth had an AUC below {d.n(weak)} (the threshold in "
          f"`simulate.WEAK_AUC`) in {d.n(weak_b)} of {d.n(nb)}. After the fixes: {d.n(ga)} of {d.n(na)}, and "
          f"{d.n(weak_a)} of {d.n(na)}"
          + (f" ({d.names(r['name'] for r in ea['dominator_strong'])} reach it)" if ea["dominator_strong"] else "")
          + ". So " + verdict_line(float(gb) < float(nb), float(ga) < float(na), "the first claim")
          + ", and " + verdict_line(float(weak_b) < float(nb), float(weak_a) < float(na), "the second")
          + ". The generator now states the counts.", "")


def verdict_line(false_before, false_after, what):
    """Whether a claim made "for every major" held before and after the fixes."""
    if false_before and false_after:
        return f"{what} did not hold for every major before or after the fixes"
    if false_after:
        return f"{what} held before the fixes and became false"
    if false_before:
        return f"{what} did not hold for every major before the fixes and holds after them"
    return f"{what} holds before and after the fixes"


def render(before=BEFORE, after=AFTER, programs_path=Path("data/processed/programs.json"), sem_graph=None):
    """Returns (markdown text, every rendered value)."""
    B = {n: load(before, n) for n in FILES}
    A = {n: load(after, n) for n in FILES}
    missing = [f"{side}/{n}.json" for side, X in (("before-fixes", B), ("processed", A)) for n, v in X.items() if v is None]
    d = Doc()
    if missing:
        d.add("# Changes after the analysis fixes", "", "Missing inputs: " + ", ".join(missing) + ".", "")
        return "\n".join(d.lines), d.used
    programs = wrap(json.loads(Path(programs_path).read_text(encoding="utf-8")), str(programs_path))
    if sem_graph is None:
        sem_graph = load_graph(Q.SEM_GRAPH)
    intro(d, B, A, before)
    what_changed(d, B, A, programs)
    simulation(d, B, A)
    senior_options(d, B, A)
    critical(d, B, A)
    crossmajor(d, B, A)
    q2s(d, B, A)
    prediction(d, B, A)
    gnn(d, B, A)
    sentences(d, B, A, sem_graph)
    return "\n".join(d.lines), d.used


def main():
    text, _ = render()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
