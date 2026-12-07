"""Quarter to semester mapping by description similarity (prereq.analysis.embed_mapping)."""
import json
from pathlib import Path

import numpy as np
import pytest

from prereq.analysis import embed_mapping as E
from prereq.graph.quarter import build_mapping

OUT = Path("data/processed/embed_mapping.json")


@pytest.fixture(scope="module")
def res():
    return json.loads(OUT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def data():
    return E.load_data()


def test_no_processed_text_contains_a_course_code_or_formerly(res, data):
    """Both the texts in the output and the texts load_data gives the methods."""
    for texts in (res["texts"], {"quarter": data["quarter"], "semester": data["semester"]}):
        bad = [(side, code, field) for side in ("quarter", "semester") for code, t in texts[side].items()
               for field in ("title", "description") if E.LEAK.search(t[field])]
        assert bad == []
        assert len(texts["quarter"]) == 217 and len(texts["semester"]) == 2084


def test_clean_removes_each_form_of_leak():
    c = E.clean
    assert c("Covers sorting. Formerly CPE/CSC 101.") == "Covers sorting."
    assert c("Covers sorting. Replaced STAT 331.") == "Covers sorting."
    assert c("Covers sorting. 1 lecture. Crosslisted as CPE/ CSC 1000 .") == "Covers sorting. 1 lecture."
    assert c("Proofs. Credit not available for students who have taken CSC/CPE 108. 3 lectures.") == "Proofs. 3 lectures."
    assert c("Proofs. Not open to students with credit in MATH 141, 142, and 143. 4 lectures.") == "Proofs. 4 lectures."
    assert c("Prerequisite: CSC 357. Concurrent: CSC 2001L. Graphs.") == "Graphs."
    assert c("Follows CSC 357 or CPE/CSC 2050 and DATA 301.") == "Follows or and."
    assert c("Calculus (MATH 1261) and limits.") == "Calculus and limits."
    assert c("Topics in the 2019 catalog.") == "Topics in the 2019 catalog."      # a year is not a code
    assert not E.LEAK.search(c("See MATH 141, 142, 143 and STAT 3210L."))


def test_a_semester_code_in_a_note_is_not_read_as_a_quarter_code():
    row = {"code": "MATH 1261", "description": "Limits. Formerly offered as part of the MATH 141, 142, 143 series, "
                                              "students may not earn credit for both MATH 141 and MATH 1261 ."}
    assert build_mapping([row]) == {"MATH 141": ["MATH 1261"], "MATH 142": ["MATH 1261"], "MATH 143": ["MATH 1261"]}


def test_ground_truth_and_split(res, data):
    c = res["counts"]
    assert (c["formerly"], c["official"], c["candidates"]) == (166, 65, 2084)
    val, test = res["split"]["validation"], res["split"]["test"]
    assert [val, test] == list(E.split(data["formerly"], data["official"]))      # seeded: the same every run
    assert not set(val) & set(test)
    assert set(val) | set(test) == set(data["formerly"]) | set(data["official"])
    for subject in ("CSC", "MATH"):                                               # stratified: halves within one
        nv = sum(q.startswith(subject) and q in data["formerly"] for q in val)
        nt = sum(q.startswith(subject) and q in data["formerly"] for q in test)
        assert abs(nv - nt) <= 1
    # every target is a candidate, cross-listed twins merged under the graph's id
    assert all(t in data["semester"] for v in data["formerly"].values() for t in v)
    assert data["formerly"]["CSC 357"] == ["CSC 2050"]


def test_choices_are_the_best_validation_score_first_in_grid_order(res):
    v = res["validation"]
    grid = v["grid"]["tfidf"]
    best = max(g["val_mrr"] for g in grid)
    first = next(g for g in grid if g["val_mrr"] == best)
    assert {k: first[k] for k in v["choices"]["tfidf"]} == v["choices"]["tfidf"]
    emb = v["grid"]["embedding"]
    assert v["choices"]["embedding"]["field"] == next(g["field"] for g in emb if g["val_mrr"] == max(
        x["val_mrr"] for x in emb))
    assert len(grid) == len(E.TFIDF_GRID) == 60


def test_probabilities_follow_inverse_distance():
    p = E.probabilities([0.9, 0.8, 0.6, 0.5, 0.5])
    w = np.array([1 / 0.1, 1 / 0.2, 1 / 0.4, 1 / 0.5, 1 / 0.5])
    assert np.allclose(p, w / w.sum()) and abs(sum(p) - 1) < 1e-12
    q = E.probabilities([1.0, 0.0, 0.0, 0.0, 0.0])                                # d floored at 1e-6
    assert q[0] == pytest.approx(1e6 / (1e6 + 4))


def test_every_metric_follows_from_the_stored_rankings(res):
    for truth in ("formerly", "official"):
        n = res["counts"]["test_formerly" if truth == "formerly" else "test_official"]
        for pool in E.POOLS:
            for m in E.METHODS:
                x = res["results"][truth][pool][m]
                rows = x["courses"]
                assert len(rows) == n
                for r in rows.values():
                    assert r["prob"] == pytest.approx(E.prob_correct(r["top"], r["targets"]))
                    hit = [k + 1 for k, t in enumerate(r["top"]) if t["code"] in r["targets"]]
                    assert (r["rank"] if r["rank"] and r["rank"] <= E.TOP else None) == (min(hit) if hit else None)
                v = E.per_course(rows)
                for k in E.METRICS:
                    assert x[k]["value"] == pytest.approx(v[k].mean(), abs=5e-5)
                    assert x[k]["ci"][0] <= x[k]["value"] <= x[k]["ci"][1]
                misses = res["misses"][pool][m] if truth == "formerly" else None
                if misses is not None:
                    assert len(misses) == sum(r["rank"] != 1 for r in rows.values())
                    assert sum(res["miss_groups"][pool][m].values()) == len(misses)


def test_same_subject_pool_only_holds_that_subject(res, data):
    for m in E.METHODS:
        for q, r in res["results"]["formerly"]["same"][m]["courses"].items():
            assert all(q.split()[0] in data["semester"][t["code"]]["subjects"] for t in r["top"])


def test_the_report_is_generated_from_the_json(res):
    assert E.DOC.read_text(encoding="utf-8") == E.write_md(res)


def test_the_model_and_its_revision_are_pinned(res):
    assert res["options"]["model"] == "sentence-transformers/all-MiniLM-L6-v2"
    assert res["options"]["revision"] == "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
    req = Path("requirements.txt").read_text().split()
    assert "sentence-transformers==6.3.0" in req and "scikit-learn==1.9.1" in req
    assert all("==" in line for line in req)
