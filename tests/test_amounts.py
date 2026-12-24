"""A "Select ... N" amount whose courses follow in sub-rows or sub-lists is kept (fix a, docs/report/limitations.md
"lost amounts"): in the "amount" of the groups it covers, with their ids; a "Select" row the parser reads no course
for is kept in free_text with its units. Group ids, kinds, units, options and elective flags do not change."""
import json
import subprocess
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from prereq.graph import all_programs as A
from prereq.graph.requirements import link_amounts, mark_electives, parse_table

TAG = "report-2026-12-18"
CATALOG = {"AAA 1000", "AAA 2000", "AAA 3000", "BBB 1000", "BBB 2000", "CCC 1000"}


def rows(*rs):
    """A catalog table: ("text", hours) for a comment row, ("CODE", None) for a course; "  " before a sub-row."""
    out = []
    for text, hours in rs:
        indent = text.startswith("  ")
        text = text.strip()
        wrap = (lambda x: f'<div class="blockindent">{x}</div>') if indent else (lambda x: x)
        if text[:3].isupper() and text[3] == " " and text[4:].isdigit():
            out.append(f'<tr><td class="codecol">{wrap(f"<a>{text}</a>")}</td><td>t</td>'
                       f'<td class="hourscol">{hours or ""}</td></tr>')
        else:
            out.append(f'<tr><td colspan="2">{wrap(f"<span class=courselistcomment>{text}</span>")}</td>'
                       f'<td class="hourscol">{hours or ""}</td></tr>')
    return BeautifulSoup(f'<table class="sc_courselist">{"".join(out)}</table>', "html.parser").table


def parse(*rs):
    free = []
    groups = mark_electives(parse_table(rows(*rs), CATALOG, "core", free))
    for k, g in enumerate(groups):
        g["id"] = f"X-g{k}"
    return link_amounts(groups, "page.html", free), free


def test_an_amount_over_a_sub_row_is_kept():
    """STAT List B: "Select from the following: 9", then "Select any course from List A ...", then courses."""
    groups, free = parse(("List B", None), ("Select from the following:", 9),
                         ("  Select any course from List A that was not taken", None),
                         ("  AAA 1000", None), ("  AAA 2000", None))
    [g] = groups
    assert g["label"] == "List B" and g["units"] is None and g["elective"]
    assert g["amount"]["units"] == [9, 9] and g["amount"]["groups"] == ["X-g0"]
    assert g["amount"]["rows"] == ["Select any course from List A that was not taken"]
    assert g["amount"]["line"].startswith("page.html:") and not free


def test_one_amount_over_several_lists_names_them_all():
    """EE: "Select from the following: 15" over three labelled lists, each its own group."""
    groups, _ = parse(("Approved Electives", None), ("Select from the following:", 15),
                      ("  Technical Electives", None), ("  AAA 1000", None), ("  AAA 2000", None),
                      ("  Non-Major Electives", None), ("  BBB 1000", None), ("  BBB 2000", None),
                      ("CCC 1000", 4))
    lists = groups[:2]
    assert [g["label"] for g in lists] == ["Technical Electives", "Non-Major Electives"]
    assert all(g["amount"] is lists[0]["amount"] and g["units"] is None for g in lists)
    assert lists[0]["amount"]["groups"] == ["X-g0", "X-g1"] and lists[0]["amount"]["units"] == [15, 15]
    assert groups[2]["options"] == [["CCC 1000"]] and "amount" not in groups[2]       # the row with units ends it


def test_a_select_with_no_course_is_free_text_with_its_units():
    """CPE General Curriculum: "Select any ASTR, BIO ... course 3" names no course: kept, not dropped."""
    groups, free = parse(("Math/Science Support Elective", None), ("Select any AAA or BBB course", 3),
                         ("CCC 1000", 4))
    assert [g["options"] for g in groups] == [[["CCC 1000"]]]
    assert free == [{"label": "Math/Science Support Elective", "section": None, "units": [3, 3],
                     "text": "Select any AAA or BBB course", "rows": [], "line": free[0]["line"]}]
    assert free[0]["line"].startswith("page.html:")


def test_a_plain_select_list_is_unchanged():
    groups, free = parse(("Support", None), ("Select from the following:", 8), ("AAA 1000", None), ("AAA 2000", None))
    assert [(g["units"], "amount" in g) for g in groups] == [([8, 8], False)] and not free


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def at_tag(path):
    try:
        return json.loads(subprocess.run(["git", "show", f"{TAG}:{path}"], capture_output=True, check=True,
                                         text=True).stdout)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip(f"tag {TAG} not available")


