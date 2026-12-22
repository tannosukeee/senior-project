"""Electives like your courses (prereq.analysis.elective_suggest and the planner's likeProfile / likeSuggestions)."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from prereq.analysis import elective_suggest as E
from prereq.analysis.embed_mapping import CODE

ROOT = Path(__file__).resolve().parents[1]


def web_data():
    text = (ROOT / E.OUT_WEB).read_text(encoding="utf-8")
    return json.loads(text.split("window.ELECTIVE_SIMILARITY = ", 1)[1].rstrip().rstrip(";"))


@pytest.fixture(scope="module")
def fresh():
    import os
    old = os.getcwd()
    os.chdir(ROOT)
    try:
        return E.build()
    finally:
        os.chdir(old)


# ---------------------------------------------------------------- inputs and outputs

def test_settings_come_from_embed_mapping():
    """The TF-IDF settings are embed_mapping's validation choice, read from its file (not copied)."""
    stored = json.loads((ROOT / "data/processed/embed_mapping.json").read_text(encoding="utf-8"))
    import os
    old = os.getcwd()
    os.chdir(ROOT)
    try:
        assert E.settings() == stored["validation"]["choices"]["tfidf"]
    finally:
        os.chdir(old)
    assert "TfidfVectorizer(analyzer=cfg" in (ROOT / "src/prereq/analysis/elective_suggest.py").read_text(encoding="utf-8")


def test_outputs_match_a_fresh_run(fresh):
    res, web = fresh
    assert (ROOT / E.OUT).read_text(encoding="utf-8") == E.dump(res), "rerun prereq.analysis.elective_suggest"
    assert (ROOT / E.OUT_WEB).read_text(encoding="utf-8") == web
    assert (ROOT / E.DOC).read_text(encoding="utf-8") == E.report(res)


def test_cleaned_texts_have_no_course_code(fresh):
    res, _ = fresh
    assert res["meta"]["codes_left_in_texts"] == 0 and res["meta"]["texts"] > 2000
    assert not CODE.search("Data structures and algorithms. Lists, trees and graphs.")


def test_table_shape_ids_and_range():
    d = web_data()
    assert set(d) == {"electives", "courses", "sim1000", "pool", "core", "required"}
    assert d["electives"] == sorted(set(d["electives"])) and d["courses"] == sorted(set(d["courses"]))
    assert len(d["sim1000"]) == len(d["electives"]) and all(len(r) == len(d["courses"]) for r in d["sim1000"])
    assert all(isinstance(v, int) and 0 <= v <= 1000 for r in d["sim1000"] for v in r)
    col = {c: j for j, c in enumerate(d["courses"])}
    assert all(d["sim1000"][i][col[e]] == 0 for i, e in enumerate(d["electives"]))   # a course is not its own match
    assert set(d["pool"]) == set(d["core"]) == set(d["required"]) == set(E.MAJORS)
    for m in E.MAJORS:
        assert set(d["pool"][m]) <= set(d["electives"]) and set(d["core"][m]) <= set(d["courses"])
        for req in d["required"][m].values():
            assert set(req) <= set(d["pool"][m]) and not set(req) & set(d["core"][m])
    assert set(d["required"]["CS"]) == {"artificial-intelligence-and-machine-learning", "data-engineering",
                                        "game-development", "graphics", "privacy-and-security"}


def test_the_planner_runs_the_validation_choice(fresh):
    """Protocol: the variant is chosen on validation and test is only reported. The planner's rule must be that
    choice; the report gives its test difference to the mean with the interval."""
    res, _ = fresh
    ev = res["evaluation"]
    assert ev["chosen"] == max(E.VARIANTS, key=lambda v: (ev["validation"][v]["mrr"], -E.VARIANTS.index(v)))
    assert ev["planner_rule"] == E.PLANNER_RULE == ev["chosen"] == "interest/max"
    assert ev["instances"]["per_major"] == {"CS": 10, "SE": 0, "CPE": 58, "EE": 0, "ME": 37, "MATH": 0, "STAT": 0,
                                            "PHYS": 0}
    assert ev["instances"]["validation"] + ev["instances"]["test"] == 105
    rounded, full = ev["export"]["table"]["validation"], ev["validation"]["interest/max"]    # thousandths: ties only
    assert rounded["n"] == full["n"] and all(abs(rounded[k] - full[k]) <= 0.005 for k in E.METRICS)
    t = ev["test"]["all"]
    assert t["interest/max"]["mrr"] > t["random"]["mrr"] and t["interest/max"]["mrr"] > t["popular"]["mrr"]
    assert ev["test_diff_mrr"]["interest/max - random"][0] > 0
    lo, hi = ev["test_diff_mrr"]["interest/max - interest/mean"]
    assert lo < 0 < hi                                                       # mean and max: within noise
    assert f"`interest/max` - `interest/mean` has the 95% interval [{lo:.3f}, {hi:.3f}]: within noise" in E.report(res)


# ---------------------------------------------------------------- the rule

TAB = {"electives": ["E1", "E2", "E3", "E4"], "courses": ["C1", "E1", "E2", "E3", "E4", "R1", "X1"],
       "sim1000": [[900, 0, 0, 0, 0, 100, 300],     # E1
                   [100, 0, 0, 0, 0, 800, 300],     # E2
                   [0, 0, 0, 0, 0, 0, 0],           # E3: like nothing
                   [500, 0, 0, 0, 0, 500, 300]],    # E4
       "pool": {"CS": ["E1", "E2", "E3", "E4"]}, "core": {"CS": ["C1"]}, "required": {"CS": {"k": ["R1"]}}}


