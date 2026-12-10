"""Tests for permutation importance and the advising sentences."""
import json
from pathlib import Path

import numpy as np
import pytest

from prereq.analysis.explain import (RISK_COLS, Student, advise, permutation_drop, phrase_float, phrase_unlocks,
                                     sentence)


def test_permutation_drop_finds_the_feature_that_matters():
    rng = np.random.default_rng(0)
    A = rng.normal(size=(400, 2))
    y = A[:, 0] * 3                                     # only column 0 matters
    score = lambda B, t: -np.mean(np.abs(t - B[:, 0] * 3))
    d = permutation_drop(score, A, y, {"x0": [0], "x1": [1], "both": [0, 1]}, rng, repeats=5)
    assert np.mean(d["x0"]) > 1.0
    assert np.mean(d["x1"]) == 0.0
    assert np.mean(d["both"]) > 1.0


def test_sentences():
    assert phrase_float(0) == "zero float"
    assert phrase_float(1) == "can wait one term"
    assert phrase_float(3) == "can wait three terms"
    assert phrase_unlocks(6) == "unlocks six downstream courses"
    assert phrase_unlocks(1) == "unlocks one downstream course"
    s = sentence("CSC 3100", 0, 6, 0.12, 0.41)
    assert s == ("Take CSC 3100 next term: zero float, unlocks six downstream courses. "
                 "Putting it off raises the predicted chance of finishing late from 12% to 41%.")
    assert "does not change" in sentence("CSC 3001", 2, 0, 0.12, 0.12)


class FloatRisk:
    """Stand-in for the risk model: less remaining float means more risk."""
    def predict_proba(self, X):
        f = X[:, RISK_COLS.index("remaining_float")]
        p = 1 / (1 + np.exp(f))
        return np.column_stack([1 - p, p])


@pytest.mark.skipif(not Path("data/processed/graph.json").exists(), reason="needs the built graph")
def test_advise_on_the_cs_sample_student():
    from prereq.analysis.q2s import transition_only
    from prereq.analysis.simulate import Curriculum, critical_set
    graph = json.loads(Path("data/processed/graph.json").read_text(encoding="utf-8"))
    programs = json.loads(Path("data/processed/programs.json").read_text(encoding="utf-8"))
    cur = Curriculum(graph, programs["CS"], transition_only(graph))
    crit = critical_set(cur)
    st = Student(["CSC 1001", "CSC 1001L", "CSC 2001", "CSC 2001L", "MATH 1261", "MATH 1262"], 1, 2, units=30)
    a = advise(FloatRisk(), cur, crit, st, "SP")
    assert a["items"] and a["load_units"] <= 16
    for i in a["items"]:
        assert i["course"] not in st.done
        assert i["sentence"].startswith(f"Take {i['course']} next term: ")
        assert i["risk_skip"] >= i["risk_take"] - 1e-9     # putting a course off never helps here
    deltas = [i["risk_skip"] - i["risk_take"] for i in a["items"]]
    assert deltas == sorted(deltas, reverse=True)       # most urgent first


# ---------------- explain's term fill is the simulator's (corequisites and "Concurrent:" bundles)

def _setup(key):
    from prereq.analysis.choice import load_graph
    from prereq.analysis.q2s import transition_only
    from prereq.analysis.simulate import GRAPH, PROGRAMS, Curriculum, critical_set
    graph = load_graph(GRAPH)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    cur = Curriculum(graph, programs[key], transition_only(graph))
    return cur, critical_set(cur)


@pytest.mark.parametrize("key", ["CS", "CPE", "EE", "ME"])
def test_fill_takes_what_the_simulator_takes(key):
    """Replay simulated students (fixed seed, 40 per major) and, for each term's state, rebuild the simulator's
    State: explain's ready_courses + fill must take exactly the courses simulate_student took. The old fill (no
    corequisites, no bundles) differed in 1075 of 2775 such terms (CS, CPE, EE, ME, PHYS; Dec 8)."""
    import random
    from prereq.analysis import explain as EX
    from prereq.analysis import simulate as SIM
    cur, crit = _setup(key)
    opts = SIM.default_opts(cohort=40)
    rng = random.Random(f"{opts['seed']}-{key}-{opts['base_pass']}")
    n = 0
    for i in range(opts["cohort"]):
        states = []
        SIM.simulate_student(cur, crit, {}, rng, opts, None, i, states)
        for t in states:
            if "taken" not in t:
                continue
            s = SIM.State(cur, t["done"], t["level"], t["season"], opts["summers"], t["earned"], t["prev"], t["failed_open"])
            plan = s.plan()
            _, fl = s.floats(plan)
            ready = EX.ready_courses(cur, s, plan, fl, t["season"])
            assert EX.fill(cur, s, plan, ready, t["done"] | t["failed_open"], opts["cap"])[0] == t["taken"], (key, i, t["season"])
            n += 1
    assert n > 200


def test_no_advised_load_misses_a_corequisite_or_concurrent_partner():
    """Every advised load in explain.json is what fill gives for its scenario, and each of its courses has its
    corequisites and one course of its own "Concurrent:" clause done, attempted or in the same load."""
    from prereq.analysis import explain as EX
    from prereq.analysis.simulate import State
    advice = json.loads(Path("data/processed/explain.json").read_text(encoding="utf-8"))["advice"]
    checked = 0
    for key, cases in advice.items():
        cur, crit = _setup(key)
        own = {}
        for src, dst in cur.partner:
            own.setdefault(src, set()).add(dst)
        by_label = {label: (st, season) for label, st, season, _ in EX.scenarios(cur, crit, key)}
        for a in cases:
            st, season = by_label[a["student"]]
            _, s, plan, _, fl = EX.features(cur, crit, st, season)
            load, units = EX.fill(cur, s, plan, EX.ready_courses(cur, s, plan, fl, season), st.done | st.failed_open)
            assert sorted(i["course"] for i in a["items"]) == sorted(load) and a["load_units"] == units, (key, a["student"])
            have = st.done | st.failed_open | set(load)
            check = State(cur, st.done, st.level, season, False, 0)
            for c in load:
                assert not own.get(c) or own[c] & have, (key, a["student"], c, "concurrent")
                t = cur.coreq(c)
                assert not t or check.satisfied(t, have), (key, a["student"], c, "corequisite")
                checked += 1
    assert checked > 50
