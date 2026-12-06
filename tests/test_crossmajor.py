"""Tests for the cross-major pipeline: ranking robustness, cross-listing. (Elective groups: test_choice.py
and test_requirements.py.)"""
from prereq.analysis.crossmajor import kendall_tau, ranking
from prereq.graph.build import crosslist_aliases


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
