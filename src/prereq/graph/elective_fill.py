"""What the catalog asks of each elective list, as data for the planner's "Auto-fill electives" toggle.

Every amount and every limit is a constraint row: a course set and a min and/or max on units or courses, with
the catalog's words (quote) and where they are (file:line). The planner (fillElectives in web/index.html) has one
checker and one greedy selector for all rows; nothing here or there is specific to a major.

A row's course set: the courses counted toward its groups (group ids from data/processed/programs.json: the
chosen option of a planned group, the student's done courses, and suggested electives), narrowed by any of
  codes        only these courses
  levels       [lo, hi]: course level (MATH 3011 is 3000) inclusive
  subjects     only these subject prefixes
  not_subjects not these subject prefixes
A row applies when all its groups are in the student's degree (major, and concentration if any). Each min or
max counts "units" (a course's minimum units: "(1-4 units)" counts 1, as everywhere in the planner) or "courses"
(course codes: "MATH 4461 & MATH 4462" is two).

Note rows are shown, never filled: lists the catalog gives as free text ("any 3000-4000 level ... course"),
the MATH tracks other than General, and the like. They apply to the groups they name, or to a major and
concentration ("general" = no concentration).

Courses never suggested (EXCLUDE): those that need department approval or consent, are variable topics, or are
graded Credit/No Credit only. The rule reads the catalog entry (data/interim/courses_raw.json, the parsed
prerequisite in data/processed/graph.json):
  1. the title starts with Special Problems, Special Advanced (Topics / Laboratory / Activity), Cooperative
     Education, Individual Study, Independent Study or Internship;
  2. the description contains "Class Schedule will list" (the topic changes by offering);
  3. the prerequisite needs consent on every path (a CONSENT leaf alone or inside an AND);
  4. the description says "Credit/No Credit grading only" (CS: "Credit/No Credit grading is not allowed",
     data/raw/programs/bs-cs.html:597, footnote 3).

Run from the repo root (after prereq.graph.programs):
    PYTHONPATH=src python -m prereq.graph.elective_fill

Reads:  data/raw/programs/bs-*.html, data/processed/programs.json, data/processed/graph.json,
        data/interim/courses_raw.json
Writes: data/processed/elective_fill.json, web/elective_fill_data.js
"""
import html
import json
import re
from pathlib import Path

from prereq.graph.build import crosslist_aliases
from prereq.parse.normalize import normalize

PAGES = Path("data/raw/programs")
PROGRAMS = Path("data/processed/programs.json")
GRAPH = Path("data/processed/graph.json")
COURSES = Path("data/interim/courses_raw.json")
OUT = Path("data/processed/elective_fill.json")
OUT_JS = Path("web/elective_fill_data.js")

CODE = re.compile(r"\b([A-Z]{2,4}) (\d{4}[A-Z]?)\b")


def line_text(file, line):
    """The catalog line as text: tags removed, entities decoded, white space collapsed."""
    raw = Path(file).read_text(encoding="utf-8").split("\n")[line - 1]
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


# ---------------------------------------------------------------- spec
# Tables: "<major>:general" (the General Curriculum table) or "<major>:<concentration key>"; a row's "table"
# expands to every course group of that table (for a table total such as "A minimum of 23 units").

def U(groups, quote, line, lo=None, hi=None, **kw):
    return {"groups": groups, "count": "units", "min": lo, "max": hi, "quote": quote, "line": line, **kw}


def C(groups, quote, line, lo=None, hi=None, **kw):
    return {"groups": groups, "count": "courses", "min": lo, "max": hi, "quote": quote, "line": line, **kw}


# A footnote that caps a set of courses; the codes come from the sentence itself (CAP_FORMS).
def CAP(groups, line, start):
    return {"cap": True, "groups": groups, "line": line, "start": start}


def NOTE(text, quote, line, groups=None, major=None, concentration=None):
    return {"note": text, "quote": quote, "line": line, "groups": groups or [], "major": major,
            "concentration": concentration}


CS, CPE, EE, ME = "bs-cs.html", "bs-cpe.html", "bs-ee.html", "bs-me.html"
MATH, STAT, PHYS, SE = "bs-math.html", "bs-stat.html", "bs-phys.html", "bs-se.html"
AI, DE, GD, GR, PS = ("CS-artificial-intelligence-and-machine-learning", "CS-data-engineering",
                      "CS-game-development", "CS-graphics", "CS-privacy-and-security")
ECC = "EE-electronics-controls-and-communications"
COMBINED = "A combined maximum of"
MIN23 = "A minimum of 23 units is required to complete the concentration."

