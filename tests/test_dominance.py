"""Tests for prereq.analysis.dominance on small hand-made graphs and on the real data."""
from pathlib import Path

import pytest

from prereq.analysis.dominance import DEGREE, Model, analyse, immediate_dominators, load_js


def C(code):
    return {"leaf": "COURSE", "code": code}


def make(trees, groups):
    graph = {"nodes": [{"id": c, "kind": "catalog", "tree": t} for c, t in trees.items()], "edges": []}
    reqs = {"groups": [{"kind": "required" if len(g) == 1 else "choose", "options": g} for g in groups]}
    return Model(graph, reqs)


def test_and_prerequisites_both_dominate():
    m = make({"A 1000": None, "B 1000": None, "X 2000": {"op": "AND", "args": [C("A 1000"), C("B 1000")]}},
             [[["X 2000"]]])
    dom = m.dominators()
    assert dom["X 2000"] == {"A 1000", "B 1000", "X 2000"}
    assert dom[DEGREE] == {"A 1000", "B 1000", "X 2000"}


def test_or_alternatives_dominate_nothing():
    m = make({"A 1000": None, "B 1000": None, "X 2000": {"op": "OR", "args": [C("A 1000"), C("B 1000")]}},
             [[["X 2000"]]])
    assert m.dominators()["X 2000"] == {"X 2000"}


def test_shared_course_under_or_still_dominates():
    # X needs (A and S) or (B and S): S is on every path, A and B are not.
    tree = {"op": "OR", "args": [{"op": "AND", "args": [C("A 1000"), C("S 1000")]},
                                 {"op": "AND", "args": [C("B 1000"), C("S 1000")]}]}
    m = make({"A 1000": None, "B 1000": None, "S 1000": None, "X 2000": tree}, [[["X 2000"]]])
    assert m.dominators()["X 2000"] == {"S 1000", "X 2000"}


def test_consent_and_retired_codes_are_not_real_alternatives():
    # "A 1000 or consent of instructor" and "A 1000 or OLD 101": A still dominates (ADR 0001).
    consent = {"op": "OR", "args": [C("A 1000"), {"leaf": "CONSENT"}]}
    retired = {"op": "OR", "args": [C("A 1000"), C("OLD 101")]}
    m = make({"A 1000": None, "X 2000": consent, "Y 2000": retired}, [[["X 2000"]], [["Y 2000"]]])
    dom = m.dominators()
    assert "A 1000" in dom["X 2000"] and "A 1000" in dom["Y 2000"]


def test_choice_group_course_is_not_essential():
    m = make({"A 1000": None, "B 1000": None}, [[["A 1000"], ["B 1000"]]])
    assert m.dominators()[DEGREE] == frozenset()


def test_dominance_is_not_a_tree():
    m = make({"A 1000": None, "B 1000": None, "X 2000": {"op": "AND", "args": [C("A 1000"), C("B 1000")]}},
             [[["X 2000"]]])
    assert immediate_dominators(m.dominators(), "X 2000") == ["A 1000", "B 1000"]


REAL = Path("web/graph_data.js").exists() and Path("web/requirements_data.js").exists()


@pytest.mark.skipif(not REAL, reason="needs web/graph_data.js and web/requirements_data.js")
def test_real_data_matches_brute_force():
    res = analyse(load_js(Path("web/graph_data.js")), load_js(Path("web/requirements_data.js")))
    assert res["check"]["mismatches"] == []
    assert {"CSC 1001", "CSC 2001", "MATH 2031"} <= set(res["essential"])
    # The two calculus tracks (1261/1262 vs 1264/1265) make each track bypassable.
    assert "MATH 1262" not in res["essential"] and "MATH 1265" not in res["essential"]


def test_a_group_that_needs_k_options_is_k_of_its_options():
    """STAT-g13 needs 3 of 10 (fix b): a course is avoided only if k options avoid it. Here P is a prerequisite of
    two of three options: one of three avoids it (P is not essential), two of three cannot (P is essential). The
    dataflow agrees with the brute force (remove P, see whether the degree is still achievable)."""
    trees = {"P 1000": None, "X 2000": C("P 1000"), "Y 2000": C("P 1000"), "Z 2000": None}
    opts = [["X 2000"], ["Y 2000"], ["Z 2000"]]
    for k, essential in ((1, False), (2, True), (3, True)):
        graph = {"nodes": [{"id": c, "kind": "catalog", "tree": t} for c, t in trees.items()], "edges": []}
        m = Model(graph, {"groups": [{"kind": "choose", "options": opts, **({"count": k} if k > 1 else {})}]})
        dom = m.dominators()[DEGREE]
        assert ("P 1000" in dom) == essential, k
        assert (not m.achievable(removed="P 1000")[1]) == essential, k
        assert ("Z 2000" in dom) == (k == 3), k
    graph = {"nodes": [{"id": c, "kind": "catalog", "tree": t} for c, t in trees.items()], "edges": []}
    m = Model(graph, {"groups": [{"kind": "choose", "count": 4, "options": opts}]})
    assert m.dominators()[DEGREE] is None and not m.achievable()[1]        # 4 of 3: unsatisfiable
