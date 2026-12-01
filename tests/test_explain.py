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
