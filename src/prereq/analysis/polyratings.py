"""Polyratings reviews per elective course: coverage, reported grades and student rating (stage 1: data only).

Source: the Polyratings dump (AGPL-3.0), downloaded at a pinned commit by scripts/fetch_polyratings.py into
data/raw/polyratings/ (gitignored). Polyratings rates professors; each review is filed under a course code.

Privacy: everything written is per course. Professor ids are used in memory to count distinct professors and
are never written; names and review text are never read into the output.

Words: "reported grades" is the grade a reviewer self-reports; "student rating" is the review's overallRating
(0-4). The one label word per shown course (grade_label, below) is named "<label> by reported grades" wherever it
is shown; no other number here is called by such a word.

Scope: every course in a group flagged `elective` in programs.json, in a major's groups or in one of its
concentrations, for the 8 majors, except groups whose label contains "External" (EXTERNAL_RE).

Reviews to semester courses:
  - a semester code (4 digits) counts for its course (cross-listed codes resolved as in the graph);
  - a quarter code counts only if the quarter-to-semester mapping gives exactly one semester course and no
    other quarter course maps to that semester course. The mapping is q2s's consolidated alignment (official
    mapping, then Formerly notes, then requirement text: prereq.analysis.q2s.alignment, "aligned") applied to
    every subject, not only CSC and MATH. Quarter codes joined by a slash in one note ("CPE/CSC 357") are one
    cross-listed course, not a merge.
  - excluded and counted: one quarter course to several semester courses (one_to_many), several quarter courses
    to one semester course (merged, reported per semester course, not pooled), "no semester equivalent"
    (no_equivalent), and codes no source maps (missing).
  - a correction layer, here only (q2s.json and q2s.py are not touched; the embedding evaluation uses q2s as
    its truth). The official CSC document is a requirement-equivalence table, not a succession list, so:
      formerly-over-official      where a Formerly note shares no target with the official mapping, the note wins;
      lecture-lab                 a lecture's own lab is dropped from its targets (CSC 1001, CSC 1001L -> CSC 1001);
      requirement-text-no-merge   a code known only from requirement text ("EE 225 or EE 3255") does not make
                                  a merge: it is excluded itself when its course has another predecessor.

Copied-average reviews: a review whose three ratings equal its professor's averages exactly ("copied"). A
review form gives whole numbers 0-4, so a rating with a fraction is also noted ("fractional"). Every number
is given for every review set (VARIANTS); this module does not choose between them.

Privacy rule, for every output: a course's A-share and student rating (raw and shrunk) are written only if, in
that review set, it has at least 2 distinct professors and the professor with the most reviews has at most 75%
of its reviews (values_allowed, MAX_PROFESSOR_SHARE). Otherwise counts only; no professor's share is written.

Display set: `recent` (posted 2022 or later, not copied, no fractional rating). A course is shown when it passes
the privacy rule and has at least 5 letter-graded reviews; display.json carries A-share and student rating
values only for shown courses, counts only for the rest.

Shrinkage, per signal, n = reviews with a usable value (A-share: a letter grade A-F; student rating: a number):
    shrunk = (sum + C * prior) / (n + C),  C = 10,  prior = the mean over every counted in-scope review.

Label by reported grades (display.json and the planner only; shown courses only): the mean of the letter grades
(GRADE_LABELS["points"]: A=4 ... F=0; A+/A- count as A, and so on; CR, NC, W, N/A and any other value are left
out and counted), shrunk with GRADE_LABELS["C"] toward the prior = the mean over every letter grade of the shown
courses (points / n, both written). Label: "Easy" if shrunk >= upper, "Hard" if shrunk < lower, else "Medium".
The planner computes the same label from the same constant (web/index.html, polyGrade).

Run from the repo root (after scripts/fetch_polyratings.py):
    PYTHONPATH=src .venv/bin/python -m prereq.analysis.polyratings

Writes: data/processed/polyratings/electives.json, data/processed/polyratings/display.json,
        docs/analysis/polyratings.md, web/polyratings_data.js (the planner's copy of the shown courses),
        web/polyratings/NOTICE and LICENSE (served with it)
"""
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from bs4 import BeautifulSoup

from prereq.analysis.choice import load_graph
from prereq.analysis.dominance import spearman
from prereq.analysis.q2s import canonical_semester, source_text_pairs
from prereq.graph.build import crosslist_aliases
from prereq.graph.quarter import NOTE_RE, QUARTER_DIR, REF_RE, build_mapping
from prereq.parse.normalize import normalize

DUMP = Path("data/raw/polyratings/professor-dump.json")
PROGRAMS = Path("data/processed/programs.json")
SEM_GRAPH = Path("data/processed/graph.json")
SEM_ROWS = Path("data/interim/courses_raw.json")
OFFICIAL = Path("data/processed/official_mapping.json")
OUT_DIR = Path("data/processed/polyratings")
OUT_JSON = OUT_DIR / "electives.json"
OUT_DISPLAY = OUT_DIR / "display.json"
OUT_MD = Path("docs/analysis/polyratings.md")
OUT_WEB = Path("web/polyratings_data.js")
# NOTICE and LICENSE served with the planner (GitHub Pages serves web/ only): the coverage line links the NOTICE
OUT_WEB_DIR = Path("web/polyratings")
# The planner's per-course fields (shown courses only): raw counts for the line under a course, the shrunk A-share
# only for the sort control.
WEB_KEYS = ("n_reviews", "n_graded", "n_a", "n_rated", "mean_rating", "n_professors", "first_year", "last_year",
            "grade_counts", "grade_mean_shrunk", "grade_label")

# Same pin as scripts/fetch_polyratings.py (tests/test_polyratings.py checks they agree).
REPO = "Polyratings/polyratings-data"
BRANCH = "data"
SHA = "d17883428713b458a15d26a362d0f2994c12e888"
DUMP_BLOB = "dd71db8bcbb0105fad1f757e92385405fb98eabf"
LICENCE_URL = f"https://github.com/{REPO}/blob/{SHA}/LICENSE"

MAJORS = ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]
C = 10
LETTERS = ["A", "B", "C", "D", "F"]
RATINGS = ["overallRating", "presentsMaterialClearly", "recognizesStudentDifficulties"]   # review
AVERAGES = ["overallRating", "materialClear", "studentDifficulties"]                     # professor
VARIANTS = {
    "all": "every review",
    "excl_copied": "without reviews whose three ratings equal the professor's averages exactly",
    "excl_copied_or_fractional": "without copied reviews and without reviews with a fractional rating",
    "recent": "posted in 2022 or later, not copied, no fractional rating",
}
DISPLAY_SET = "recent"
# The label by reported grades: the one place for C, the points and the cutoffs (chosen by the project owner). The
# export writes it into display.json and web/polyratings_data.js (grade_labels); the planner reads it from there.
GRADE_LABELS = {
    "C": 10,
    "points": {"A": 4, "B": 3, "C": 2, "D": 1, "F": 0},
    "upper": 3.59,     # shrunk mean >= upper: "Easy"
    "lower": 3.30,     # shrunk mean <  lower: "Hard"; otherwise "Medium"
}
LABEL_NAMES = ("Easy", "Medium", "Hard")
EXTERNAL_RE = re.compile(r"external", re.I)     # elective groups with this in the label are out of scope
SEMESTER_RE = re.compile(r"^[A-Z]{2,5} \d{4}[A-Z]?$")
QUARTER_RE = re.compile(r"^[A-Z]{2,5} \d{3}[A-Z]?$")
ERA_YEAR = 2022            # periods: posted before ERA_YEAR, and from ERA_YEAR on
ERA_MIN_GRADED = 10        # era comparison: letter-graded reviews needed in each period
SHOW_MIN_GRADED = 5        # display threshold: letter-graded reviews ...
SHOW_MIN_PROFESSORS = 2    # ... from at least this many distinct professors
AUDIT_SUBJECTS = ("CSC", "CPE", "DATA", "EE")
# Privacy rule for every output: a course's A-share and student rating (raw and shrunk) are written only if, in
# that review set, it has at least MIN_PROFESSORS distinct professors and the professor with the most reviews has
# at most MAX_PROFESSOR_SHARE of its reviews. Otherwise the course carries counts only. No share is written.
MIN_PROFESSORS = 2
MAX_PROFESSOR_SHARE = 0.75
VALUE_KEYS = ("a_share", "a_share_shrunk", "mean_rating", "mean_rating_shrunk")
PRIVACY_RULE = (f"A course's A-share and student rating (raw and shrunk) are written only if, in that review set, "
                f"it has at least {MIN_PROFESSORS} distinct professors and the professor with the most reviews has "
                f"at most {MAX_PROFESSOR_SHARE:.0%} of the course's reviews; otherwise only its counts (reviews, "
                f"letter-graded reviews, professors, years) are written.")
