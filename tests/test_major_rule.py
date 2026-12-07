""""<Name> major" prerequisites: choice.for_major (the analyses) and forMajor (web/index.html).

An OTHER leaf whose whole text is a major's name followed by "major(s)" is met only for a student in that major.
PHIL 3323 "Junior standing or Philosophy major" (data/raw/semester-2026/phil.html:790) needs junior standing in CS."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from prereq.analysis import simulate as S
from prereq.analysis.choice import for_major, load_graph, required_major

GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")


@pytest.fixture(scope="module")
def graph():
    return load_graph(GRAPH)


@pytest.fixture(scope="module")
def programs():
    return json.loads(PROGRAMS.read_text(encoding="utf-8"))


def leaves(t):
    if not t:
        return []
    return [t] if "leaf" in t else [x for a in t["args"] for x in leaves(a)]


def planned(prog):
    """Courses of every planned (not elective) group of the degree and of its concentrations."""
    groups = prog["groups"] + [g for c in prog.get("concentrations", []) for g in c["groups"]]
    return {c for g in groups if g["kind"] != "note" and not g.get("elective") for o in g["options"] for c in o}


def test_the_form_of_a_major_leaf():
    other = lambda text: {"leaf": "OTHER", "text": text}
    assert required_major(other("Philosophy major")) == "Philosophy"
    assert required_major(other("Physics majors")) == "Physics"
    assert required_major(other("Mechanical Engineering major")) == "Mechanical Engineering"
    for text in ["English major or minor", "one of the following majors: CPE", "engineering major",
                 "Child Development major only", "Design major Photography", "CSC"]:
        assert required_major(other(text)) is None, text
    assert required_major({"leaf": "GE", "text": "Philosophy major"}) is None


def test_phil_3323_needs_junior_standing_outside_philosophy(graph):
    tree = next(n for n in graph["nodes"] if n["id"] == "PHIL 3323")["tree"]
    assert any(required_major(l) == "Philosophy" for l in leaves(tree))
    cs = for_major(tree, "Computer Science")
    assert not any(required_major(l) for l in leaves(cs))
    assert {"leaf": "STANDING", "level": "junior", "text": "Junior standing"} in leaves(cs)
    assert for_major(tree, "Philosophy") == tree


def test_a_course_only_for_another_major_is_never_met(graph):
    tree = next(n for n in graph["nodes"] if n["id"] == "ME 1125")["tree"]     # "Mechanical Engineering major"
    assert for_major(tree, "Mechanical Engineering") == tree
    assert for_major(tree, "Computer Science")["level"] == "graduate"


def test_the_simulation_applies_the_rule(graph, programs):
    cur = S.Curriculum(graph, programs["CS"], S.transition_only(graph))
    t = cur.tree("PHIL 3323")
    assert not S.State(cur, set(), S.LEVELS.index("sophomore")).satisfied(t)
    assert S.State(cur, set(), S.LEVELS.index("junior")).satisfied(t)
    assert S.State(cur, set(), 0).finish("PHIL 3323") >= 3          # a freshman is a junior after 4 full terms
    phys = S.Curriculum(graph, programs["PHYS"], S.transition_only(graph))
    assert phys.tree("PHYS 3320") == next(n for n in graph["nodes"] if n["id"] == "PHYS 3320")["tree"]


def test_three_planned_courses_become_stricter_and_none_closes(graph, programs):
    """PHIL 3323 (CS, SE, CPE) and MATH 3051 / MATH 3111 (options of the CS Privacy and Security and CPE Security
    concentrations) need junior standing; no planned
    course of a major is open only to another major."""
    by = {n["id"]: n for n in graph["nodes"]}
    stricter = {}
    for m, prog in programs.items():
        for c in planned(prog):
            t = (by.get(c) or {}).get("tree")
            if not any(required_major(l) for l in leaves(t)):
                continue
            new = for_major(t, prog["name"])
            assert new.get("level") != "graduate" or t.get("level") == "graduate", (m, c)
            if new != t:
                stricter.setdefault(c, set()).add(m)
    assert stricter == {"PHIL 3323": {"CS", "SE", "CPE"}, "MATH 3051": {"CS", "CPE"}, "MATH 3111": {"CS", "CPE"}}


def test_the_planner_resolves_every_tree_as_the_analyses_do(graph, programs):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/web_planner_check.mjs"], capture_output=True, text=True, check=True)
    out = json.loads(run.stdout)["major_rule"]
    by = {n["id"]: n for n in graph["nodes"]}
    for m, prog in programs.items():
        assert out[m]["name"] == prog["name"]
        expect = {c: for_major(n["tree"], prog["name"]) for c, n in by.items()
                  if n.get("tree") and any(required_major(l) for l in leaves(n["tree"]))}
        assert len(expect) > 200
        assert out[m]["trees"] == expect, m
