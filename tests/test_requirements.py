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



# Groups flagged "elective" that the web app's isElective does not match yet: multi-course elective lists
# the planner still plans as one choice. Remove this list when the web reads the flag (after the Dec 7 user test).
FLAGGED_NOT_IN_WEB = {"SE-g13", "EE-g31", "EE-g32", "EE-g33", "MATH-g17", "MATH-g18", "MATH-g19", "STAT-g14", "PHYS-g14"}


def test_elective_flag_and_the_web_app():
    """Every group the web app's isElective matches is flagged; the other flagged groups are exactly the known list."""
    import re

    page = Path("web/index.html").read_text(encoding="utf-8")
    line = re.search(r"const isElective = g => (.+);", page).group(1)
    web = set(re.findall(r'g\.label === "([^"]+)"', line))
    assert web, "could not read isElective from web/index.html"

    def check(groups, where, known):
        assert all(isinstance(g.get("elective"), bool) for g in groups), where
        flagged = {g["id"] for g in groups if g["elective"]}
        in_web = {g["id"] for g in groups if g["label"] in web}
        assert in_web <= flagged, where
        assert flagged - in_web == known, where

    for path in ("data/processed/requirements.json", "web/requirements_data.js"):
        text = Path(path).read_text(encoding="utf-8")
        data = json.loads(text[text.index("=") + 1:].strip().rstrip(";") if path.endswith(".js") else text)
        check(data["groups"], path, set())                    # the CS fallback: no extra lists
    for path in ("data/processed/programs.json", "web/programs_data.js"):
        text = Path(path).read_text(encoding="utf-8")
        data = json.loads(text[text.index("=") + 1:].strip().rstrip(";") if path.endswith(".js") else text)
        check([g for p in data.values() for g in p["groups"]], path, FLAGGED_NOT_IN_WEB)