YEAR_BUCKETS = [(0, 0, "0"), (1, 4, "1-4"), (5, 9, "5-9"), (10, None, "10+")]
STATUSES = ["counted", "one_to_many", "merged", "no_equivalent", "missing"]


# ======================= scope =======================

def kept_group(g):
    """An elective group in scope: flagged `elective` and no "External" in its label."""
    return bool(g.get("elective")) and not EXTERNAL_RE.search(g.get("label") or "")


def elective_scope(programs):
    """course -> sorted majors listing it in a kept elective group; and per major the course counts."""
    courses, per_major = defaultdict(set), {}
    for major in MAJORS:
        m = programs[major]
        general = {c for g in m["groups"] if kept_group(g) for o in g["options"] for c in o}
        conc = {c for k in m.get("concentrations", []) for g in k["groups"] if kept_group(g)
                for o in g["options"] for c in o}
        per_major[major] = {"general": len(general), "concentrations_only": len(conc - general),
                            "total": len(general | conc)}
        for c in general | conc:
            courses[c].add(major)
    return {c: sorted(v) for c, v in courses.items()}, per_major


def elective_groups(programs):
    """Every group flagged `elective` (kept or not), major groups first, then each concentration's, in catalog
    order."""
    out = []
    for major in MAJORS:
        m = programs[major]
        places = [("major groups", m["groups"])] + [(k["name"], k["groups"]) for k in m.get("concentrations", [])]
        for where, groups in places:
            for g in groups:
                if not g.get("elective"):
                    continue
                codes = sorted({c for o in g["options"] for c in o})
                out.append({"major": major, "where": where, "group": g["id"], "label": g.get("label"),
                            "section": g.get("section"), "kept": kept_group(g), "codes": codes, "courses": len(codes),
                            "subjects": dict(sorted(Counter(c.split()[0] for c in codes).items()))})
    return out


# ======================= mapping =======================

QUARTER_CROSSLIST_RE = re.compile(r"Crosslisted as ((?:[A-Z]{2,4}\s*/\s*)+[A-Z]{2,4})\s*(\d{3}[A-Z]?)\b")


