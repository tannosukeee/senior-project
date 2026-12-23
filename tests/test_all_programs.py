"""Every San Luis Obispo bachelor's program for the planner (prereq.graph.all_programs): the extra graph, the per-program
files and the health record. Planner only: nothing here may change graph.json or what our 8 majors use."""
import json
import re
from pathlib import Path

import pytest

from prereq.graph import all_programs as A


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fresh():
    return A.run()


def test_outputs_match_a_fresh_run(fresh):
    patch, programs, res = fresh
    assert json.loads(json.dumps(patch)) == load(A.OUT_GRAPH)
    assert json.loads(json.dumps(programs)) == load(A.OUT_PROGRAMS)
    assert json.loads(json.dumps(res)) == load(A.OUT_HEALTH)
    assert A.OUT_DOC.read_text(encoding="utf-8") == A.report(res, patch)
    index = re.fullmatch(r"window\.PROGRAM_INDEX = (.*);\n", A.OUT_INDEX_JS.read_text(encoding="utf-8"), re.S)
    assert index and json.loads(index.group(1)) == json.loads(json.dumps(A.program_index(res)))
    files = {p.stem for p in A.OUT_PROGRAM_JS.glob("*.js")}
    assert files == set(programs)
    for code, p in programs.items():
        text = (A.OUT_PROGRAM_JS / f"{code}.js").read_text(encoding="utf-8")
        body = re.fullmatch(r"window\.PROGRAMS = window\.PROGRAMS \|\| \{\};\nwindow\.PROGRAMS\[(\"[^\"]+\")\] = (.*);\n", text, re.S)
        assert body and json.loads(body.group(1)) == code and json.loads(body.group(2)) == json.loads(json.dumps(p))


def test_graph_json_plus_the_patch_is_the_combined_graph(fresh):
    """graph.json + patch = build() on today's rows and the new pages (apply_patch is what the planner will do)."""
    from prereq.graph import build as B
    patch = fresh[0]
    base = load(A.GRAPH)
    saved = (dict(B.ALIAS), set(B.SCRAPED_SUBJECTS))
    try:
        B.SCRAPED_SUBJECTS.clear(); B.SCRAPED_SUBJECTS.update({"CSC", "MATH"})
        nodes, edges = B.build(load(A.CLAUSES) + A.extra_rows())
    finally:
        B.ALIAS.clear(); B.ALIAS.update(saved[0]); B.SCRAPED_SUBJECTS.clear(); B.SCRAPED_SUBJECTS.update(saved[1])
    pn, pe = A.apply_patch(base, patch)
    assert {n["id"]: n for n in pn} == {n["id"]: n for n in nodes}
    key = lambda e: (e["source"], e["target"], e["type"])
    assert sorted(map(key, pe)) == sorted(map(key, edges))


def test_the_patch_never_changes_a_course_of_todays_graph(fresh):
    """Only courses outside today's graph change: external ones in the new subjects become catalog or legacy."""
    patch = fresh[0]
    base = {n["id"]: n for n in load(A.GRAPH)["nodes"]}
    for c in patch["meta"]["changed_nodes"]:
        assert base[c]["kind"] == "external" and c.split()[0] in patch["meta"]["subjects"], c
    assert patch["edges_remove"] == []


def test_every_slo_program_once_and_the_solano_ones_excluded():
    m = load(A.PAGES / "MANIFEST.json")
    h = load(A.OUT_HEALTH)
    assert len(m["programs"]) == 67 and len(h["programs"]) == 67
    assert all("San Luis Obispo" in p["offered_at"] for p in m["programs"])
    assert {e["name"] for e in m["excluded"]} == {
        "Oceanography (BS)", "Facilities Engineering Technology (BS)", "International Strategy and Security (BA)",
        "Marine Engineering Technology (BS)", "Marine Transportation (BS)", "Mechanical Engineering (BS) (Solano Campus)"}
    assert [(p["code"], c["name"]) for p in h["programs"] for c in p["excluded_concentrations"]] == \
        [("business-administration-bs", "Supply Chain Management")]


def test_our_8_majors_are_not_in_the_new_program_files():
    programs = load(A.OUT_PROGRAMS)
    h = load(A.OUT_HEALTH)
    ours = {p["code"] for p in h["programs"] if p["ours"]}
    assert ours == {"CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"}
    assert not ours & set(programs) and len(programs) == 59
    assert {p["code"] for p in h["programs"] if p["flowchart"]} == {"CS", "SE", "CPE", "EE", "ME"}


def test_the_health_checks_find_the_known_gaps_of_our_majors():
    """Calibration: the gaps docs/report/limitations.md records for our majors show up. Since fix a
    (docs/report/changes_since_report.md) no amount of ours is lost: PHYS's 19 and STAT's 9 units are read, and what
    is left is the course set PHYS names in words, MATH's track rule, and the unit ranges. EE's lists are all read,
    so it is the one of our 8 that passes."""
    h = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    ours = ("CS", "CPE", "EE", "ME", "MATH", "PHYS", "STAT", "SE")
    kinds = lambda code: [x["kind"] for t in h[code]["tables"] for x in t["checks"]]
    assert not [c for c in ours for t in h[c]["tables"] if t["lost_amounts"]]
    assert kinds("PHYS") == ["free_text"] and kinds("STAT") == ["unit_ranges"] and "tracks" in kinds("MATH")
    assert any("3000-4000 level ASTR" in x["text"] for t in h["PHYS"]["tables"] for x in t["free_text"])
    assert {c for c in ours if h[c]["status"] == "pass"} == {"EE"} and not kinds("EE")


