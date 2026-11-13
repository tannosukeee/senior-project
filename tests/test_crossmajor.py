"""Tests for the cross-major pipeline: elective detection, ranking robustness, cross-listing."""
from prereq.analysis.crossmajor import is_elective, kendall_tau, ranking
from prereq.graph.build import crosslist_aliases


def test_is_elective():
    assert is_elective({"kind": "choose", "units": None, "label": "List A", "options": [["A 1"], ["B 1"]]})
    assert is_elective({"kind": "choose", "units": [9, 16], "label": "Technical Electives", "options": [["X"]] * 40})
    senior = {"kind": "choose", "units": [2, 8], "label": "Senior Project", "options": [["X"]] * 7}
    life = {"kind": "choose", "units": [4, 4], "label": "Life Science Support Elective", "options": [["X"]] * 5}
    assert not is_elective(senior) and not is_elective(life)
    assert not is_elective({"kind": "required", "units": None, "label": "x", "options": [["A 1"]]})


def test_kendall_tau():
    assert kendall_tau(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert kendall_tau(["a", "b", "c"], ["c", "b", "a"]) == -1.0


def test_ranking_most_fragile_first():
    res = {"X": {"components": {"a": 0.9, "b": 0.1}}, "Y": {"components": {"a": 0.2, "b": 0.2}}}
    assert ranking(res, ["a", "b"]) == ["X", "Y"]
    assert ranking(res, ["b"]) == ["Y", "X"]


def test_crosslisting_needs_the_explicit_note():
    rows = [
        {"code": "CSC 2050", "title": "System Software Mechanics", "description": "Crosslisted as CPE/ CSC 2050 ."},
        {"code": "CPE 2050", "title": "System Software Mechanics", "description": "Crosslisted as CPE/ CSC 2050 ."},
        {"code": "CSC 4400", "title": "Special Problems", "description": "Formerly CSC 400."},
        {"code": "CE 4400", "title": "Special Problems", "description": "Formerly CE 400."},
    ]
    assert crosslist_aliases(rows) == {"CPE 2050": "CSC 2050"}      # same title alone is not enough