def quarter_crosslistings(quarter_dir=QUARTER_DIR):
    """'Crosslisted as CPE/CSC 357' in the quarter catalog pages (CSC and MATH only) -> lists of codes."""
    out = []
    for path in sorted(quarter_dir.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for block in soup.select("div.courseblock"):
            m = QUARTER_CROSSLIST_RE.search(normalize(block.get_text(" ", strip=True)))
            if m:
                out.append([f"{p.strip()} {m.group(2)}" for p in m.group(1).split("/")])
    return out


def quarter_alias_groups(sem_rows, crosslistings=()):
    """Quarter codes of one cross-listed course -> one key (the smallest code). Two sources: codes joined by a
    slash in one Formerly/Replaced note ("Formerly CPE/CSC 357"), and the quarter catalog's own
    "Crosslisted as" notes (crosslistings)."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x

    for r in sem_rows:
        for m in NOTE_RE.finditer(normalize(r["description"] or "")):
            prefixes = None
            for ref in REF_RE.finditer(m.group(2)):
                if ref.group(1):
                    prefixes, number = ref.group(1).split("/"), ref.group(2)
                elif prefixes:
                    number = ref.group(3)
                else:
                    continue
                codes = [f"{p} {number}" for p in prefixes]
                for c in codes[1:]:
                    parent[find(c)] = find(codes[0])
    for codes in crosslistings:
        for c in codes[1:]:
            parent[find(c)] = find(codes[0])
    members = defaultdict(list)
    for c in parent:
        members[find(c)].append(c)
    return {c: min(group) for group in members.values() if len(group) > 1 for c in group}


def mapping_sources(sem_rows, sem_graph, official):
    """The three sources, in q2s's order, each quarter code -> sorted canonical semester targets."""
    sem_ids = {n["id"] for n in sem_graph["nodes"]}
    alias = crosslist_aliases(sem_rows)
    canon = lambda m: {q: sorted({canonical_semester(alias.get(s, s), sem_ids) for s in v}) for q, v in m.items()}
    return {"official": canon(official["mapping"]),
            "formerly": canon(build_mapping(sem_rows)),
            "req-text": canon(source_text_pairs(sem_graph)[0])}


def consolidate(sources):
    """quarter code -> (targets, source): the first source in q2s's order that names the code."""
    out = {}
    for name, src in sources.items():
        for q, targets in src.items():
            out.setdefault(q, (targets, name))
    return out


def corrected_mapping(source_maps):
    """The consolidated mapping with the correction layer's two target rules applied.

    Returns (quarter code -> targets, quarter code -> source, weak codes, target changes). Weak codes are known
    from requirement text only; quarter_status keeps them from making a merge (requirement-text-no-merge)."""
    base = consolidate(source_maps)
    qmap = {q: list(t) for q, (t, _) in base.items()}
    src = {q: name for q, (_, name) in base.items()}
    official, formerly = source_maps.get("official", {}), source_maps.get("formerly", {})
    changes = []
    for q in sorted(formerly):
        if src.get(q) == "official" and not set(official[q]) & set(formerly[q]):
            changes.append({"code": q, "before": qmap[q], "after": formerly[q], "rule": "formerly-over-official"})
            qmap[q], src[q] = list(formerly[q]), "formerly"
    for q in sorted(qmap):
        kept = [c for c in qmap[q] if not (c.endswith("L") and c[:-1] in qmap[q])]
        if kept != qmap[q]:
            changes.append({"code": q, "before": qmap[q], "after": kept, "rule": "lecture-lab"})
            qmap[q] = kept
    weak = {q for q in qmap if q not in official and q not in formerly}
    return qmap, src, weak, changes


def quarter_mapping(sem_rows, sem_graph, official):
    """quarter code -> (sorted semester targets, source), every subject; q2s's precedence and canonical ids."""
    return consolidate(mapping_sources(sem_rows, sem_graph, official))


def semester_canon(sem_rows, sem_graph):
    sem_ids = {n["id"] for n in sem_graph["nodes"]}
    alias = crosslist_aliases(sem_rows)
    return lambda code: canonical_semester(alias.get(code, code), sem_ids)


def predecessors(qmap, groups):
    """semester course -> the quarter codes whose only target it is. A quarter course that splits into several
    semester courses is a one-to-many case, so it does not make a merge."""
    preds = defaultdict(list)
    for q, targets in sorted(qmap.items()):
        if len(targets) == 1:
            preds[targets[0]].append(q)
    return preds


def quarter_status(qmap, groups, weak=frozenset()):
    """quarter code -> (status, semester targets) under the rule above. A weak code (requirement text only) does
    not make a merge for the others; it counts itself only if it is its course's one predecessor."""
    preds = {s: {groups.get(q, q) for q in qs} for s, qs in predecessors(qmap, groups).items()}
    strong = {s: {groups.get(q, q) for q in qs if q not in weak} for s, qs in predecessors(qmap, groups).items()}
    out = {}
    for q, targets in qmap.items():
        if not targets:
            out[q] = ("no_equivalent", [])
        elif len(targets) > 1:
            out[q] = ("one_to_many", targets)
        elif len((preds if q in weak else strong)[targets[0]]) > 1:
            out[q] = ("merged", targets)
        else:
            out[q] = ("counted", targets)
    return out


def classify(code, qstatus, canon):
    """A review's course code -> (status, semester targets)."""
    if SEMESTER_RE.match(code):
        return "counted", [canon(code)]
    if QUARTER_RE.match(code) and code in qstatus:
        return qstatus[code]
    return "missing", []


# ======================= reviews =======================

def post_year(text):
    """'2014-03-01T08:00:00.000Z' or 'Wed Mar 11 2026 01:13:11 GMT+0000 (...)' -> the year."""
    m = re.match(r"^(\d{4})-\d\d-\d\d", text) or re.match(r"^[A-Z][a-z]{2} [A-Z][a-z]{2} \d\d (\d{4}) ", text)
    if not m:
        raise ValueError(f"unknown postDate format: {text!r}")
    return int(m.group(1))


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def reviews_of(professors):
    """Flatten the dump to the fields used. The professor id stays in memory only (distinct counts)."""
    out = []
    for p in professors:
        for code, rs in p["reviews"].items():
            for r in rs:
                ratings = [r.get(f) for f in RATINGS]
                out.append({
                    "code": code.strip(),
                    "prof": p["id"],
                    "year": post_year(r["postDate"]),
                    "grade": r.get("grade"),
                    "rating": r["overallRating"] if is_number(r.get("overallRating")) else None,
                    "triple": tuple(ratings),
                    "copied": all(is_number(x) and x == p.get(a) for x, a in zip(ratings, AVERAGES)),
                    "fractional": any(is_number(x) and not float(x).is_integer() for x in ratings),
                })
    return out


def in_variant(r, variant):
    if variant == "recent":
        return r["year"] >= ERA_YEAR and not r["copied"] and not r["fractional"]
    if variant == "excl_copied":
        return not r["copied"]
    if variant == "excl_copied_or_fractional":
        return not r["copied"] and not r["fractional"]
    return True


def shrink(total, n, prior, c=C):
    return (total + c * prior) / (n + c)


def r4(x):
    return None if x is None else round(x, 4)


def grade_bucket(g):
    return g if g in LETTERS else "other"


def letter(grade):
    """A reported grade -> its base letter A-F ("A-" and "A+" -> "A"), or None for CR, NC, W, N/A and the rest."""
    if not isinstance(grade, str):
        return None
    g = grade.strip().upper()
    if len(g) == 2 and g[1] in "+-":
        g = g[0]
    return g if g in GRADE_LABELS["points"] else None


def grade_counts(rs):
    """Letter grades per base letter (every letter present, in A-F order) and the number of non-letter grades."""
    letters = [letter(r["grade"]) for r in rs]
    counts = Counter(g for g in letters if g)
    return {g: counts[g] for g in GRADE_LABELS["points"]}, sum(g is None for g in letters)


def grade_points(counts, cfg=GRADE_LABELS):
    return sum(cfg["points"][g] * k for g, k in counts.items()), sum(counts.values())


def grade_shrunk(counts, prior_points, prior_n, cfg=GRADE_LABELS):
    """(points + C * prior) / (n + C), prior = prior_points / prior_n; the planner's polyGrade does the same sums
    in the same order, so the two agree to the last bit."""
    points, n = grade_points(counts, cfg)
    return (points + cfg["C"] * (prior_points / prior_n)) / (n + cfg["C"])


def grade_label(shrunk, cfg=GRADE_LABELS):
    return "Easy" if shrunk >= cfg["upper"] else "Hard" if shrunk < cfg["lower"] else "Medium"


def values_allowed(rs, min_professors=MIN_PROFESSORS, max_share=MAX_PROFESSOR_SHARE):
    """The privacy rule: at least min_professors distinct professors, and no professor has more than max_share of
    the reviews. Only the verdict leaves this function."""
    per_prof = Counter(r["prof"] for r in rs)
    return len(per_prof) >= min_professors and max(per_prof.values()) <= max_share * len(rs)


def course_signals(rs, priors):
    """Counts always; grade counts, A-share and student rating only if the course passes values_allowed (the grade
    counts give the A-share away)."""
    years = sorted(r["year"] for r in rs)
    grades = Counter(grade_bucket(r["grade"]) for r in rs)
    graded = sum(grades[g] for g in LETTERS)
    rated = [r["rating"] for r in rs if r["rating"] is not None]
    out = {
        "n_reviews": len(rs),
        "n_professors": len({r["prof"] for r in rs}),
        "first_year": years[0] if years else None,
        "last_year": years[-1] if years else None,
        "median_year": (float(median(years)) if years else None),
        "n_graded": graded,
        "n_rated": len(rated),
        "values": bool(rs) and values_allowed(rs),
    }
    if out["values"]:
        out.update({
            "grades": {g: grades[g] for g in LETTERS + ["other"]},
            "a_share": r4(grades["A"] / graded) if graded else None,
            "a_share_shrunk": r4(shrink(grades["A"], graded, priors["a_share"])),
            "mean_rating": r4(sum(rated) / len(rated)) if rated else None,
            "mean_rating_shrunk": r4(shrink(sum(rated), len(rated), priors["student_rating"])),
        })
    return out


def pool_priors(rs):
    graded = [r for r in rs if r["grade"] in LETTERS]
    rated = [r["rating"] for r in rs if r["rating"] is not None]
    return {"a_share": sum(r["grade"] == "A" for r in graded) / len(graded) if graded else 0.0,
            "student_rating": sum(rated) / len(rated) if rated else 0.0}


def bucket(n):
    for lo, hi, name in YEAR_BUCKETS:
        if n >= lo and (hi is None or n <= hi):
            return name


def shares(counter):
    total = sum(counter.values())
    return {k: {"n": v, "share": r4(v / total) if total else None} for k, v in sorted(counter.items())}


def analyse(professors, scope, per_major, qmap, groups, canon, titles=None, sources=None, source_maps=None,
            elective_group_list=None, weak=frozenset(), raw_qmap=None, target_changes=()):
    """Everything written, as one dict. Pure: the tests call it on hand-made fixtures.

    qmap: quarter code -> semester targets; groups: quarter code -> cross-listing key; canon: semester code ->
    graph id; sources: quarter code -> which mapping source gave it (for the report); source_maps: each
    source's own map (for the zero-review audit); elective_group_list: elective_groups(programs); weak, raw_qmap,
    target_changes: the correction layer (corrected_mapping) and the mapping before it."""
    titles, sources = titles or {}, sources or {}
    source_maps = source_maps or {"given": qmap}
    elective_group_list = elective_group_list or []
    qstatus = quarter_status(qmap, groups, weak)
    preds = predecessors(qmap, groups)
    reviews = reviews_of(professors)
    for r in reviews:
        r["status"], r["targets"] = classify(r["code"], qstatus, canon)
    in_scope = lambda r: r["status"] == "counted" and r["targets"][0] in scope
    scope_subjects = sorted({c.split()[0] for c in scope})

    courses = {c: {"title": titles.get(c), "majors": scope[c], "variants": {}} for c in sorted(scope)}
    priors, coverage, exclusions, years, single_prof, era, shown, privacy = {}, {}, {}, {}, {}, {}, {}, {}
    for v in VARIANTS:
        rs = [r for r in reviews if in_variant(r, v)]
        counted = [r for r in rs if in_scope(r)]
        priors[v] = {k: r4(x) for k, x in pool_priors(counted).items()}
        by_course = defaultdict(list)
        for r in counted:
            by_course[r["targets"][0]].append(r)
        for c in courses:
            courses[c]["variants"][v] = course_signals(by_course[c], priors[v])
        coverage[v] = {}
        for major in MAJORS:
            mine = [c for c in courses if major in scope[c]]
            b = Counter(bucket(courses[c]["variants"][v]["n_reviews"]) for c in mine)
            coverage[v][major] = {"courses": len(mine), **{name: b[name] for _, _, name in YEAR_BUCKETS}}
        single_prof[v] = sum(1 for c in courses if courses[c]["variants"][v]["n_professors"] == 1)
        sig = {c: courses[c]["variants"][v] for c in courses}
        privacy[v] = {m: {"courses": sum(m in scope[c] for c in courses),
                          "with_reviews": sum(m in scope[c] and sig[c]["n_reviews"] > 0 for c in courses),
                          "two_professors": sum(m in scope[c] and sig[c]["n_professors"] >= MIN_PROFESSORS
                                                for c in courses),
                          "values": sum(m in scope[c] and sig[c]["values"] for c in courses)} for m in MAJORS}
        years[v] = {str(y): n for y, n in sorted(Counter(r["year"] for r in counted).items())}
        exclusions[v] = exclusion_report(rs, scope, scope_subjects, preds, sources)
        era[v] = era_report(by_course)
        shown[v] = threshold_report(by_course, scope)
        if v == DISPLAY_SET:
            display = display_report(by_course, scope, elective_group_list, priors[v], titles)
    code_counts = Counter(r["code"] for r in reviews)
    corrections = correction_report(raw_qmap, qmap, groups, weak, target_changes, code_counts, scope) \
        if raw_qmap is not None else {"codes": {}, "by_rule": {}}
    audit = zero_review_audit({c: courses[c]["variants"]["all"]["n_reviews"] for c in courses}, source_maps, qstatus,
                              code_counts, titles)

    return {
        "meta": {
            "source": {"repo": f"https://github.com/{REPO}", "branch": BRANCH, "commit": SHA,
                       "file": "professor-dump.json", "blob": DUMP_BLOB, "licence": "AGPL-3.0"},
            "C": C,
            "privacy_rule": PRIVACY_RULE,
            "min_professors": MIN_PROFESSORS,
            "max_professor_share": MAX_PROFESSOR_SHARE,
            "priors": priors,
            "variants": VARIANTS,
            "grade_buckets": LETTERS + ["other"],
            "other_grade_values": sorted({r["grade"] for r in reviews if grade_bucket(r["grade"]) == "other"},
                                         key=str),
            "signals": {"a_share": "A / (A+B+C+D+F) among reported grades",
                        "mean_rating": "mean student rating (overallRating, 0-4)",
                        "shrunk": "(sum + C * prior) / (n + C); n = reviews with a usable value; "
                                  "prior = mean over every counted in-scope review of the variant"},
        },
        "scope": {"per_major": per_major, "courses": len(scope), "groups": elective_group_list or []},
        "courses": courses,
        "summary": {
            "dump": {"professors": len(professors), "reviews": len(reviews)},
            "coverage": coverage,
            "single_professor_courses": single_prof,
            "privacy": privacy,
            "exclusions": exclusions,
            "copied": copied_report(reviews, in_scope),
            "years": years,
            "era": era,
            "display_threshold": shown,
            "zero_review_audit": audit,
            "corrections": corrections,
        },
        "display": display,
    }


def correction_report(raw_qmap, qmap, groups, weak, target_changes, code_counts, scope):
    """Every quarter code whose (status, targets) the correction layer changes, the rule behind it, its reviews
    in the dump, and per rule the reviews it moves into or out of counted in-scope courses."""
    before, after = quarter_status(raw_qmap, groups), quarter_status(qmap, groups, weak)
    no_weak = quarter_status(qmap, groups)
    rules = defaultdict(list)
    for ch in target_changes:
        rules[ch["code"]].append(ch["rule"])
    rows = {}
    for q in sorted(set(before) | set(after)):
        b, a = before.get(q, ("missing", [])), after.get(q, ("missing", []))
        if b == a:
            continue
        rule = rules.get(q) or (["requirement-text-no-merge"] if no_weak.get(q) != a else ["follows from another change"])
        counted_in = lambda st: st[0] == "counted" and st[1][0] in scope
        rows[q] = {"before": {"status": b[0], "targets": b[1]}, "after": {"status": a[0], "targets": a[1]},
                   "rules": rule, "dump_reviews": code_counts.get(q, 0),
                   "in_scope_counted_before": counted_in(b), "in_scope_counted_after": counted_in(a)}
    by_rule = {}
    for name in ["formerly-over-official", "lecture-lab", "requirement-text-no-merge", "follows from another change"]:
        mine = {q: r for q, r in rows.items() if name in r["rules"]}
        by_rule[name] = {
            "codes": len(mine),
            "reviews_into_scope": sum(r["dump_reviews"] for r in mine.values()
                                      if r["in_scope_counted_after"] and not r["in_scope_counted_before"]),
            "reviews_out_of_scope": sum(r["dump_reviews"] for r in mine.values()
                                        if r["in_scope_counted_before"] and not r["in_scope_counted_after"]),
            "reviews_moved_between_in_scope_courses": sum(
                r["dump_reviews"] for r in mine.values() if r["in_scope_counted_before"] and r["in_scope_counted_after"]),
        }
    return {"codes": rows, "by_rule": by_rule}


def display_report(by_course, scope, group_list, priors, titles):
    """display.json: per in-scope course, counts always; A-share and student rating only when it is shown."""
    kept_groups = [g for g in group_list if g["kept"]]
    groups_of = defaultdict(list)
    for g in kept_groups:
        for c in g["codes"]:
            groups_of[c].append(g["group"])
    courses = {}
    for c in sorted(scope):
        rs = by_course.get(c, [])
        graded = [r for r in rs if r["grade"] in LETTERS]
        rated = [r["rating"] for r in rs if r["rating"] is not None]
        years = sorted(r["year"] for r in rs)
        e = {"title": titles.get(c), "majors": scope[c], "groups": sorted(set(groups_of[c])),
             "n_reviews": len(rs), "n_graded": len(graded), "n_rated": len(rated),
             "n_professors": len({r["prof"] for r in rs}),
             "first_year": years[0] if years else None, "last_year": years[-1] if years else None,
             "shown": shown_rule(rs),
             # before the share rule (stage 1c): at least 5 letter grades from at least 2 professors
             "shown_without_share_rule": passes_threshold(rs)}
        if e["shown"]:
            n_a = sum(r["grade"] == "A" for r in graded)
            e.update({"n_a": n_a, "a_share": r4(n_a / len(graded)),
                      "a_share_shrunk": r4(shrink(n_a, len(graded), priors["a_share"])),
                      "mean_rating": r4(sum(rated) / len(rated)) if rated else None,
                      "mean_rating_shrunk": r4(shrink(sum(rated), len(rated), priors["student_rating"]))})
        courses[c] = e
    # Label by reported grades: prior = every letter grade of the shown courses.
    shown = [c for c in courses if courses[c]["shown"]]
    counts = {c: grade_counts(by_course.get(c, [])) for c in shown}
    prior_points = sum(grade_points(counts[c][0])[0] for c in shown)
    prior_n = sum(grade_points(counts[c][0])[1] for c in shown)
    for c in shown:
        g = counts[c][0]
        points, n = grade_points(g)
        s = grade_shrunk(g, prior_points, prior_n)
        courses[c].update({"grade_counts": g, "grade_mean": r4(points / n), "grade_mean_shrunk": r4(s),
                           "grade_label": grade_label(s)})
    other = Counter(str(r["grade"]) for c in shown for r in by_course.get(c, []) if letter(r["grade"]) is None)
    last = max((courses[c]["last_year"] for c in shown), default=None)
    per_major = {m: {"courses": sum(m in courses[c]["majors"] for c in courses),
                     "shown": sum(m in courses[c]["majors"] and courses[c]["shown"] for c in courses),
                     "shown_without_share_rule": sum(m in courses[c]["majors"] and courses[c]["shown_without_share_rule"]
                                                     for c in courses)} for m in MAJORS}
    per_group = [{"major": g["major"], "group": g["group"], "label": g["label"], "where": g["where"],
                  "courses": len(g["codes"]), "shown": sum(courses[c]["shown"] for c in g["codes"] if c in courses)}
                 for g in kept_groups]
    return {
        "meta": {"set": DISPLAY_SET, "set_rule": VARIANTS[DISPLAY_SET],
                 "shown_rule": f"the privacy rule and at least {SHOW_MIN_GRADED} letter-graded reviews",
                 "privacy_rule": PRIVACY_RULE, "min_professors": MIN_PROFESSORS,
                 "max_professor_share": MAX_PROFESSOR_SHARE,
                 "C": C, "priors": priors,
                 "prior_rule": f"mean over every counted in-scope review of `{DISPLAY_SET}`",
                 "grade_labels": GRADE_LABELS,
                 "grade_prior": {"points": prior_points, "n": prior_n,
                                 "mean": r4(prior_points / prior_n) if prior_n else None},
                 "grade_rule": "mean of the letter grades (points), A+/A- as A and so on; shrunk = (points + C x "
                               "prior) / (n + C), prior = grade_prior.points / grade_prior.n, every letter grade of "
                               "the shown courses; grade_label from shrunk and grade_labels.upper (at or above) / .lower "
                               "(below) as in prereq.analysis.polyratings.grade_label",
                 "grade_non_letter": {"n": sum(other.values()), "values": dict(sorted(other.items()))},
                 "period": f"{ERA_YEAR}-{last}" if last else None,
                 "n_professors": "distinct professors among the course's reviews in the set (a count only)",
                 "not_shown": "counts only: no A-share or student rating values",
                 "source": {"repo": f"https://github.com/{REPO}", "branch": BRANCH, "commit": SHA,
                            "file": "professor-dump.json", "licence": "AGPL-3.0"}},
        "courses": courses,
        "coverage": {"per_major": per_major, "per_group": per_group},
    }


# ======================= stage 1b: era, display threshold, zero-review audit =======================

def shown_rule(rs):
    """display.json `shown`: the privacy rule and at least SHOW_MIN_GRADED letter-graded reviews."""
    return bool(rs) and values_allowed(rs) and sum(r["grade"] in LETTERS for r in rs) >= SHOW_MIN_GRADED


def era_split(rs, year=ERA_YEAR):
    """(reviews posted before `year`, reviews posted in `year` or later)."""
    return [r for r in rs if r["year"] < year], [r for r in rs if r["year"] >= year]


def a_share_of(rs):
    graded = [r for r in rs if r["grade"] in LETTERS]
    return len(graded), (sum(r["grade"] == "A" for r in graded) / len(graded) if graded else None)


def era_report(by_course, min_graded=ERA_MIN_GRADED):
    """Courses with at least min_graded letter-graded reviews in both periods: A-share in each, and how they move.

    A course's A-shares are written, and enter the statistics, only if it passes the privacy rule in both periods
    (the statistics over all qualifying courses would give a lone hidden course's difference away)."""
    rows = {}
    for c in sorted(by_course):
        before, after = era_split(by_course[c])
        (nb, ab), (na, aa) = a_share_of(before), a_share_of(after)
        if nb >= min_graded and na >= min_graded:
            ok = values_allowed(before) and values_allowed(after)
            rows[c] = {"before": {"n_graded": nb}, "after": {"n_graded": na}, "values": ok}
            if ok:
                rows[c]["before"]["a_share"], rows[c]["after"]["a_share"] = r4(ab), r4(aa)
    shown = [c for c in rows if rows[c]["values"]]
    diffs = [rows[c]["after"]["a_share"] - rows[c]["before"]["a_share"] for c in shown]
    xs = [rows[c]["before"]["a_share"] for c in shown]
    ys = [rows[c]["after"]["a_share"] for c in shown]
    return {
        "periods": {"before": f"posted before {ERA_YEAR}", "after": f"posted in {ERA_YEAR} or later"},
        "min_graded_each_period": min_graded,
        "courses": rows,
        "n_qualifying": len(rows),
        "n_courses": len(shown),
        "mean_difference": r4(sum(diffs) / len(diffs)) if diffs else None,
        "rose": sum(d > 0 for d in diffs), "fell": sum(d < 0 for d in diffs), "same": sum(d == 0 for d in diffs),
        "spearman": r4(spearman(xs, ys)) if len(rows) >= 3 else None,
    }


def passes_threshold(rs, min_graded=SHOW_MIN_GRADED, min_professors=SHOW_MIN_PROFESSORS):
    """At least min_graded letter-graded reviews, written about at least min_professors distinct professors."""
    graded = [r for r in rs if r["grade"] in LETTERS]
    return len(graded) >= min_graded and len({r["prof"] for r in graded}) >= min_professors


def threshold_report(by_course, scope):
    passing = {"from_2022": sorted(c for c in scope if passes_threshold(era_split(by_course.get(c, []))[1])),
               "all_years": sorted(c for c in scope if passes_threshold(by_course.get(c, [])))}
    per_major = {m: {"courses": sum(m in scope[c] for c in scope),
                     **{k: sum(m in scope[c] for c in cs) for k, cs in passing.items()}} for m in MAJORS}
    return {"rule": f"at least {SHOW_MIN_GRADED} letter-graded reviews from at least {SHOW_MIN_PROFESSORS} "
                    f"distinct professors",
            "per_major": per_major, "courses": passing}


def zero_review_audit(n_all, source_maps, qstatus, code_counts, titles, subjects=AUDIT_SUBJECTS):
    """In-scope courses of `subjects` with no counted review (`all`): each quarter predecessor any source names,
    the dump reviews filed under it, and what the consolidated mapping did with it."""
    out = {}
    for s in sorted(c for c, n in n_all.items() if n == 0 and c.split()[0] in subjects):
        preds = defaultdict(dict)
        for name, m in source_maps.items():
            for q, targets in m.items():
                if s in targets:
                    preds[q][name] = targets
        rows = {}
        for q in sorted(preds):
            status, targets = qstatus.get(q, ("missing", []))
            if status == "counted":
                status = "counted" if targets == [s] else f"counted for {targets[0]}"
            elif status == "merged" and targets != [s]:
                status = f"merged into {targets[0]}"
            rows[q] = {"sources": preds[q], "dump_reviews": code_counts.get(q, 0), "status": status,
                       "consolidated_targets": targets}
        if not rows:
            why = "no predecessor found"
        elif not any(r["dump_reviews"] for r in rows.values()):
            why = "predecessors have no reviews in the dump"
        else:
            why = "reviews excluded: " + ", ".join(sorted({r["status"] for r in rows.values() if r["dump_reviews"]}))
        out[s] = {"title": titles.get(s), "predecessors": rows, "why": why}
    return out


def exclusion_report(rs, scope, scope_subjects, preds, sources):
    status = Counter(r["status"] for r in rs)
    counted_codes = Counter(r["code"] for r in rs if r["status"] == "counted")
    counted_in = sum(1 for r in rs if r["status"] == "counted" and r["targets"][0] in scope)
    one_to_many = defaultdict(lambda: {"targets": None, "reviews": 0})
    merged = defaultdict(lambda: defaultdict(int))
    missing = Counter()
    no_eq = Counter()
    for r in rs:
        subject = r["code"].split()[0] if r["code"].split() else ""
        if r["status"] == "one_to_many" and set(r["targets"]) & set(scope):
            e = one_to_many[r["code"]]
            e["targets"] = r["targets"]
            e["in_scope_targets"] = sorted(set(r["targets"]) & set(scope))
            e["labs_only_extra"] = len([t for t in r["targets"] if not t.endswith("L")]) == 1
            e["reviews"] += 1
        elif r["status"] == "merged" and r["targets"][0] in scope:
            merged[r["targets"][0]][r["code"]] += 1
        if r["status"] == "one_to_many" and r["code"] in one_to_many:
            one_to_many[r["code"]]["source"] = sources.get(r["code"])
        elif r["status"] == "missing" and subject in scope_subjects:
            missing[r["code"]] += 1
        elif r["status"] == "no_equivalent" and subject in scope_subjects:
            no_eq[r["code"]] += 1
    return {
        "all_reviews_by_status": {s: status[s] for s in STATUSES},
        "counted_in_scope": counted_in,
        "counted_out_of_scope": status["counted"] - counted_in,
        "one_to_many": {q: dict(e) for q, e in sorted(one_to_many.items())},
        "one_to_many_reviews": sum(e["reviews"] for e in one_to_many.values()),
        # every quarter predecessor of a merged in-scope course, with or without reviews, and its source
        "merged": {s: {q: {"reviews": merged[s].get(q, 0), "source": sources.get(q),
                           "status": "merged" if q in merged[s] or not counted_codes.get(q) else "counted"}
                       for q in preds[s]} for s in sorted(merged)},
        "merged_reviews": sum(n for qs in merged.values() for n in qs.values()),
        "merged_courses_without_reviews": sorted(s for s in scope if len({q for q in preds.get(s, [])}) > 1
                                                 and s not in merged),
        "missing_in_scope_subjects": {"reviews": sum(missing.values()), "codes": len(missing),
                                      "top": dict(sorted(missing.items(), key=lambda x: (-x[1], x[0]))[:25])},
        "no_equivalent_in_scope_subjects": {"reviews": sum(no_eq.values()), "codes": dict(sorted(no_eq.items()))},
    }


def copied_report(reviews, in_scope):
    """Rule 6: copied-average reviews among the counted in-scope reviews, and what their grade field looks like."""
    mine = [r for r in reviews if in_scope(r)]
    kind = lambda r: "copied" if r["copied"] else "fractional_not_copied" if r["fractional"] else "whole_not_copied"
    period = lambda y: "before 2020" if y < 2020 else "2020-2021" if y < 2022 else "2022 and later"
    by_kind = defaultdict(Counter)
    for r in mine:
        by_kind[kind(r)][grade_bucket(r["grade"])] += 1
    by_period = defaultdict(Counter)
    for r in mine:
        by_period[period(r["year"])][kind(r)] += 1
    # Dump-wide, aggregated over professors (counts of professors only, no professor's own numbers).
    per_prof = defaultdict(list)
    for r in reviews:
        per_prof[r["prof"]].append(r)
    prof_kinds = Counter()
    for rs in per_prof.values():
        k = sum(r["copied"] for r in rs)
        prof_kinds["all copied" if k == len(rs) else "none copied" if k == 0 else "some copied"] += 1
    old_same, old_many, old_same_grades_vary = 0, 0, 0
    for rs in per_prof.values():
        old = [r for r in rs if r["year"] < 2020]
        if len(old) < 2:
            continue
        if len({r["triple"] for r in old}) == 1:
            old_same += 1
            old_same_grades_vary += len({r["grade"] for r in old}) > 1
        else:
            old_many += 1
    total = len(mine)
    return {
        "in_scope_reviews": total,
        "by_kind": {k: sum(by_kind[k].values()) for k in ["copied", "fractional_not_copied", "whole_not_copied"]},
        "grades_by_kind": {k: shares(by_kind[k]) for k in sorted(by_kind)},
        "kind_by_period": {p: dict(sorted(c.items())) for p, c in sorted(by_period.items())},
        "dump_professors": dict(sorted(prof_kinds.items())),
        "dump_professors_2plus_reviews_before_2020": {
            "one_rating_triple_for_all": old_same, "more_than_one": old_many,
            "one_triple_but_grades_vary": old_same_grades_vary},
    }


# ======================= report =======================

def pct(a, b):
    return f"{100 * a / b:.1f}%" if b else "-"


def fmt(x, digits=3):
    return "-" if x is None else f"{x:.{digits}f}"


def report_text(res):
    """The report, from the result as written (sorted keys), so it reads the same in memory or from the file."""
    res = json.loads(dump_json(res))
    m, s = res["meta"], res["summary"]
    vs = list(VARIANTS)
    L = ["# Polyratings reviews of elective courses: coverage (stage 1)", "",
         "Generated by `prereq.analysis.polyratings` from `data/processed/polyratings/electives.json`; do not edit by hand.", "",
         f"Source: Polyratings data dump, {m['source']['repo']}, branch `{m['source']['branch']}`, commit "
         f"`{m['source']['commit']}` (AGPL-3.0). Per course only: no professor names, ids or per-professor numbers.", "",
         "\"Reported grades\" are the grades reviewers report for themselves; \"student rating\" is a review's overall "
         "rating (0-4). Neither measures how demanding a course is.", "",
         "Every number is given for each review set; this report does not choose between them:", ""]
    L += [f"- `{v}`: {d}." for v, d in VARIANTS.items()]
    L += ["", f"**Privacy rule.** {PRIVACY_RULE} The same rule applies to `electives.json` (per review set), "
          "`display.json` and this report; a course that fails it shows \"-\" for every A-share and student "
          "rating below. No professor's share is written anywhere, only whether a course passes.", "",
          "Courses per major: in scope; with at least one review; with at least two professors; with values "
          "(passing the rule, which adds the share condition). Before stage 1d every course with a review carried "
          "values.", "",
          "| Major | Courses | " + " | ".join(f"`{v}` reviewed / 2+ professors / values" for v in vs) + " |",
          "|---|---" + "|---" * len(vs) + "|"]
    for major in MAJORS:
        x = s["privacy"]
        L.append(f"| {major} | {x['all'][major]['courses']} | " + " | ".join(
            f"{x[v][major]['with_reviews']} / {x[v][major]['two_professors']} / {x[v][major]['values']}" for v in vs)
            + " |")
    dm = res["display"]["coverage"]["per_major"]
    L += ["", f"Display set `{DISPLAY_SET}`, courses shown per major before the share rule (at least "
          f"{SHOW_MIN_GRADED} letter grades from at least {SHOW_MIN_PROFESSORS} professors) and after (the privacy "
          f"rule and at least {SHOW_MIN_GRADED} letter grades):", "",
          "| Major | Courses | Shown before | Shown after |", "|---|---|---|---|"]
    for major in MAJORS:
        L.append(f"| {major} | {dm[major]['courses']} | {dm[major]['shown_without_share_rule']} | {dm[major]['shown']} |")
    d = s["dump"]
    L += ["", f"The dump holds {d['reviews']:,} reviews of {d['professors']:,} professors.", "",
          "## Scope", "",
          "Courses in a group flagged `elective` in `programs.json`, in a major's groups or in a concentration's "
          "groups, except groups whose label contains \"External\" (any case). A course listed by several majors "
          "counts once in the course table and once per major below.", "",
          "| Major | Courses (major groups) | Added by concentrations only | Total |", "|---|---|---|---|"]
    for major in MAJORS:
        x = res["scope"]["per_major"][major]
        L.append(f"| {major} | {x['general']} | {x['concentrations_only']} | {x['total']} |")
    L += ["", f"Distinct courses in scope: {res['scope']['courses']}.", "",
          "### Elective groups", "",
          "Every group flagged `elective`, as `programs.json` reads it from the catalog: where it comes from (the "
          "major's own groups or a concentration), its label, its number of distinct courses and their subjects "
          "(courses per subject).", ""]
    for kept, title in [(True, "Kept"), (False, "Dropped (label contains \"External\")")]:
        mine = [g for g in res["scope"]["groups"] if g["kept"] == kept]
        L += [f"**{title}: {len(mine)} groups**", "", "| Major | From | Group | Label | Courses | Subjects |",
              "|---|---|---|---|---|---|"]
        for g in mine:
            subjects = ", ".join(f"{k} {n}" for k, n in g["subjects"].items())
            L.append(f"| {g['major']} | {g['where']} | {g['group']} | {g['label'] or '-'} | {g['courses']} | {subjects} |")
        L.append("")
    L += ["## Display set (`recent`)", ""]
    L += display_section(res["display"])
    L += ["## Coverage per major", "",
          "Courses by the number of usable reviews: reviews counted for the course after the mapping below.", ""]
    for v in vs:
        L += [f"**`{v}`**", "", "| Major | Courses | 0 | 1-4 | 5-9 | 10+ |", "|---|---|---|---|---|---|"]
        for major in MAJORS:
            x = s["coverage"][v][major]
            L.append(f"| {major} | {x['courses']} | {x['0']} | {x['1-4']} | {x['5-9']} | {x['10+']} |")
        L.append("")
    dt = s["display_threshold"]
    L += ["## Coverage under a display threshold", "",
          f"In-scope courses per major with {dt['all']['rule']}, counting reviews posted in {ERA_YEAR} or later only, "
          "and counting every year.", "",
          "| Major | Courses | " + " | ".join(f"`{v}` {ERA_YEAR}+ | `{v}` all years" for v in vs) + " |",
          "|---|---" + "|---|---" * len(vs) + "|"]
    for major in MAJORS:
        cells = [str(dt[v]["per_major"][major][k]) for v in vs for k in ("from_2022", "all_years")]
        L.append(f"| {major} | {dt['all']['per_major'][major]['courses']} | " + " | ".join(cells) + " |")
    L += ["", "Distinct in-scope courses that pass: " + "; ".join(
        f"`{v}` {len(dt[v]['courses']['from_2022'])} ({ERA_YEAR}+) and {len(dt[v]['courses']['all_years'])} "
        "(all years)" for v in vs) + ".", ""]
    L += ["In-scope courses whose counted reviews all concern one professor (so their numbers are that one "
          "professor's): " + ", ".join(f"`{v}` {s['single_professor_courses'][v]}" for v in vs) + ".", "",
          "## Mapping reviews to semester courses", "",
          "A semester code counts for its course. A quarter code counts only if the quarter-to-semester mapping "
          "(q2s's order: official mapping, Formerly notes, requirement text; here for every subject) gives exactly "
          "one semester course and no other quarter course has that course as its only target (a quarter course "
          "that splits into several semester courses is a one-to-many case, not a merge). Quarter codes of one "
          "cross-listed course are one quarter course: joined by a slash in a Formerly note (\"Formerly CPE/CSC "
          "357\") or in the quarter catalog's \"Crosslisted as\" note (CSC and MATH pages only). Every number below "
          "uses the corrected mapping.", "",
          "| | " + " | ".join(f"`{v}`" for v in vs) + " |", "|---" * (len(vs) + 1) + "|"]
    L += correction_section(s["corrections"])
    ex = s["exclusions"]
    rows = [("Reviews in the set", lambda e: sum(e["all_reviews_by_status"].values())),
            ("Counted, in scope", lambda e: e["counted_in_scope"]),
            ("Counted, course not in scope", lambda e: e["counted_out_of_scope"]),
            ("Excluded, one-to-many with an in-scope target", lambda e: e["one_to_many_reviews"]),
            ("Excluded, merged into an in-scope course", lambda e: e["merged_reviews"]),
            ("Excluded, no semester equivalent (in-scope subjects)",
             lambda e: e["no_equivalent_in_scope_subjects"]["reviews"]),
            ("Excluded, no mapping (in-scope subjects)", lambda e: e["missing_in_scope_subjects"]["reviews"])]
    for name, f in rows:
        L.append(f"| {name} | " + " | ".join(f"{f(ex[v]):,}" for v in vs) + " |")
    L += ["", "All reviews in the dump by mapping status (`all`): " +
          ", ".join(f"{k} {n:,}" for k, n in ex["all"]["all_reviews_by_status"].items()) + ".", "",
          "### One quarter course to several semester courses (`all`)", "",
          "| Quarter code | Mapping source | Semester courses | In scope | Extra targets are labs only | Reviews |",
          "|---|---|---|---|---|---|"]
    for q, e in ex["all"]["one_to_many"].items():
        L.append(f"| {q} | {e['source']} | {', '.join(e['targets'])} | {', '.join(e['in_scope_targets'])} | "
                 f"{'yes' if e['labs_only_extra'] else 'no'} | {e['reviews']} |")
    L += ["", "### Several quarter courses merged into one semester course (`all`, not pooled)", "",
          "Every quarter code whose only semester course is the one shown, with its mapping source, the reviews "
          "excluded under it and whether it is itself counted (a code from requirement text only is excluded when "
          "the course has another predecessor). Quarter codes of one cross-listed course count as one quarter "
          "course.", "",
          "| Semester course | Quarter codes (source: excluded reviews, status) |", "|---|---|"]
    for sem, qs in ex["all"]["merged"].items():
        L.append(f"| {sem} | " + ", ".join(f"{q} ({e['source']}: {e['reviews']}, {e['status']})"
                                          for q, e in qs.items()) + " |")
    miss = ex["all"]["missing_in_scope_subjects"]
    L += ["", f"### No mapping (`all`)", "",
          f"{miss['reviews']:,} reviews under {miss['codes']} codes in subjects that have an in-scope course. "
          "Most reviewed:", "", "| Code | Reviews |", "|---|---|"]
    L += [f"| {q} | {n} |" for q, n in miss["top"].items()]
    noeq = ex["all"]["no_equivalent_in_scope_subjects"]
    L += ["", f"No semester equivalent (official mapping), in-scope subjects: {noeq['reviews']:,} reviews "
          f"({', '.join(f'{q}: {n}' for q, n in noeq['codes'].items()) or 'none'}).", ""]

    au = s["zero_review_audit"]
    why = Counter(x["why"] for x in au.values())
    L += [f"## Zero-review audit ({', '.join(AUDIT_SUBJECTS)})", "",
          f"In-scope {', '.join(AUDIT_SUBJECTS)} courses with no counted review in `all`: {len(au)}. For each, every "
          "quarter code that any mapping source (official, Formerly notes, requirement text) maps to the course, "
          "the reviews filed under that code in the whole dump, and what the consolidated mapping did with the "
          "code (\"counted for X\": the source order gives the code to another course).", "",
          "By reason: " + ", ".join(f"{k} {n}" for k, n in sorted(why.items())) + ".", "",
          "| Course | Title | Reason | Quarter predecessors (sources -> targets; dump reviews; status) |",
          "|---|---|---|---|"]
    for c, x in au.items():
        preds = "; ".join(
            f"{q} ({', '.join(f'{n} -> ' + '/'.join(t) for n, t in e['sources'].items())}; {e['dump_reviews']} "
            f"reviews; {e['status']})" for q, e in x["predecessors"].items()) or "-"
        L.append(f"| {c} | {x['title'] or '-'} | {x['why']} | {preds} |")
    L.append("")

    cp = s["copied"]
    t = cp["in_scope_reviews"]
    k = cp["by_kind"]
    L += ["## Copied-average reviews", "",
          "A review is \"copied\" when its three ratings equal its professor's averages exactly. A review form gives "
          "whole numbers 0-4, so a rating with a fraction is noted too (\"fractional\"). Counted in-scope reviews "
          f"(`all`): {t:,}.", "",
          "| Kind | Reviews | Share |", "|---|---|---|"]
    names = {"copied": "Copied", "fractional_not_copied": "Fractional, not copied",
             "whole_not_copied": "Whole numbers, not copied"}
    L += [f"| {names[x]} | {k[x]:,} | {pct(k[x], t)} |" for x in names]
    L += ["", "By posting period:", "", "| Period | Copied | Fractional, not copied | Whole numbers, not copied |",
          "|---|---|---|---|"]
    for p in ["before 2020", "2020-2021", "2022 and later"]:
        c = cp["kind_by_period"].get(p, {})
        L.append(f"| {p} | {c.get('copied', 0):,} | {c.get('fractional_not_copied', 0):,} | "
                 f"{c.get('whole_not_copied', 0):,} |")
    dp = cp["dump_professors"]
    old = cp["dump_professors_2plus_reviews_before_2020"]
    L += ["", "Whole dump, professors with at least one review: " + ", ".join(f"{k2} {n:,}" for k2, n in dp.items()) + ". "
          f"Of the professors with two or more reviews posted before 2020, {old['one_rating_triple_for_all']:,} have "
          f"the same three ratings on every one of those reviews and {old['more_than_one']:,} do not; of the first "
          f"group, {old['one_triple_but_grades_vary']:,} have more than one reported grade among those reviews.", "",
          "Reported grades by kind (share of the kind's reviews):", "",
          "| Kind | " + " | ".join(LETTERS + ["other"]) + " |", "|---" * 7 + "|"]
    for x in names:
        g = cp["grades_by_kind"].get(x, {})
        L.append(f"| {names[x]} | " + " | ".join(pct(g.get(b, {}).get("n", 0), k[x]) for b in LETTERS + ["other"]) + " |")
    L += ["", f"Raw grade values in \"other\": {', '.join(m['other_grade_values'])}.", "",
          "## Posting years of counted in-scope reviews", "",
          "| Year | " + " | ".join(f"`{v}`" for v in vs) + " |", "|---" * (len(vs) + 1) + "|"]
    all_years = sorted({y for v in vs for y in s["years"][v]})
    for y in all_years:
        L.append(f"| {y} | " + " | ".join(str(s["years"][v].get(y, 0)) for v in vs) + " |")
    era = s["era"]
    L += ["", "## Reported grades before and after " + str(ERA_YEAR), "",
          f"In-scope courses with at least {ERA_MIN_GRADED} letter-graded reviews posted before {ERA_YEAR} and at "
          f"least {ERA_MIN_GRADED} posted in {ERA_YEAR} or later. Difference = A-share from {ERA_YEAR} on minus "
          f"A-share before {ERA_YEAR}; Spearman = rank correlation of the courses' A-shares in the two periods. Only "
          "courses passing the privacy rule in both periods have values and enter the statistics.", "",
          "| | Qualifying | Courses with values | Mean difference | Rose | Fell | Same | Spearman |",
          "|---|---|---|---|---|---|---|---|"]
    for v in vs:
        e = era[v]
        L.append(f"| `{v}` | {e['n_qualifying']} | {e['n_courses']} | {fmt(e['mean_difference'])} | {e['rose']} | {e['fell']} | "
                 f"{e['same']} | {fmt(e['spearman'])} |")
    L += ["", "Per course (`all`):", "",
          f"| Course | n before | A-share before | n {ERA_YEAR}+ | A-share {ERA_YEAR}+ | Difference |",
          "|---|---|---|---|---|---|"]
    for c, x in era["all"]["courses"].items():
        b, a = x["before"], x["after"]
        diff = f"{a['a_share'] - b['a_share']:+.3f}" if x["values"] else "-"
        L.append(f"| {c} | {b['n_graded']} | {fmt(b.get('a_share'))} | {a['n_graded']} | {fmt(a.get('a_share'))} | "
                 f"{diff} |")
    L += ["", "## Courses", "",
          f"Shrunk signals: (sum + C x prior) / (n + C), C = {m['C']}, n = reviews with a usable value (a letter "
          "grade A-F for the A-share, a number for the student rating), prior = the mean over every counted "
          "in-scope review of the set. Priors: " +
          "; ".join(f"`{v}` A-share {fmt(m['priors'][v]['a_share'])}, student rating "
                    f"{fmt(m['priors'][v]['student_rating'])}" for v in vs) + ".", "",
          "| Course | Majors | " + " | ".join(f"n `{v}` | A-share shrunk | Rating shrunk" for v in vs) + " |",
          "|---|---" + "|---|---|---" * len(vs) + "|"]
    for c, x in res["courses"].items():
        cells = []
        for v in vs:
            y = x["variants"][v]
            cells += [str(y["n_reviews"]), fmt(y.get("a_share_shrunk")), fmt(y.get("mean_rating_shrunk"), 2)]
        L.append(f"| {c} | {', '.join(x['majors'])} | " + " | ".join(cells) + " |")
    L.append("")
    return "\n".join(L)


RULE_TEXT = {
    "formerly-over-official": "Formerly note wins where it shares no target with the official mapping",
    "lecture-lab": "a lecture's own lab dropped from its targets",
    "requirement-text-no-merge": "a code known only from requirement text does not make a merge",
    "follows from another change": "no rule applies to this code; another code's change made it its course's "
                                   "only predecessor",
}


def correction_section(corr):
    L = ["### Corrections to the mapping (here only)", "",
         "q2s ranks the official mapping first. The official CSC document is a requirement-equivalence table (one "
         "row: \"CSC 321 OR CSC 323 OR CSC 325 -> CSC 3201\"), not a list of which course became which, and the "
         "requirement-text source pairs prerequisite alternatives (\"EE 225 or EE 3255\"). This module corrects "
         "the mapping for reviews only; `q2s.json`, `q2s.py` and the embedding evaluation are unchanged. Rules:", ""]
    L += [f"- `{k}`: {v}." for k, v in RULE_TEXT.items()]
    L += ["", "Every quarter code whose status or targets change, with the reviews filed under it in the dump (all "
          "reviews):", "",
          "| Quarter code | Before | After | Rule | Reviews |", "|---|---|---|---|---|"]
    show = lambda x: f"{x['status']} {'/'.join(x['targets']) or '-'}"
    for q, r in corr["codes"].items():
        L.append(f"| {q} | {show(r['before'])} | {show(r['after'])} | {', '.join(r['rules'])} | {r['dump_reviews']} |")
    L += ["", "Per rule (all reviews): codes changed, and reviews that become counted for an in-scope course.", "",
          "| Rule | Codes | Reviews into in-scope courses | Reviews out of in-scope courses |", "|---|---|---|---|"]
    for k, x in corr["by_rule"].items():
        L.append(f"| {k} | {x['codes']} | {x['reviews_into_scope']} | {x['reviews_out_of_scope']} |")
    return L + [""]


def display_section(d):
    m = d["meta"]
    shown = [c for c, x in d["courses"].items() if x["shown"]]
    L = [f"Review set `{m['set']}`: {m['set_rule']}. A course is shown with {m['shown_rule']}; display.json carries "
         "A-share and student rating values only for shown courses, counts only for the others. Shrunk values: "
         f"(sum + C x prior) / (n + C), C = {m['C']}, prior = {m['prior_rule']} (A-share "
         f"{fmt(m['priors']['a_share'])}, student rating {fmt(m['priors']['student_rating'])}).", "",
         f"Shown: {len(shown)} of {len(d['courses'])} in-scope courses.", "",
         "| Major | Courses | Shown |", "|---|---|---|"]
    for major in MAJORS:
        x = d["coverage"]["per_major"][major]
        L.append(f"| {major} | {x['courses']} | {x['shown']} |")
    L += ["", "Per kept group:", "", "| Major | Group | Label | Courses | Shown |", "|---|---|---|---|---|"]
    for g in d["coverage"]["per_group"]:
        L.append(f"| {g['major']} | {g['group']} | {g['label'] or '-'} | {g['courses']} | {g['shown']} |")
    L += ["", "### Shown courses by major", "",
          "n = letter-graded reviews; professors = distinct professors among them.", ""]
    for major in MAJORS:
        mine = [c for c in shown if major in d["courses"][c]["majors"]]
        if not mine:
            continue
        L += [f"**{major}** ({len(mine)})", "",
              "| Course | Title | n | Professors | Years | A-share shrunk | Student rating shrunk |",
              "|---|---|---|---|---|---|---|"]
        for c in mine:
            x = d["courses"][c]
            L.append(f"| {c} | {x['title'] or '-'} | {x['n_graded']} | {x['n_professors']} | "
                     f"{x['first_year']}-{x['last_year']} | {fmt(x['a_share_shrunk'])} | "
                     f"{fmt(x['mean_rating_shrunk'], 2)} |")
        L.append("")
    return L


NOTICE = f"""Polyratings per-course aggregates (electives.json, display.json)

Derived from the Polyratings data dump, https://github.com/{REPO}, branch `{BRANCH}`,
commit {SHA}, file professor-dump.json. Polyratings (https://polyratings.dev) and its
data are published under the GNU Affero General Public License v3.0; this derived data is distributed under
the same licence (see LICENSE in this folder).

Produced by src/prereq/analysis/polyratings.py in this repository. Changes from the source: reviews were
mapped to semester course codes and aggregated per course; no professor names or ids, no review text and no
per-professor numbers are included.
"""

# The served copy (web/polyratings/NOTICE) names the planner's file; the rest is NOTICE as it is.
WEB_NOTICE = NOTICE.replace("Polyratings per-course aggregates (electives.json, display.json)",
                            "Polyratings per-course aggregates (polyratings_data.js, served with the planner; "
                            "electives.json and display.json in data/processed/polyratings/ of the repository)", 1)


def dump_json(res):
    return json.dumps(res, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def electives_json(res):
    return dump_json({k: v for k, v in res.items() if k != "display"})


def display_json(res):
    return dump_json(res["display"])


def web_js(display):
    """web/polyratings_data.js: window.POLYRATINGS, the shown courses of display.json and WEB_KEYS only."""
    courses = {c: {k: x[k] for k in WEB_KEYS} for c, x in sorted(display["courses"].items()) if x["shown"]}
    m = display["meta"]
    data = {"commit": SHA, "licence_url": LICENCE_URL, "source": "https://polyratings.dev", "courses": courses,
            "grade_labels": m["grade_labels"], "grade_prior": {k: m["grade_prior"][k] for k in ("points", "n")},
            "period": m["period"]}
    return ("// Derived from the Polyratings (https://polyratings.dev) data dump: https://github.com/" + REPO +
            f", branch {BRANCH}, commit {SHA}.\n"
            "// Licence AGPL-3.0; see polyratings/NOTICE and LICENSE, served with this file (data/processed/polyratings/NOTICE "
            "and LICENSE in the repository).\n"
            "// Generated by prereq.analysis.polyratings from data/processed/polyratings/display.json (shown courses "
            "only); do not edit.\n"
            "window.POLYRATINGS = " + json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + ";\n")


def check_blob(data):
    got = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
    if got != DUMP_BLOB:
        raise SystemExit(f"{DUMP} is not the pinned dump (blob {got}); run scripts/fetch_polyratings.py")


def build():
    data = DUMP.read_bytes()
    check_blob(data)
    professors = json.loads(data)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    sem_graph = load_graph(SEM_GRAPH)
    sem_rows = json.loads(SEM_ROWS.read_text(encoding="utf-8"))
    official = json.loads(OFFICIAL.read_text(encoding="utf-8"))
    scope, per_major = elective_scope(programs)
    source_maps = mapping_sources(sem_rows, sem_graph, official)
    raw = {q: t for q, (t, _) in consolidate(source_maps).items()}
    qmap, sources, weak, changes = corrected_mapping(source_maps)
    titles = {n["id"]: n.get("title") for n in sem_graph["nodes"]}
    return analyse(professors, scope, per_major, qmap, quarter_alias_groups(sem_rows, quarter_crosslistings()),
                   semester_canon(sem_rows, sem_graph), titles, sources, source_maps, elective_groups(programs),
                   weak=weak, raw_qmap=raw, target_changes=changes)


def main():
    res = build()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(electives_json(res), encoding="utf-8")
    OUT_DISPLAY.write_text(display_json(res), encoding="utf-8")
    OUT_WEB.write_text(web_js(json.loads(display_json(res))), encoding="utf-8")
    licence = DUMP.parent / "LICENSE"
    if licence.exists():
        (OUT_DIR / "LICENSE").write_bytes(licence.read_bytes())
    (OUT_DIR / "NOTICE").write_text(NOTICE, encoding="utf-8")
    OUT_WEB_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_WEB_DIR / "LICENSE").write_bytes((OUT_DIR / "LICENSE").read_bytes())
    (OUT_WEB_DIR / "NOTICE").write_text(WEB_NOTICE, encoding="utf-8")
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(report_text(res), encoding="utf-8")
    s = res["summary"]
    for v in VARIANTS:
        e = s["exclusions"][v]
        print(f"{v}: {e['counted_in_scope']} counted in scope; one-to-many {e['one_to_many_reviews']}, "
              f"merged {e['merged_reviews']}, missing {e['missing_in_scope_subjects']['reviews']}")
    print(f"-> {OUT_JSON}, {OUT_MD}")


if __name__ == "__main__":
    main()
