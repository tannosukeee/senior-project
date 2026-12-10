"""The about page's student and figures (web/about_whatif.js, written by scripts/export_about_whatif.mjs): a CS
freshman, General Curriculum, no courses, from Fall 2027. The plan, the chain bound and the "with GE and electives"
count are the planner's own (planner_cases.json, planner_cases_electives.json); explain.py has the same student; the
page's scope line states the counts in web/programs_index.js. The browser side is in tests/e2e/test_user_flow.py."""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from prereq.analysis import explain

ABOUT = Path("web/about_whatif.js")
PAGE = Path("web/about.html")


def js_data(path, name):
    m = re.search(rf"window\.{name} = (.*);\n$", Path(path).read_text(encoding="utf-8"), re.S)
    return json.loads(m.group(1))


@pytest.fixture(scope="module")
def W():
    return js_data(ABOUT, "ABOUT_WHATIF")


def case(path, label):
    return next(c for c in json.loads(Path(path).read_text(encoding="utf-8"))["cases"] if c["label"] == label)


def test_about_whatif_is_what_the_export_writes(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = tmp_path / "about_whatif.js"
    subprocess.run(["node", "scripts/export_about_whatif.mjs", "--out", str(out)], capture_output=True, text=True, check=True)
    assert out.read_text(encoding="utf-8") == ABOUT.read_text(encoding="utf-8")


def test_the_student_is_a_cs_freshman_from_fall_2027(W):
    assert W["student"] == {"courses": [], "standing": "freshman", "major": "CS", "concentration": None}
    assert W["opts"] == {"start": "F 2027", "cap": 16, "summer": False}


def test_the_plan_and_chain_bound_are_the_planners(W):
    c = case("data/processed/planner_cases.json", "CS freshman, F 2027")
    terms = W["terms"][:W["base"]["terms"]]
    board = [f"{t}: " + ", ".join(x for x in W["planned"] if W["base"]["at"][x] == i) for i, t in enumerate(terms)]
    assert board == c["termsList"] and W["base"]["terms"] == c["terms"] == 7
    assert W["chainBound"] == c["chainBound"]


def test_with_ge_and_electives_matches_the_electives_case(W):
    """N = plan terms + ceil((GE units - room left under the cap with suggested electives) / cap)."""
    c = case("data/processed/planner_cases_electives.json", "CS freshman, F 2027")
    room = sum(max(0, t["cap"] - t["units"]) for t in c["terms"])
    n = len(c["off"]) + math.ceil(max(0, c["ge"] - room) / W["opts"]["cap"])
    assert W["withGe"]["terms"] == n == 8 and W["withGe"]["short"] == c["ge"] - room == 8
    assert "withGe.terms" in PAGE.read_text(encoding="utf-8")       # the sentence is built from it, not typed


def test_explain_has_the_same_student(W):
    s = explain.SAMPLE
    assert s["courses"] == W["student"]["courses"] and s["units"] == 0 and s["terms_used"] == 0
    assert s["level"] == explain.LEVELS.index(W["student"]["standing"])
    assert s["season"] == W["opts"]["start"].split()[0]
    advice = json.loads(Path("data/processed/explain.json").read_text(encoding="utf-8"))["advice"]["CS"]
    a = next(a for a in advice if a["student"] == "the about page's sample student")
    assert a["season"] == "F" and a["done"] == 0


def test_the_scope_line_states_the_program_counts():
    index = js_data("web/programs_index.js", "PROGRAM_INDEX")["programs"]
    total, full = len(index), sum("health" in p for p in index)       # our 8 majors carry their banner in the index
    assert (total, full) == (67, 8)
    line = f"Every San Luis Obispo bachelor's program; {full} with full analyses"
    page = PAGE.read_text(encoding="utf-8")
    assert f'<meta name="description" content="A prerequisite-graph course planner for Cal Poly students, read from the 2026-28 catalog. {line}.">' in page
    assert f'<meta property="og:description" content="A prerequisite-graph course planner for Cal Poly, read from the 2026-28 catalog. {line}.">' in page
    assert page.count(f'<p class="scope">{line}.</p>') == 1
    assert "8 majors" not in page
