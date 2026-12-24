"""Tests for the cohort simulator and the structural features."""
import hashlib
import json
import random
from pathlib import Path

from prereq.analysis import simulate
from prereq.analysis.simulate import Curriculum, auc, critical_set, default_opts, simulate_student


def C(code):
    return {"leaf": "COURSE", "code": code}


def node(code, tree=None, term="F, SP", units="(4 units)"):
    return {"id": code, "kind": "catalog", "tree": tree, "term": term, "units": units, "title": code}


GRAPH = {
    "nodes": [node("A 1000"), node("B 2000", C("A 1000")), node("C 3000", C("B 2000"), term="SP"),
              node("D 1000")],
    "edges": [{"source": "A 1000", "target": "B 2000", "type": "prereq"},
              {"source": "B 2000", "target": "C 3000", "type": "prereq"}],
}
PROGRAM = {"name": "Toy", "groups": [
    {"kind": "required", "units": [4, 4], "label": "C", "options": [["C 3000"]]},
    {"kind": "required", "units": [4, 4], "label": "D", "options": [["D 1000"]]},
]}


def run(base_pass, cap=16, seed=1):
    cur = Curriculum(GRAPH, PROGRAM, set())
    opts = default_opts(base_pass=base_pass, ability_sd=0, cap=cap)
    return cur, simulate_student(cur, critical_set(cur), {}, random.Random(seed), opts, None, 0)


def test_everyone_passes_follows_chain_and_offerings():
    _, r = run(0.999999)
    # A (fall) -> B (spring) -> C is spring-only, so it waits for the next spring: 4 semesters.
    assert r["terms"] == 4
    seasons = [row["season"] for row in r["rows"]]
    assert seasons[:4] == ["F", "SP", "F", "SP"]


def test_unit_cap_is_respected():
    _, r = run(0.999999, cap=4)
    assert all(row["taken"] <= 1 for row in r["rows"])


def test_failures_only_delay():
    _, best = run(0.999999)
    for seed in range(20):
        _, r = run(0.6, seed=seed)
        assert r["terms"] is None or r["terms"] >= best["terms"]


def test_features_and_critical_set():
    cur, r = run(0.999999)
    assert critical_set(cur) >= {"A 1000", "B 2000", "C 3000"}
    first = r["rows"][0]
    assert first["critical_done_frac"] == 0.0 and first["blocked_downstream"] == 0
    assert cur.dom_depth["C 3000"] == 2          # dominated by A and B


def test_auc():
    assert auc([3, 2, 1, 0], [1, 1, 0, 0]) == 1.0
    assert auc([0, 1, 2, 3], [1, 1, 0, 0]) == 0.0
    assert auc([1, 1], [1, 0]) == 0.5


def test_options_taken_was_made_by_the_current_simulator():
    """options_taken.json records the simulator that made its counts; a change to simulate.py must regenerate it."""
    stored = json.loads(Path("data/processed/options_taken.json").read_text(encoding="utf-8"))["simulator_sha256"]
    assert stored == hashlib.sha256(Path(simulate.__file__).read_bytes()).hexdigest()[:12], \
        "rerun: python -m prereq.analysis.options_taken 1000"


def test_a_set_changes_only_after_a_failure():
    """STAT-g13 needs 3 of List A (fix b). A student's set changes only when the degree with the new set finishes a
    term earlier (choice.sticky_set, State.degree_finish); with everyone passing it never does, and in the cohort
    (the first 300 students of the committed run: same seed) every change follows a failed course."""
    graph = simulate.load_graph(simulate.GRAPH)
    programs = json.loads(simulate.PROGRAMS.read_text(encoding="utf-8"))
    rates = json.loads(simulate.PASS_RATES.read_text(encoding="utf-8")) if simulate.PASS_RATES.exists() else {}
    opts = default_opts(cohort=1000)
    cur = Curriculum(graph, programs["STAT"], simulate.transition_only(graph))
    crit = critical_set(cur)
    det = simulate_student(cur, crit, {}, random.Random(0), {**opts, "base_pass": 0.999999, "ability_sd": 0}, None, -1)
    assert det["switches"] == {}
    rng = random.Random(f"{opts['seed']}-STAT-{opts['base_pass']}")
    changes = 0
    for i in range(300):
        states = []
        simulate_student(cur, crit, rates, rng, opts, None, i, states)
        for k in range(1, len(states)):
            a, b = states[k - 1]["prev"].get("STAT-g13"), states[k]["prev"].get("STAT-g13")
            if a is not None and a != b:
                changes += 1
                assert any(c not in states[j + 1]["done"] for j in range(k) for c in states[j]["taken"]), (i, k)
    assert changes > 0                                  # the case is exercised
