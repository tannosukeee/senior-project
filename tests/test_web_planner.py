"""web/index.html's planner, run in Node by tests/web_planner_check.mjs: the sticky option rule, the elective
flag and the rule that a course counts for one requirement group only."""
import json
import shutil
import subprocess

import pytest


@pytest.fixture(scope="module")
def out():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/web_planner_check.mjs"], capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


@pytest.mark.parametrize("major", ["STAT", "CS"])
def test_advice_does_not_change_from_term_to_term(out, major):
    terms = out["replan"][major]
    assert len(terms) >= 4
    for group in terms[0]["choices"]:
        seen = {t["choices"][group] for t in terms if group in t["choices"]}
        assert len(seen) == 1, (group, [t["choices"].get(group) for t in terms])


def test_without_the_stored_choice_the_advice_would_flip(out):
    """The case the sticky rule exists for: the plain rule changes its answer as the seasons turn."""
    assert len({t["plain"]["STAT-g13"] for t in out["replan"]["STAT"]}) > 1
    assert len({t["plain"]["CS-g23"] for t in out["replan"]["CS"]}) > 1
    assert out["replan"]["STAT"][0]["choices"]["STAT-g13"] == "STAT 4790"


def test_sticky_rule_cases(out):
    c = out["cases"]
    assert c["cs_rule"] == "CSC 4460"
    assert c["cs_tie_keeps_previous"] == "CSC 4461"                  # same finish term: keep the old choice
    assert c["cs_later_previous_switches"] == "CSC 4460"             # the rule's pick finishes a term earlier
    assert c["cs_started_wins"] == "CSC 4160+CSC 4161"               # a course of the pair is done


def test_web_reads_the_elective_flag(out):
    assert all(web == flag for web, flag in out["cases"]["elective_flag"].values())


def test_a_course_counts_for_one_group(out):
    c = out["cases"]
    assert c["stat_g14_elective"] and c["stat_g8"] == "STAT 3800"
    assert "STAT 3800" not in c["stat_g14_usable_new"]               # planned for STAT-g8
    assert c["stat_g8_done"] and "STAT 3800" not in c["stat_g14_usable_with_3800"]
    assert c["stat_g14_units_done"] is False
