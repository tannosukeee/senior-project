"""Every `file:line` reference in docs/report/limitations.md points at the lines it cites.

A reference is `path:N` or `path:N-M`; a bare file name (`simulate.py:231`) is found under the folders in DIRS, and a
continuation (`:1393`) belongs to the last file named before it. What the cited lines must contain:
  - the identifier written next to the reference: `ref`, `name` / `ref` (`name` after it, or `name`, `ref` /
    `name` (`ref` before it ("; " ends the pair). `State.used` matches "def used" and `A.b` likewise;
  - otherwise the text listed for it in TEXT (a quotation the sentence makes, or the line's own words).
Catalog pages (data/raw/...html) are compared with their tags removed, as one line of text."""
import html
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/report/limitations.md"
REF = re.compile(r"`([\w./-]*\.(?:py|html|mjs|md|json|js))?:(\d+)(?:-(\d+))?`")
DIRS = ["", "src/prereq/analysis/", "src/prereq/graph/", "src/prereq/parse/", "src/prereq/web/", "src/prereq/report/",
        "data/raw/programs/", "data/raw/semester-2026/", "tests/", "web/"]

# Text the cited lines must contain, for references with no identifier next to them. Key: path:N or path:N-M.
TEXT = {
    "web/index.html:589-591": ["cdnjs.cloudflare.com/ajax/libs/cytoscape", "cdnjs.cloudflare.com/ajax/libs/dagre", "cdn.jsdelivr.net/npm/cytoscape-dagre"],
    "web/about.html:240-241": ["cdn.jsdelivr.net/npm/gsap"],
    "web/index.html:2036": ["No major courses this term."],
    "web/index.html:2050": ["Still missing"],
    "web/index.html:1972": ["of GE do not fit in these terms"],
    "web/index.html:2038": ["Room for"],
    "web/index.html:1999-2008": ["const sparseNote", "No required course fits this term", "GE or electives"],
    "web/index.html:1628-1629": ["A full load counts as 15 units"],
    "src/prereq/analysis/simulate.py:491": ["min(cap, FULL_LOAD)"],
    "src/prereq/analysis/simulate.py:412": ["level, earned, used_terms = 0, 0, 0"],
    "web/index.html:983": ["assumes every course is offered every term and no unit limit"],
    "web/index.html:1303": ["every course offered every term, no unit limit"],
    "web/index.html:1941-1951": ["Math.ceil(allUnits / opts.cap)", "lost to"],
    "data/raw/programs/bs-cs.html:593": ["Total Units 120", "General Curriculum in Computer Science or Concentration"],
    "data/raw/programs/bs-se.html:569": ["Total Units 120", "Software Engineering Electives",
                                         "Courses used to satisfy any other Major or Support requirement"],
    "data/raw/programs/bs-math.html:569": ["Total Units 120", "MATH 1263"],
    "data/raw/programs/bs-stat.html:569": ["Total Units 120", "Statistics Electives: List A"],
    "data/raw/programs/bs-phys.html:569": ["Total Units 120"],
    "data/raw/programs/bs-cpe.html:590": ["Total Units 124-128", "General Curriculum in Computer Engineering or Concentration"],
    "data/raw/programs/bs-ee.html:576": ["Total Units 128"],
    "data/raw/programs/bs-me.html:580": ["Total Units 128-129", "General Curriculum in Mechanical Engineering or Concentration"],
    "web/index.html:1952-1965": ["REQUIREMENTS.catalogTotal", "not scheduled"],
    "data/raw/programs/bs-cs.html:615": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-cpe.html:615": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-ee.html:589": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-me.html:599": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-math.html:572": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-phys.html:572": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-se.html:572": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-stat.html:572": ["43 units required", "specified in Major and/or Support"],
    "data/raw/programs/bs-cs.html:600-612": ["Data Engineering"],
    "data/raw/programs/bs-cpe.html:597-612": ["Computer Hardware Engineering", "Embedded Systems"],
    "data/raw/programs/bs-me.html:587-596": ["Sustainable Technology for the Built Environment"],
    "web/index.html:561-563": ["concPick"],
    "web/index.html:2399-2402": ["concPick", "General Curriculum"],
    "web/index.html:600-631": ["concat(conc.groups)"],
    "data/raw/programs/bs-ee.html:582-583": ["Electronics, Controls, and Communications", "Course List"],
    "data/raw/programs/bs-ee.html:585-586": ["Power", "EE 4406"],
    "data/raw/programs/bs-cpe.html:606": ["MATH 2341", "Select any BIO"],
    "data/raw/programs/bs-cpe.html:600": ["MATH 2341", "Select any MATH course"],
    "src/prereq/graph/requirements.py:101": ['text.startswith("&")'],
    "web/index.html:2057-2060": ["plusOf(g, chosenOption(g))", "not placed in a term"],
    "data/raw/semester-2026/wgqs.html:790": ["Junior standing", "GE Area"],
    "data/raw/semester-2026/bio.html:660-662": ["BIO 1112", "(1 unit)"],
    "src/prereq/analysis/simulate.py:454-455": ["ready.sort", "cur.out[c]"],
    "src/prereq/parse/tree.py:93": ['"ge area"'],
    "data/raw/semester-2026/phil.html:790": ["Junior standing or Philosophy major"],
    "src/prereq/parse/tree.py:95": ['"OTHER"'],
    "web/index.html:2330": ['n.kind === "catalog"'],
    "src/prereq/graph/build.py:152": ['["coreq"]'],
    "src/prereq/analysis/simulate.py:171-176": ["finish_terms("],
    "src/prereq/analysis/q2s.py:256-261": ["finish_terms("],
    "src/prereq/analysis/choice.py:17-20": ["No unit cap"],
    "web/index.html:1199": ["SWITCH_TERMS = 2"],
    "src/prereq/analysis/simulate.py:424": ["prev = {**prev, **now}"],
    "web/index.html:2312": ["settleChoices("],
    "tests/test_choice.py:264": ["def test_no_simulated_student_changes_a_choice_more_than_once"],
    "tests/test_web_planner.py:19": ["def test_advice_does_not_change_from_term_to_term"],
    "web/index.html:1200-1211": ["function ruleOption"],
    "src/prereq/analysis/choice.py:9-11": ["choose_option", "catalog order is the final tie-break"],
    "src/prereq/analysis/choice.py:98-101": ["def choose_option", "(extra(o), finish(o))"],
    "data/raw/programs/bs-cs.html:597": ["Courses used to satisfy any other Major or Support requirement",
                                         "Credit/No Credit grading is not allowed"],
    "src/prereq/analysis/simulate.py:259": ["claim_options("],
    "tests/test_requirements.py:61": ["def test_planned_groups_share_no_course"],
    "src/prereq/graph/requirements.py:39": ["def mark_electives"],
    "src/prereq/graph/requirements.py:52": ['g["elective"]'],
    "tests/test_requirements.py:49": ["def test_the_web_app_reads_the_elective_flag"],
    "data/raw/programs/bs-se.html:562": ["year-long capstone sequence"],
    "data/raw/semester-2026/me.html:1197": ["First semester of a two-semester team project"],
    "data/raw/semester-2026/me.html:1204": ["Completion of a two-semester team design project"],
    "data/raw/semester-2026/me.html:1225": ["First semester of a two-semester sequence"],
    "data/raw/semester-2026/me.html:1232": ["Continuation of senior project"],
    "data/raw/semester-2026/cpe.html:798": ["Second of two courses taken sequentially"],
    "data/raw/programs/bs-cs.html:620": ["do not represent a required course sequence"],
    "web/index.html:852": ["minUnits === maxUnits"],
    "web/index.html:1218": ["return own || ruleOption(g)"],
    "tests/test_web_planner.py:73": ["def test_bridge_definition_matches_transition_only"],
    "src/prereq/analysis/simulate.py:118": ['a["code"] in self.excluded'],
    "src/prereq/analysis/q2s.py:275": ["a[\"code\"] in self.excluded"],
    "src/prereq/analysis/simulate.py:313": ["p not in self.cur.excluded"],
    "src/prereq/analysis/crossmajor.py:52": ["pre not in cpm.excluded"],
    "src/prereq/analysis/gnn.py:108": ["p not in cur.excluded"],
    "web/index.html:1344-1353": ["function scheduleSet", "!isBridge(pre)"],
    "src/prereq/analysis/simulate.py:262-268": ["c not in self.cur.excluded"],
    "src/prereq/analysis/q2s.py:307-310": ["self.excluded"],
    "tests/test_choice.py:276": ["def test_bridge_course_rule_in_the_simulation"],
    "tests/test_web_planner.py:79": ["def test_bridge_course_rule_in_the_planner"],
    "tests/test_web_planner.py:86": ["def test_planner_and_simulation_choose_the_same_options_for_a_freshman"],
    "src/prereq/analysis/q2s.py:359-373": ["def floats", "for c in plan"],
    "web/index.html:662-669": ["consentOnly"],
    "tests/test_choice.py:252": ["def test_ee_4465_is_the_only_planned_consent_case"],
    "web/index.html:996": ['a.leaf !== "CONSENT"'],
    "web/index.html:996-998": ["const usable", "isBridge(a.code) && !me.courses.includes(a.code)"],
    "src/prereq/analysis/simulate.py:114": ['if leaf == "CONSENT"'],
    "src/prereq/analysis/q2s.py:271": ['"CONSENT"'],
    "src/prereq/analysis/simulate.py:189-195": ["def args", "a[\"code\"] in self.done"],
    "src/prereq/analysis/simulate.py:67-72": ["COHORT = 500", "BASE_PASS = 0.90", "SEED = 2026"],
    "src/prereq/analysis/simulate.py:11-14": ["there is no grade data", "The rates are an assumption"],
    "src/prereq/analysis/simulate.py:743": ["Term Typically Offered", "TBD means fall and spring"],
    "docs/report/changes-after-fixes.md:5": ["Numbers describe the simulator"],
    "src/prereq/analysis/gnn.py:11": ["Decision rule (fixed before running)"],
    "docs/report/changes-after-fixes.md:132": ["The rule uses AUC only"],
    "web/index.html:528": ['list="codes"'],
    "web/index.html:538": ["<datalist"],
    "web/index.html:558-563": ["<select"],
    "web/index.html:484-485": ["datalist popup"],
    "web/index.html:30": ["color-scheme: light"],
    "data/raw/semester-2026/engr.html:606": ["Prerequisite: ARCE 211", "ARCE 1121", "or ME 2210"],
    "data/raw/semester-2026/ee.html:896": ["BRAE 216", "BRAE 2216", "EE 2115"],
}