def test_manifest_has_one_entry_per_subject_page():
    man = load("data/raw/semester-2026/MANIFEST.json")
    files = {m["file"] for m in man}
    held = {p.as_posix() for p in Path("data/raw/semester-2026").glob("*.html") if p.name != "bs-computer-science.html"} \
        | {p.as_posix() for p in A.EXTRA_PAGES.glob("*.html")}
    assert files == held and len(man) == len(files)
    for m in man:
        assert m["url"].startswith("https://catalog.calpoly.edu/courses/") and m["subjects"]
        assert m["fetched_at"] or m.get("first_committed")


def index():
    return json.loads(re.fullmatch(r"window\.PROGRAM_INDEX = (.*);\n", A.OUT_INDEX_JS.read_text(encoding="utf-8"), re.S).group(1))


def test_the_four_labels():
    """Flowchart: CS, SE, CPE, EE, ME. By hand, no flowchart: MATH, STAT, PHYS. A new major: "passed" only when
    every automated check passed, else "Needs work"; never "verified"."""
    idx = index()
    assert idx["levels"] == {"1": "Checked against an example flowchart", "2": "Reviewed by hand, no example flowchart",
                             "3": "Automated checks passed, not verified", "4": "Needs work"}
    level = {p["code"]: p["level"] for p in idx["programs"]}
    assert {c for c, l in level.items() if l == 1} == {"CS", "SE", "CPE", "EE", "ME"}
    assert {c for c, l in level.items() if l == 2} == {"MATH", "STAT", "PHYS"}
    health = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    for c, l in level.items():
        if l >= 3:
            assert l == (3 if health[c]["status"] == "pass" else 4), c
    assert not any("verified" in v and "not verified" not in v for v in idx["levels"].values())


def test_a_higher_label_never_hides_a_known_gap():
    """Our 8 keep every failed check, in plain words, each mapped to its limitations.md entry in the data (the anchor
    exists), so the report can cite it; the planner links only the catalog page."""
    doc = Path("docs/report/limitations.md").read_text(encoding="utf-8")
    ours = {p["code"]: p for p in index()["programs"] if "health" in p}
    assert set(ours) == {"CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"} and not any("file" in p for p in ours.values())
    health = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    for code, p in ours.items():
        # every failed check is shown; EE has none since fix a (its three lists and their 15 units are read)
        assert len(p["health"]["checks"]) == sum(len(t["checks"]) for t in health[code]["tables"]), code
        assert (len(p["health"]["checks"]) == 0) == (code == "EE") == (health[code]["status"] == "pass"), code
        for c in p["health"]["checks"] + [x for cc in p["health"]["concentrations"].values() for x in cc["checks"]]:
            path, anchor = c["doc"].split("#")
            assert path == "docs/report/limitations.md"
            assert f'<a id="{anchor}"></a>' in doc, anchor
    phys = [c["text"] for c in ours["PHYS"]["health"]["checks"]]
    assert phys == ["\u201cSelect any 3000-4000 level ASTR, CSC, DATA, GEOL, MATH, PHYS, or STAT courses 2, 3\u201d "
                    "(part of 19 units) in Technical Electives is free text, not read as courses"]


def test_requirements_not_read_are_notes_never_planned():
    """Every lost amount and free-text "Select" row is a note with its catalog line; no group a plan schedules
    (not a note, not an elective list) has a missing or zero amount. Since fix a a note can also be a worded sub-row
    of a kept amount ("Any 3000-4000 level BIO ...", "A minimum of 6 units of any ... ENVE class"): it is one of
    that amount's rows."""
    programs = load(A.OUT_PROGRAMS)
    for code, p in programs.items():
        groups = p["groups"] + [g for c in p.get("concentrations", []) for g in c["groups"]]
        sub_rows = {r for g in groups if g.get("amount") for r in g["amount"]["rows"]}
        for n in p["health"]["notes"] + [x for c in p["health"]["concentrations"].values() for x in c["notes"]]:
            assert re.fullmatch(r"data/raw/programs-all/[\w-]+\.html:\d+", n["line"]), (code, n)
            assert n["text"].startswith("Select") or n["text"] in sub_rows, (code, n)
        for g in groups:
            if g["kind"] != "note" and not g["elective"]:
                assert g["units"] and g["units"][0] > 0, (code, g["id"])
    civil = programs["civil-engineering-bs"]["health"]["notes"]
    assert [(n["kind"], n["under"], n["units"]) for n in civil] == [("free_text", "Technical Electives", [18, 18])]


def test_the_planner_loads_the_extra_graph_only_for_a_new_major():
    """web/index.html writes the extra graph's script tag only for an index entry with a file (a new major),
    and the program files and the extra graph are not among the page's static scripts."""
    page = Path("web/index.html").read_text(encoding="utf-8")
    static = re.findall(r'<script src="([^"]+)"></script>', page)
    assert "programs_index.js" in static and not [s for s in static if "graph_extra" in s or s.startswith("programs/")]
    assert page.count("graph_extra_data.js") == 1
    assert 'if (entry && entry.file && !(window.PROGRAMS && PROGRAMS[code]))' in page


def test_the_planner_never_links_the_report():
    page = Path("web/index.html").read_text(encoding="utf-8")
    assert "c.doc" not in page and 'href="../docs' not in page
    assert all(p["url"].startswith("https://catalog.calpoly.edu/") for p in index()["programs"])
