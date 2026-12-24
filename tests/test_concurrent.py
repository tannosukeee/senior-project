""""Concurrent:" clauses: courses joined by a "concurrent" edge, both on the plan, go in one term, in the planner
(web/index.html bundles) and the simulation (choice.bundles, used by simulate_student through State.with_coreqs).

CSC 2001 "Concurrent: CSC 2001L."; EE 4461 "Concurrent: EE 4463 or EE 4465.", each of which is "Concurrent: EE 4461."
A failed course is retaken alone, as in the planner."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from prereq.analysis import simulate as S
from prereq.analysis.choice import bundles, concurrent_partner, load_graph

GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")


@pytest.fixture(scope="module")
def graph():
    return load_graph(GRAPH)


@pytest.fixture(scope="module")
def programs():
    return json.loads(PROGRAMS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def web():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/web_planner_check.mjs"], capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def partition(bs):
    return sorted(sorted(b) for b in bs)


def test_bundles_are_connected_sets(graph):
    partner = concurrent_partner(graph)
    assert ("CSC 2001", "CSC 2001L") in partner
    assert partition(bundles(["CSC 2001L", "MATH 1261", "CSC 2001"], partner)) == [["CSC 2001", "CSC 2001L"], ["MATH 1261"]]
    # One bundle whatever the order: the old pair rule left EE 4463 alone when EE 4465 was also planned.
    for plan in (["EE 4461", "EE 4463", "EE 4465"], ["EE 4465", "EE 4463", "EE 4461"]):
        assert partition(bundles(plan, partner)) == [["EE 4461", "EE 4463", "EE 4465"]]
    assert partition(bundles(["EE 4463", "EE 4465"], partner)) == [["EE 4463"], ["EE 4465"]]   # no edge between them


def test_the_planner_and_the_simulation_bundle_alike(graph, web):
    partner = concurrent_partner(graph)
    assert len(web["bundles"]) == 8 + 5 + 6 + 4 + 2          # 8 majors; CS, CPE, ME and EE concentrations
    for key, v in web["bundles"].items():
        assert partition(v["bundles"]) == partition(bundles(sorted(v["schedule"]), partner)), key
    assert partition(web["bundles_ee"]) == [["EE 4461", "EE 4463", "EE 4465"], ["MATH 1261"]]


def test_no_simulated_term_splits_a_concurrent_bundle(graph, programs):
    """The first attempts of a bundle's courses fall in one term, for every simulated student of every major."""
    opts = {"seed": 2026, "base_pass": S.BASE_PASS, "ability_sd": S.ABILITY_SD, "cap": S.UNIT_CAP,
            "summers": False, "cohort": 0}
    checked = 0
    for m, prog in programs.items():
        cur = S.Curriculum(graph, prog, S.transition_only(graph))
        rng = random.Random(f"concurrent-{m}")
        for sid in range(30):
            states = []
            S.simulate_student(cur, set(), {}, rng, opts, None, sid, states)
            first = {}
            for k, st in enumerate(states):
                for c in st["taken"]:
                    first.setdefault(c, k)
            for a, b in cur.partner:
                if a in first and b in first:
                    checked += 1
                    assert first[a] == first[b], (m, sid, a, b)
    assert checked > 1000