def all_groups(programs):
    for code, p in programs.items():
        for g in p["groups"]:
            yield (code, None, g)
        for c in p.get("concentrations", []):
            for g in c["groups"]:
                yield (code, c["key"], g)


# Changes since the tag, each made on purpose (docs/report/changes_since_report.md). Empty after fix a.
CHANGED = {}


@pytest.mark.parametrize("path", ["data/processed/programs.json", "data/processed/programs_extra.json"])
def test_the_structure_is_unchanged_since_the_report(path):
    """Every group read at the report tag keeps its id, kind, units, options and elective flag."""
    shape = lambda g: {k: g.get(k) for k in ("kind", "units", "options", "elective")}
    then = {(c, k, g["id"]): shape(g) for c, k, g in all_groups(at_tag(path))}
    now = {(c, k, g["id"]): shape(g) for c, k, g in all_groups(load(path))}
    assert set(then) <= set(now)
    assert {key: now[key] for key in then if now[key] != then[key]} == CHANGED


def amount(programs, code, gid):
    return next(g["amount"] for c, k, g in all_groups(programs) if c == code and g["id"] == gid)


def test_the_amounts_once_lost_are_read():
    p = load("data/processed/programs.json")
    assert amount(p, "STAT", "STAT-g14")["units"] == [9, 9]
    assert amount(p, "PHYS", "PHYS-g14")["units"] == [19, 19]
    assert amount(p, "ME", "ME-g33")["units"] == [11, 12]
    assert amount(p, "EE", "EE-g31")["units"] == [15, 15]
    assert amount(p, "EE", "EE-g31")["groups"] == ["EE-g31", "EE-g32", "EE-g33"]
    assert amount(p, "MATH", "MATH-g17")["groups"] == ["MATH-g17", "MATH-g18", "MATH-g19"]
    assert [g["label"] for c, k, g in all_groups(p) if g["id"] in ("STAT-g14", "PHYS-g14")] == \
        ["List B", "Technical Electives"]
    cpe = {f["label"]: f["units"] for f in p["CPE"]["free_text"]}
    assert cpe == {"Math/Science Support Elective": [3, 3], "Technical Electives": [14, 14]}


def test_the_amounts_agree_with_the_auto_fill_rows():
    """elective_fill.py reads these amounts from the catalog lines; the parser now reads the same ones."""
    p = load("data/processed/programs.json")
    rows = {r["id"]: r for m in load("data/processed/elective_fill.json")["majors"].values() for r in m["rows"]}
    for rid, code, gid in (("STAT-r1", "STAT", "STAT-g14"), ("ME-r1", "ME", "ME-g33"), ("EE-r1", "EE", "EE-g31")):
        a, r = amount(p, code, gid), rows[rid]
        assert a["units"] == [r["min"], r["max"] or r["min"]] and a["groups"] == r["groups"], rid
        assert f"{r['file']}:{r['line']}" == a["line"], rid


def test_the_track_layouts_are_flagged():
    """An amount over several lists with a rule on which lists (one track, one emphasis area, two different
    subdisciplines) is kept, but the plan does not check the rule: a "tracks" check, so the two Financial Management
    concentrations stay "Needs work" and so do the programs with that layout."""
    h = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    for code in ("business-administration-bs", "economics-bs"):
        c = next(c for c in h[code]["concentrations"] if c["key"] == "financial-management")
        assert c["status"] == "needs work" and [x["kind"] for x in c["table"]["checks"]] == ["tracks"], code
    for code in ("MATH", "chemistry-bs", "agricultural-science-bs", "communication-studies-ba"):
        assert "tracks" in [x["kind"] for t in h[code]["tables"] for x in t["checks"]], code
        assert h[code]["status"] == "needs work", code


def test_free_text_with_units_is_always_reported():
    """A "Select" row kept in free_text is never planned, so it is always a check (CPE Computer Systems'
    "Select any BIO, BOT, ... course", 3 units, counts toward the table's units but keeps the label "Needs work")."""
    h = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    c = next(c for c in h["CPE"]["concentrations"] if c["key"] == "computer-systems")
    assert c["status"] == "needs work" and [x["kind"] for x in c["table"]["checks"]] == ["free_text"]
    for p in h.values():
        for t in [*p["tables"], *[c["table"] for c in p["concentrations"]]]:
            texts = [x["text"] for x in t["checks"]]
            assert len(texts) == len(set(texts)), (p["code"], t["table"])


def test_only_stat_list_a_needs_several_options():
    """Fix b: a choice group of equal-unit options whose amount needs several of them gets "count" (mark_counts):
    STAT-g13, "List A — Select from the following: 9" of 3-unit courses (data/raw/programs/bs-stat.html:569),
    needs 3. No other group of our 8 majors or their concentrations; the new majors are not marked."""
    marked = {(c, k, g["id"]): g["count"] for c, k, g in all_groups(load("data/processed/programs.json")) if "count" in g}
    assert marked == {("STAT", None, "STAT-g13"): 3}
    assert not any("count" in g for c, k, g in all_groups(load("data/processed/programs_extra.json")))