def resolve(name):
    hits = [ROOT / d / name for d in DIRS if (ROOT / d / name).is_file()]
    assert len(hits) == 1, f"{name}: {len(hits)} files match"
    return hits[0]


def references():
    """[(doc line, the reference as written, path relative to ROOT, first, last, adjacent identifier or None)]"""
    text, out, cur = DOC.read_text(encoding="utf-8"), [], None
    is_ref = lambda tok: REF.fullmatch(f"`{tok}`") is not None
    for m in REF.finditer(text):
        if m.group(1):
            cur = resolve(m.group(1))
        assert cur is not None, m.group(0)
        after = re.match(r"(?:,\s*|\s*\(\s*)`([^`\n]+)`", text[m.end():])
        before = re.search(r"`([^`\n]+)`(?:,\s*|\s*\(\s*)$", text[:m.start()])
        anchor = next((g.group(1) for g in (after, before) if g and not is_ref(g.group(1))), None)
        a = int(m.group(2))
        b = int(m.group(3) or a)
        out.append((text.count("\n", 0, m.start()) + 1, m.group(0), cur.relative_to(ROOT).as_posix(), a, b, anchor))
    return out


def cited(path, a, b):
    lines = (ROOT / path).read_text(encoding="utf-8").split("\n")
    assert 1 <= a <= b <= len(lines), f"{path}:{a}-{b} is outside the file ({len(lines)} lines)"
    seg = "\n".join(lines[a - 1:b])
    if path.startswith("data/raw/") and path.endswith(".html"):
        seg = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", seg)).replace("\xa0", " "))
    return seg


def found(anchor, seg):
    if anchor in seg:
        return True
    m = re.fullmatch(r"[A-Za-z_]+\.([A-Za-z_]+)", anchor)       # State.used -> def used, finish.ready -> def ready
    return bool(m) and re.search(rf"\b(def|function) {m.group(1)}\b", seg) is not None


def key(path, a, b):
    return f"{path}:{a}" + (f"-{b}" if b != a else "")


def test_every_reference_points_at_what_it_cites():
    refs = references()
    assert len(refs) > 150
    bad = []
    for line, written, path, a, b, anchor in refs:
        want = TEXT.get(key(path, a, b)) or ([anchor] if anchor else [])
        if not want:
            bad.append(f"doc:{line} {written}: no identifier next to it and no TEXT entry")
            continue
        seg = cited(path, a, b)
        bad += [f"doc:{line} {written} ({key(path, a, b)}) does not contain {w!r}" for w in want if not found(w, seg)]
    assert not bad, "\n".join(bad)


def test_the_table_has_no_unused_entry():
    used = {key(path, a, b) for _, _, path, a, b, _ in references()}
    assert sorted(set(TEXT) - used) == []