SPEC = {
    "CS": [
        U(["CS-g24"], "Technical Electives Select from the following: 1, 2, 3 9-16", f"{CS}:597", 9, 16),
        U(["CS-g25"], "Approved External Electives Select from the following: 1, 2, 3 5-6", f"{CS}:597", 5, 6),
        U("table:CS:general", MIN23, f"{CS}:597", 23),
        CAP(["CS-g24", "CS-g25"], f"{CS}:597", COMBINED),
        U([f"{AI}-g4"], "Concentration Electives Select from the following: 2, 3 7-8", f"{CS}:600", 7, 8),
        U([f"{AI}-g5"], "External Electives Select from the following: 2, 3 2-3", f"{CS}:600", 2, 3),
        U("table:CS:artificial-intelligence-and-machine-learning", MIN23, f"{CS}:600", 23),
        CAP([f"{AI}-g4", f"{AI}-g5"], f"{CS}:600", COMBINED),
        U([f"{DE}-g5"], "External Electives Select from the following: 1, 2 5-6", f"{CS}:603", 5, 6),
        U("table:CS:data-engineering", MIN23, f"{CS}:603", 23),
        CAP([f"{DE}-g5"], f"{CS}:603", COMBINED),
        U([f"{GD}-g4"], "Computer Science Electives Select from the following: 1, 2 7-8", f"{CS}:606", 7, 8),
        U([f"{GD}-g5"], "External Electives Select from the following: 1, 2 2-3", f"{CS}:606", 2, 3),
        U("table:CS:game-development", MIN23, f"{CS}:606", 23),
        CAP([f"{GD}-g4", f"{GD}-g5"], f"{CS}:606", COMBINED),
        U([f"{GR}-g2"], "Graphics Electives Select from the following: 6", f"{CS}:609", 6, 6),
        U([f"{GR}-g3"], "Concentration Electives Select from the following: 1, 2 6-7", f"{CS}:609", 6, 7),
        U([f"{GR}-g4"], "External Electives Select from the following: 1, 2 5-6", f"{CS}:609", 5, 6),
        U("table:CS:graphics", MIN23, f"{CS}:609", 23),
        CAP([f"{GR}-g3", f"{GR}-g4"], f"{CS}:609", COMBINED),
        U([f"{PS}-g3"], "Concentration Electives Select from the following: 1, 2, 3 8-9", f"{CS}:612", 8, 9),
        U([f"{PS}-g5"], "External Electives Select from the following: 1, 2 2-3", f"{CS}:612", 2, 3),
        U("table:CS:privacy-and-security", MIN23, f"{CS}:612", 23),
        CAP([f"{PS}-g3", f"{PS}-g5"], f"{CS}:612", COMBINED),
        NOTE("Topic courses require department approval; they are never suggested.",
             "Topic courses require department approval. Please contact department for a list of approved topics.",
             f"{CS}:612", groups=[f"{PS}-g3"]),
    ],
    "SE": [
        U(["SE-g13"], "Software Engineering Electives Select from the following: 2 3-4", f"{SE}:569", 3, 4),
        CAP(["SE-g13"], f"{SE}:569", COMBINED),
        NOTE("Technical Electives (3-7 units) come from a list this planner does not read: not filled.",
             "Technical Electives Select from the list in Technical Electives below: 2 3-7", f"{SE}:569",
             major="SE", concentration="general"),
        NOTE("Approved Mathematics/Statistics/Science Electives (6 units) come from a list this planner does not "
             "read: not filled.",
             "Approved Mathematics/Statistics/Science Electives Select from the list in Approved "
             "Mathematics/Statistics/Science Electives below: 6", f"{SE}:569", major="SE", concentration="general"),
    ],
    "CPE": [
        U(["CPE-computer-hardware-engineering-g3"], "Technical Electives Select from the following: 2, 3 12",
          f"{CPE}:600", 12, 12),
        U(["CPE-computer-hardware-engineering-g3"], "A minimum of 3 units must be taken at the 3000-5000 level.",
          f"{CPE}:600", 3, levels=[3000, 5000]),
        CAP(["CPE-computer-hardware-engineering-g3"], f"{CPE}:600", COMBINED),
        NOTE("Excess senior-project units may count toward technical electives; not counted here.",
             "Excess units completed for senior project may be applied toward technical electives.", f"{CPE}:600",
             groups=["CPE-computer-hardware-engineering-g3"]),
        U(["CPE-robotics-and-autonomous-systems-g4"], "Robotic Electives Select from the following: 1, 2 11",
          f"{CPE}:609", 11, 11),
        CAP(["CPE-robotics-and-autonomous-systems-g4"], f"{CPE}:609", "A maximum of 4 units from"),
        NOTE("Up to 4 of these units may be any 3000-4000 level CPE, CSC, EE, ENGR or ME course; only the listed "
             "courses are suggested.",
             "Select any 3000-4000 level CPE, CSC, EE, ENGR, or ME courses up to 4 units", f"{CPE}:609",
             groups=["CPE-robotics-and-autonomous-systems-g4"]),
        U(["CPE-security-g5"], "Concentration Elective Select from the following: 11", f"{CPE}:612", 11, 11),
        NOTE("Math/Science Support Elective (3 units): any ASTR, BIO, BOT, CHEM, GEOL, MATH, MCRO, MSCI, PHYS or "
             "STAT course; not filled.",
             "Math/Science Support Elective Select any ASTR, BIO, BOT, CHEM, GEOL, MATH, MCRO, MSCI, PHYS, or STAT "
             "course 1 3", f"{CPE}:594", major="CPE", concentration="general"),
        NOTE("Technical Electives (14 units): any 3000-5000 level CPE, CSC or EE course, and up to 4 units of any "
             "2000-5000 level College of Engineering or College of Science and Mathematics course; not filled.",
             "Technical Electives Select from the following: 2 14 Select any 2000-5000 level course offered by the "
             "College of Engineering or Bailey College of Science and Mathematics up to 4 units Select any "
             "3000-5000 level CPE, CSC, or EE courses", f"{CPE}:594", major="CPE", concentration="general"),
    ],
    "EE": [
        U(["EE-g31", "EE-g32", "EE-g33"], "Approved Electrical Engineering Electives Select from the following: 15",
          f"{EE}:580", 15),
        U(["EE-g31"], "A minimum of 8 units from the EE Technical Electives list is required.", f"{EE}:580", 8),
        U(["EE-g32"], "A maximum of 4 units may come from either the Non-EE Technical Electives or the "
                      "Lower-Division Electives list", f"{EE}:580", hi=4),
        U(["EE-g33"], "A maximum of 4 units may come from either the Non-EE Technical Electives or the "
                      "Lower-Division Electives list", f"{EE}:580", hi=4),
        U(["EE-g32", "EE-g33"], "with a combined maximum of 7 units allowed across both lists.", f"{EE}:580", hi=7),
        # The concentrations (fix c). ECC's Lower-Division list has the General Curriculum's options, so it keeps the
        # id EE-g33, and a row applies wherever all its groups are: EE-r4 (the General Curriculum's footnote) and
        # EE-r8 (ECC's) both cap EE-g33 at 4 units in both plans, the same cap.
        U([f"{ECC}-g0", "EE-g33"], "Approved Electrical Engineering Electives Select from the following: 1 15",
          f"{EE}:583", 15),
        U([f"{ECC}-g0"], "A minimum of 11 units from the EE Technical Electives list is required.", f"{EE}:583", 11),
        U(["EE-g33"], "A maximum of 4 units may come from the Lower-Division Electives list.", f"{EE}:583", hi=4),
        U(["EE-power-g1", "EE-power-g2"], "Approved Electrical Engineering Electives Select from the following: 12",
          f"{EE}:586", 12),
        U(["EE-power-g1"], "A minimum of 8 units from the EE Technical Electives list is required.", f"{EE}:586", 8),
        U(["EE-power-g2"], "A maximum of 4 units may come from the Lower-Division Electives list.", f"{EE}:586", hi=4),
    ],
    "ME": [
        U(["ME-g33"], "Technical Electives Select from the following: 2,3,4 11-12", f"{ME}:584", 11, 12),
        U(["ME-g33"], "Select 8-12 units from the following ME courses:", f"{ME}:584", 8, 12, subjects=["ME"]),
        NOTE("The ME part may also be any ME 4000 or 5000 level course (not required or senior project), and up to "
             "4 units any 3000-5000 level College of Engineering course; only the listed courses are suggested.",
             "Any ME 4000 or 5000 level course with the exception of required (major) and senior project courses. "
             "Select 0 - 4 units from: Any 3000-4000 level or 5000 level course in the College of Engineering",
             f"{ME}:584", groups=["ME-g33"]),
        U(["ME-energy-resources-g5"], "Technical Electives Select from the following: 8-9", f"{ME}:587", 8, 9),
        U(["ME-manufacturing-g6"], "Manufacturing Electives Select from the following: 3-4", f"{ME}:596", 3, 4),
    ],
    "MATH": [
        C(["MATH-g17"], "General Mathematics Track Select 7 courses from List A", f"{MATH}:569", 7, 7),
        U(["MATH-g17"], "Select one of the following Tracks: 2, 3, 4, 5 21-23", f"{MATH}:569", 21, 23),
        U(["MATH-g17"], "A maximum of 14 units may be at the 1000-2000-3000 level.", f"{MATH}:569", hi=14,
          levels=[1000, 3000]),
        U(["MATH-g17"], "A maximum of 4 units may be at the 1000-2000 level.", f"{MATH}:569", hi=4,
          levels=[1000, 2000]),
        U(["MATH-g17"], "A maximum of 8 units may be from non-MATH prefix courses.", f"{MATH}:569", hi=8,
          not_subjects=["MATH"]),
        NOTE("Assuming General track (7 courses from List A); the planner has no track choice.",
             "Select one of the following Tracks: 2, 3, 4, 5 21-23 General Mathematics Track Select 7 courses from "
             "List A", f"{MATH}:569", groups=["MATH-g17"]),
        NOTE("Applied Mathematics Track: 4 courses from List A and 3 from List B; not filled.",
             "Applied Mathematics Track Select 4 courses from List A and 3 courses from List B", f"{MATH}:569",
             groups=["MATH-g18"]),
        NOTE("Teaching Mathematics Track: 3 courses from List A and 4 from List C; not filled.",
             "Teaching Mathematics Track Select 3 courses from List A and 4 courses from List C", f"{MATH}:569",
             groups=["MATH-g19"]),
    ],
    "STAT": [
        U(["STAT-g14"], "List B Select from the following: 9", f"{STAT}:569", 9),
        NOTE("List A courses not used for the required List A group (STAT-g13) also count here; that group asks "
             "for 9 units but the plan schedules one course of it.",
             "Select any course from List A that was not taken to satisfy the requirement listed above",
             f"{STAT}:569", groups=["STAT-g14"]),
    ],
    "PHYS": [
        NOTE("Technical Electives (19 units): any 3000-4000 level ASTR, CSC, DATA, GEOL, MATH, PHYS or STAT course, "
             "or CSC 2600 or CHEM 1122; an open list, not filled.",
             "Technical Electives Select from the following: 19 Select any 3000-4000 level ASTR, CSC, DATA, GEOL, "
             "MATH, PHYS, or STAT courses", f"{PHYS}:569", groups=["PHYS-g14"]),
        CAP(["PHYS-g14"], f"{PHYS}:569", "Total combined elective credit in"),
    ],
}

