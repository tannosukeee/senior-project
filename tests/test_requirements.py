import json
from pathlib import Path

import pytest

DATA = Path("data/processed/requirements.json")


@pytest.fixture(scope="module")
def groups():
    if not DATA.exists():
        pytest.skip("requirements.json not found, run requirements.py first")
    return json.loads(DATA.read_text(encoding="utf-8"))["groups"]


def test_twelve_required_major_courses(groups):
    major = [g for g in groups if g["section"] == "Major Courses" and g["kind"] == "required"]
    assert len(major) == 12
    assert ["CSC 3449"] in [g["options"][0] for g in major]


def test_lab_is_taken_with_lecture(groups):
    # "CSC 1001 & CSC 1001L" is ONE item that needs both courses
    assert any(g["options"] == [["CSC 1001", "CSC 1001L"]] for g in groups)


def test_or_row_becomes_a_choice(groups):
    wgqs = [g for g in groups if ["WGQS 3350"] in g["options"]][0]
    assert wgqs["kind"] == "choose" and ["WGQS 3351"] in wgqs["options"]


def test_calculus_is_one_of_two_pairs(groups):
    calc = [g for g in groups if ["MATH 1261", "MATH 1262"] in g["options"]][0]
    assert calc["options"] == [["MATH 1261", "MATH 1262"], ["MATH 1264", "MATH 1265"]]


def test_technical_electives_need_9_to_16_units(groups):
    te = [g for g in groups if g["label"] == "Technical Electives"][0]
    assert te["units"] == [9, 16] and len(te["options"]) > 100



def load_groups(path):
    text = Path(path).read_text(encoding="utf-8")
    data = json.loads(text[text.index("=") + 1:].strip().rstrip(";") if path.endswith(".js") else text)
    return data["groups"] if "groups" in data else [g for p in data.values() for g in p["groups"]]


def test_the_web_app_reads_the_elective_flag():
    """isElective in web/index.html is the flag every analysis reads (choice.is_elective), and every group has it.
    tests/test_web_planner.py runs it on every group."""
    import re

    page = Path("web/index.html").read_text(encoding="utf-8")
    assert re.search(r"const isElective = g => Boolean\(g\.elective\);", page)
    for path in ("data/processed/requirements.json", "web/requirements_data.js",
                 "data/processed/programs.json", "web/programs_data.js"):
        assert all(isinstance(g.get("elective"), bool) for g in load_groups(path)), path


def test_planned_groups_share_no_course():
    """Only elective lists share courses with other groups, so the one-group-per-course rule
    (choice.claim_options; the catalog footnote at data/raw/programs/bs-cs.html:597) cannot change which
    option a planned group takes for a new student: the CPM analyses (q2s, crossmajor) need not apply it."""
    for path in ("data/processed/programs.json", "data/processed/requirements.json"):
        groups = [g for g in load_groups(path) if g["kind"] != "note" and not g["elective"]]
        major = lambda g: g["id"].split("-")[0] if "-" in g["id"] else "CS"     # requirements.json: CS, ids g0, g1...
        for m in {major(g) for g in groups}:
            seen = {}
            for g in (g for g in groups if major(g) == m):
                for c in {c for o in g["options"] for c in o}:
                    assert c not in seen, (path, c, seen.get(c), g["id"])
                    seen[c] = g["id"]