def test_mark_counts_rule():
    from prereq.graph.requirements import mark_counts
    units = {"A": 3, "B": 3, "C": 3, "D": 4}.get
    g = lambda opts, u, **kw: {"kind": "choose", "units": u, "options": opts, **kw}
    groups = [g([["A"], ["B"], ["C"]], [9, 9]),          # 3 of 3-unit options
              g([["A"], ["B"]], [9, 9]),                 # needs 3, only 2 options: left as it was
              g([["A"], ["D"]], [6, 6]),                 # unequal units: left
              g([["A"], ["B"]], [3, 3]),                 # one option is the amount
              g([["A"], ["B"], ["C"]], [9, 9], elective=True)]
    mark_counts(groups, units)
    assert [x.get("count") for x in groups] == [3, None, None, None, None]


def test_units_on_a_section_header_are_an_amount_over_its_groups():
    """Fix d: "Concentration or Advanced Elective Courses 17" is a section header with units, then a label and an
    elective list (Biochemistry, data/raw/programs-all/biochemistry-bs.html:578). Its units are kept as the amount of
    the section's groups; the next header ends it. A header with no units is unchanged."""
    html = ('<table class="sc_courselist">'
            '<tr class="areaheader"><td colspan="2">MAJOR COURSES</td><td class="hourscol"></td></tr>'
            '<tr><td class="codecol"><a>AAA 1000</a></td><td>t</td><td class="hourscol">4</td></tr>'
            '<tr class="areaheader"><td colspan="2">Concentration or Advanced Elective Courses</td>'
            '<td class="hourscol">13-16</td></tr>'
            '<tr><td colspan="2"><span class="courselistcomment">Advanced Electives 2,3</span></td>'
            '<td class="hourscol"></td></tr>'
            '<tr><td class="codecol"><div class="blockindent"><a>BBB 1000</a></div></td><td>t</td>'
            '<td class="hourscol"></td></tr>'
            '<tr><td class="codecol"><div class="blockindent"><a>BBB 2000</a></div></td><td>t</td>'
            '<td class="hourscol"></td></tr>'
            '<tr class="areaheader"><td colspan="2">SUPPORT COURSES</td><td class="hourscol"></td></tr>'
            '<tr><td class="codecol"><a>CCC 1000</a></td><td>t</td><td class="hourscol">4</td></tr></table>')
    free = []
    groups = mark_electives(parse_table(BeautifulSoup(html, "html.parser").table, CATALOG, "core", free))
    for k, g in enumerate(groups):
        g["id"] = f"X-g{k}"
    groups = link_amounts(groups, "page.html", free)
    assert [("amount" in g, g["units"]) for g in groups] == [(False, [4, 4]), (True, None), (False, [4, 4])]
    g = groups[1]
    assert g["label"] == "Advanced Electives 2,3" and g["elective"] and g["options"] == [["BBB 1000"], ["BBB 2000"]]
    assert g["amount"]["units"] == [13, 16] and g["amount"]["groups"] == ["X-g1"]
    assert g["amount"]["text"] == "Concentration or Advanced Elective Courses" and not free


def test_the_header_amounts_are_read():
    """Only Biochemistry and Chemistry have units on a section header; none of our 8 majors does, so programs.json
    has no such amount. Their tables now read 118 and 115 of 120 units: what is left is the low ends of unit ranges
    (118-122, 115-125), a "unit ranges" check, not "units short". Both stay "Needs work"."""
    header = lambda p: {(c, g["id"]): g["amount"]["units"] for c, k, g in all_groups(p)
                        if g.get("amount") and not g["amount"]["text"].lower().startswith("select")}
    assert header(load("data/processed/programs.json")) == {}
    assert header(load("data/processed/programs_extra.json")) == {("biochemistry-bs", "biochemistry-bs-g17"): [17, 17],
                                                                 ("chemistry-bs", "chemistry-bs-g21"): [13, 16]}
    h = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    for code, units, kinds in (("biochemistry-bs", 118, ["unit_ranges"]), ("chemistry-bs", 115, ["unit_ranges", "tracks"])):
        [t] = h[code]["tables"]
        assert t["parsed_units"] == units and [x["kind"] for x in t["checks"]] == kinds, code
        assert h[code]["status"] == "needs work", code
    assert not any(x["kind"] == "units_short" for p in h.values() if not p["ours"] for t in p["tables"]
                   for x in t["checks"])