def test_profile_drops_the_core_and_adds_the_concentration():
    assert E.profile_of(TAB, "CS", None, ["C1", "X1", "ZZ 9"]) == {"profile": ["X1"], "unknown": ["ZZ 9"]}
    assert E.profile_of(TAB, "CS", "k", ["C1"]) == {"profile": ["R1"], "unknown": []}
    assert E.profile_of(TAB, "CS", "k", ["X1", "R1"])["profile"] == ["R1", "X1"]
    assert E.profile_of(TAB, "CS", None, ["C1"]) == {"profile": [], "unknown": []}


def test_suggest_ranks_by_max_and_names_the_closest():
    s = E.suggest(TAB, ["R1", "X1"], TAB["pool"]["CS"], {"C1"})
    assert [x["code"] for x in s] == ["E2", "E4", "E1"]                     # highest 800, 500, 300; E3 scores 0
    assert s[0]["score"] == 0.8 and s[0]["best"] == 800 and s[0]["similar"] == ["R1", "X1"]
    assert s[2]["similar"] == ["X1", "R1"]                                   # 300 before 100
    assert E.suggest(TAB, [], TAB["pool"]["CS"], set()) == []                # empty profile: nothing
    assert E.suggest(TAB, ["ZZ 9"], TAB["pool"]["CS"], set()) == []          # not in the table: nothing
    assert [x["code"] for x in E.suggest(TAB, ["R1"], TAB["pool"]["CS"], {"E2"})] == ["E4", "E1"]
    assert len(E.suggest(TAB, ["R1", "X1"], TAB["pool"]["CS"], set(), top=1)) == 1


def test_suggest_ties_by_code():
    tab = dict(TAB, sim1000=[[0, 0, 0, 0, 0, 500, 0]] * 4)
    assert [x["code"] for x in E.suggest(tab, ["R1"], ["E4", "E2", "E1", "E3"], set())] == ["E1", "E2", "E3", "E4"]


# ---------------------------------------------------------------- Python and the planner agree

def node(cases):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/elective_suggest_check.mjs", json.dumps(cases)], cwd=ROOT,
                         capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def agreement_cases(d):
    rng = random.Random(E.SEED)
    cases = [{"major": m, "conc": k, "courses": []} for m in E.MAJORS for k in d["required"][m]]
    cases += [{"major": "CS", "conc": "artificial-intelligence-and-machine-learning", "courses": ["CSC 1001"]},
              {"major": "CS", "conc": None, "courses": ["DATA 3301"]},
              {"major": "CS", "conc": None, "courses": list(d["core"]["CS"][:4])},        # core only: empty
              {"major": "CS", "conc": None, "courses": ["DATA 3301", "ZZZ 9999"]}]        # one not in the table
    cpe = [c for c in d["pool"]["CPE"] if c not in d["core"]["CPE"]]
    cases.append({"major": "CPE", "conc": None, "courses": cpe[:3]})                     # three electives
    for m in E.MAJORS:
        for _ in range(3):
            pool = d["pool"][m]
            cases.append({"major": m, "conc": None, "courses": rng.sample(pool, min(3, len(pool)))})
    return cases


def test_python_and_planner_agree():
    d = web_data()
    cases = agreement_cases(d)
    out = node(cases)
    assert len(out) == len(cases)
    nonempty = 0
    for c, js in zip(cases, out):
        p = E.profile_of(d, c["major"], c["conc"], c["courses"])
        py = E.suggest(d, p["profile"], d["pool"][c["major"]], set(c["courses"]) | set(d["core"][c["major"]]))
        assert js["profile"] == p["profile"] and js["unknown"] == p["unknown"], c
        assert js["suggestions"] == py, c
        nonempty += bool(py)
    assert nonempty > 20
    by = {json.dumps(c, sort_keys=True): js for c, js in zip(cases, out)}
    empty = by[json.dumps({"major": "CS", "conc": None, "courses": list(d["core"]["CS"][:4])}, sort_keys=True)]
    assert empty == {"profile": [], "unknown": [], "suggestions": []}
    unknown = by[json.dumps({"major": "CS", "conc": None, "courses": ["DATA 3301", "ZZZ 9999"]}, sort_keys=True)]
    assert unknown["unknown"] == ["ZZZ 9999"] and unknown["profile"] == ["DATA 3301"]
    aiml = by[json.dumps({"major": "CS", "conc": "artificial-intelligence-and-machine-learning", "courses": []},
                         sort_keys=True)]
    # A regression pin (the module's report shows the same list): CS AI & ML with nothing listed beyond the core.
    assert [x["code"] for x in aiml["suggestions"]] == ["DATA 4401", "DATA 4720", "CSC 4620", "CSC 5666", "DATA 3302"]


def test_the_table_is_not_in_the_page_script_tags():
    html = (ROOT / "web/index.html").read_text(encoding="utf-8")
    assert '<script src="elective_similarity_data.js">' not in html
    assert 'tag.src = "elective_similarity_data.js"' in html
