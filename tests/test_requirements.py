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
