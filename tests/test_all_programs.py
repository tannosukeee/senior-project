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
    """Calibration: the gaps docs/report/limitations.md records for our majors show up."""
    h = {p["code"]: p for p in load(A.OUT_HEALTH)["programs"]}
    lost = lambda code: [x["units"][0] for t in h[code]["tables"] for x in t["lost_amounts"]]
    assert lost("PHYS") == [19] and lost("STAT") == [9]
    assert any("Tracks" in x["text"] for t in h["MATH"]["tables"] for x in t["free_text"])
    assert all(p["status"] != "pass" for c, p in h.items() if c in ("CS", "CPE", "EE", "ME", "MATH", "PHYS", "STAT", "SE"))


def test_manifest_has_one_entry_per_subject_page():
    man = load("data/raw/semester-2026/MANIFEST.json")
    files = {m["file"] for m in man}
    held = {p.as_posix() for p in Path("data/raw/semester-2026").glob("*.html") if p.name != "bs-computer-science.html"} \
        | {p.as_posix() for p in A.EXTRA_PAGES.glob("*.html")}
    assert files == held and len(man) == len(files)
    for m in man:
        assert m["url"].startswith("https://catalog.calpoly.edu/courses/") and m["subjects"]
        assert m["fetched_at"] or m.get("first_committed")