# The three forms a capping footnote takes; each gives (max, codes) pairs.
CAP_FORMS = [
    re.compile(r"A combined maximum of (\d+) units may be taken from (.+?); of which up to a combined (\d+) units "
               r"may be taken from (.+?)\."),
    re.compile(r"A maximum of (\d+) units from (.+?)\."),
    re.compile(r"Total combined elective credit in (.+?) limited to (\d+) units\."),
]


def parse_cap(text, start):
    """The first capping footnote on the line that begins with `start`: [(max units, codes)], the sentence."""
    i = text.find(start)
    if i < 0:
        raise ValueError(f"no footnote starting {start!r}")
    rest = text[i:]
    for k, form in enumerate(CAP_FORMS):
        m = form.match(rest)
        if not m:
            continue
        codes = lambda s: [f"{a} {b}" for a, b in CODE.findall(s)]
        if k == 0:
            return [(int(m.group(1)), codes(m.group(2))), (int(m.group(3)), codes(m.group(4)))], m.group(0)
        if k == 1:
            return [(int(m.group(1)), codes(m.group(2)))], m.group(0)
        return [(int(m.group(2)), codes(m.group(1)))], m.group(0)
    raise ValueError(f"footnote {rest[:80]!r} has no known form")


# ---------------------------------------------------------------- exclusion

