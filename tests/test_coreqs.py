"""Corequisites: a course is never placed in a term before its corequisite, in the planner (web/index.html
withCoreqs, data/processed/planner_cases.json) and in the simulation (simulate.State.with_coreqs).

The corequisite trees are graph.json "coreq" (prereq.graph.build). No catalog corequisite asks for a grade or a
pass, so a failed corequisite still counts as attempted."""
import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from prereq.analysis import simulate as S
from prereq.analysis.choice import load_graph, with_major

GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")
CASES = Path("data/processed/planner_cases.json")
CLAUSES = Path("data/interim/courses_clauses.json")


@pytest.fixture(scope="module")
def graph():
    return load_graph(GRAPH)


@pytest.fixture(scope="module")
def programs():
    return json.loads(PROGRAMS.read_text(encoding="utf-8"))


def met(cur, t, have):
    return S.State(cur, set(), 0).satisfied(t, have)


def test_corequisite_trees_are_in_the_graph(graph):
    by = {n["id"]: n for n in graph["nodes"]}
    assert by["EE 3306L"]["coreq"] == {"leaf": "COURSE", "code": "EE 3306"}
    assert {"leaf": "COURSE", "code": "BIO 1111"} in by["BIO 1112"]["coreq"]["args"]
    assert by["BIO 1112"]["coreq"]["op"] == "OR"
    coreq_edges = {(e["source"], e["target"]) for e in graph["edges"] if e["type"] == "coreq"}
    assert ("CPE 2300", "CPE 2301") in coreq_edges


def test_no_catalog_corequisite_asks_for_a_pass():
    """The basis for treating a failed corequisite as attempted: no corequisite text mentions a grade."""
    if not CLAUSES.exists():
        pytest.skip("data/interim/courses_clauses.json not found")
    rows = json.loads(CLAUSES.read_text(encoding="utf-8"))
    texts = [r["clauses"]["coreq"] for r in rows if (r.get("clauses") or {}).get("coreq")]
    assert len(texts) > 100
    assert not [t for t in texts if re.search(r"grade|pass|\bC-|minimum|prior|previous|completion", t, re.I)]


def test_no_planner_case_has_a_course_before_its_corequisite(graph, programs):
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    where = {}
    for case in cases:
        cur = S.Curriculum(graph, programs[case["major"]], S.transition_only(graph))
        at = {}
        for k, row in enumerate(case["termsList"]):
            for c in row.split(": ", 1)[1].split(", "):
                if c:
                    at[c] = k
        for c, k in at.items():
            t = cur.coreq(c)
            assert not t or met(cur, t, {x for x, j in at.items() if j <= k}), (case["label"], c)
        where[case["label"]] = at
    same = lambda label, a, b: where[label][a] == where[label][b]
    assert same("CS freshman, F 2027", "BIO 1111", "BIO 1112")          # was 3 terms apart, BIO 1112 first
    assert same("CS AI & ML freshman, F 2027", "BIO 1111", "BIO 1112")
    assert same("SE freshman, F 2027", "BIO 1111", "BIO 1112")
    for label in ["CPE freshman, F 2027", "EE freshman, F 2027"]:
        assert same(label, "EE 3306", "EE 3306L"), label
        assert same(label, "CPE 2300", "CPE 2301"), label
    assert same("ME freshman, F 2027", "ME 1148", "IME 1143")           # mutual corequisites


def test_no_simulated_term_has_a_course_before_its_corequisite(graph, programs):
    opts = {"seed": 2026, "base_pass": S.BASE_PASS, "ability_sd": S.ABILITY_SD, "cap": S.UNIT_CAP,
            "summers": False, "cohort": 0}
    checked = 0
    for m, prog in programs.items():
        cur = S.Curriculum(graph, prog, S.transition_only(graph))
        rng = random.Random(f"coreq-{m}")
        for sid in range(30):
            states = []
            S.simulate_student(cur, set(), {}, rng, opts, None, sid, states)
            seen = set()
            first = {}
            for k, st in enumerate(states):
                seen |= set(st["taken"])
                for c in st["taken"]:
                    first.setdefault(c, k)
                    t = cur.coreq(c)
                    if t:
                        checked += 1
                        assert met(cur, t, seen), (m, sid, k, c)
            if m == "ME" and "ME 1148" in first:
                assert first["ME 1148"] == first["IME 1143"], sid
    assert checked > 1000


def test_with_coreqs(graph, programs):
    cur = S.Curriculum(graph, programs["ME"], S.transition_only(graph))
    s = S.State(cur, set(), 0)
    assert s.with_coreqs("ME 1148", {"ME 1148", "IME 1143"}, set()) == ["ME 1148", "IME 1143"]
    assert s.with_coreqs("ME 1148", {"ME 1148"}, set()) is None                 # the partner cannot go: both wait
    assert s.with_coreqs("ME 1148", {"ME 1148"}, {"IME 1143"}) == ["ME 1148"]   # attempted (passed or failed)


def test_the_planner_pulls_corequisites_in_and_both_wait_when_the_pair_does_not_fit():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/web_planner_check.mjs"], capture_output=True, text=True, check=True)
    out = json.loads(run.stdout)["coreq"]
    assert out["both"] == ["ME 1148", "IME 1143"]
    assert out["partner_not_ready"] is None
    assert out["partner_attempted"] == ["ME 1148"]
    terms = out["tight"]                                       # cap 6; ME 1148 and IME 1143 are 2 units each
    k = next(i for i, t in enumerate(terms) if "ME 1148" in t["courses"])
    assert "IME 1143" in terms[k]["courses"]
    assert any(t["season"] == terms[k]["season"] and t["units"] <= 4 for t in terms[:k])   # room for one only