TITLE = re.compile(r"^(Special Problems|Special Advanced (Topics|Laboratory|Activity)|Cooperative Education|"
                   r"Individual Study|Independent Study|Internship)\b")


def needs_consent(t):
    """Does every path through the prerequisite tree pass a CONSENT leaf?"""
    if not t:
        return False
    if "leaf" in t:
        return t["leaf"] == "CONSENT"
    parts = [needs_consent(a) for a in t["args"]]
    return any(parts) if t["op"] == "AND" else all(parts)


def exclusion(code, node, row):
    title, desc = (node or {}).get("title") or "", (row or {}).get("description") or ""
    why = []
    if TITLE.search(title):
        why.append(f"title: {TITLE.search(title).group(0)}")
    if "Class Schedule will list" in desc:
        why.append("variable topic: \"Class Schedule will list\"")
    if needs_consent((node or {}).get("tree")):
        why.append("needs consent: " + ((node or {}).get("prereq_text") or ""))
    if "Credit/No Credit grading only" in desc:
        why.append("Credit/No Credit grading only")
    return why


# ---------------------------------------------------------------- build

def build():
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    graph = json.loads(GRAPH.read_text(encoding="utf-8"))
    raw_rows = json.loads(COURSES.read_text(encoding="utf-8"))
    alias = crosslist_aliases(raw_rows)
    canon = lambda c: alias.get(c, c)
    nodes = {n["id"]: n for n in graph["nodes"]}
    raw = {r["code"]: r for r in raw_rows}

    groups, tables = {}, {}
    for major, p in programs.items():
        for g in p["groups"]:
            groups[g["id"]] = g
            if g["source"] == "general curriculum" and g["kind"] != "note":
                tables.setdefault(f"{major}:general", []).append(g["id"])
        for c in p.get("concentrations", []):
            for g in c["groups"]:
                groups[g["id"]] = g
                if g["kind"] != "note":
                    tables.setdefault(f"{major}:{c['key']}", []).append(g["id"])

    out = {"majors": {}, "excluded": {}}
    for major, spec in SPEC.items():
        rows, notes = [], []
        for k, s in enumerate(spec):
            file = f"{PAGES}/{s['line'].split(':')[0]}"
            line = int(s["line"].split(":")[1])
            text = line_text(file, line)
            ids = tables[s["groups"][6:]] if isinstance(s["groups"], str) else s["groups"]
            missing = [g for g in ids if g not in groups]
            if missing:
                raise ValueError(f"{major} row {k}: unknown groups {missing}")
            if "note" in s:
                if s["quote"] not in text:
                    raise ValueError(f"{file}:{line} does not contain {s['quote']!r}")
                notes.append({"id": f"{major}-n{len(notes) + 1}", "text": s["note"], "groups": ids,
                              "major": s["major"], "concentration": s["concentration"],
                              "quote": s["quote"], "file": file, "line": line})
                continue
            if s.get("cap"):
                caps, sentence = parse_cap(text, s["start"])
                for cap, codes in caps:
                    rows.append({"groups": ids, "codes": sorted({canon(c) for c in codes}), "count": "units",
                                 "min": None, "max": cap, "quote": sentence, "file": file, "line": line})
                continue
            if s["quote"] not in text:
                raise ValueError(f"{file}:{line} does not contain {s['quote']!r}")
            row = {"groups": ids, "count": s["count"], "min": s["min"], "max": s["max"],
                   "quote": s["quote"], "file": file, "line": line}
            for key in ("levels", "subjects", "not_subjects"):
                if key in s:
                    row[key] = s[key]
            rows.append(row)
        for i, r in enumerate(rows):
            r["id"] = f"{major}-r{i + 1}"
            rows[i] = {"id": r.pop("id"), **r}
        out["majors"][major] = {"rows": rows, "notes": notes}

    # every course of every flagged group, and every row's courses: excluded or not
    seen = set()
    for g in groups.values():
        if g.get("elective"):
            for o in g["options"]:
                seen |= set(o)
    for m in out["majors"].values():
        for r in m["rows"]:
            seen |= set(r.get("codes") or [])
    for c in sorted(seen):
        why = exclusion(c, nodes.get(c), raw.get(c))
        if why:
            out["excluded"][c] = {"title": (nodes.get(c) or {}).get("title"), "why": why}

    # Which max rows can ever bind: a row binds only through a course that may be suggested (in a filled group,
    # not excluded) or that the plan or the student may count.
    filled = {g for m in out["majors"].values() for r in m["rows"] if r["min"] is not None for g in r["groups"]}
    for m in out["majors"].values():
        for r in m["rows"]:
            if r.get("codes"):
                eligible = sorted({c for g in r["groups"] if g in filled for o in groups[g]["options"] for c in o
                                   if c in r["codes"] and c not in out["excluded"]})
                r["eligible"] = eligible
    out["rule"] = __doc__[__doc__.index("Courses never suggested"):__doc__.index("Run from")].strip()
    return out


def main():
    out = build()
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_JS.write_text("window.ELECTIVE_FILL = " + json.dumps(out, ensure_ascii=False) + ";\n", encoding="utf-8")
    n = sum(len(m["rows"]) for m in out["majors"].values())
    print(f"{n} constraint rows, {sum(len(m['notes']) for m in out['majors'].values())} notes, "
          f"{len(out['excluded'])} excluded courses -> {OUT}, {OUT_JS}")


if __name__ == "__main__":
    main()
