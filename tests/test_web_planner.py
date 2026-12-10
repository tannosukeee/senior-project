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
    assert c["cs_one_term_later_keeps"] == "CSC 4160+CSC 4161"    # the rule's pick finishes only a term earlier
    assert c["cs_started_wins"] == "CSC 4160+CSC 4161"               # a course of the pair is done


def test_web_reads_the_elective_flag(out):
    assert all(web == flag for web, flag in out["cases"]["elective_flag"].values())


def test_a_course_counts_for_one_group(out):
    c = out["cases"]
    assert c["stat_g14_elective"] and c["stat_g8"] == "STAT 3800"
    assert "STAT 3800" not in c["stat_g14_usable_new"]               # planned for STAT-g8
    assert c["stat_g8_done"] and "STAT 3800" not in c["stat_g14_usable_with_3800"]
    assert c["stat_g14_units_done"] is False


def test_switch_threshold_two_terms(out):
    c = out["cases"]
    assert c["switch_terms"] == 2
    rows = c["stat_threshold"]
    for r in rows:
        switch = r["pick_finish"] <= r["previous_finish"] - 2
        assert r["result"] == (r["pick"] if switch else r["previous"]), r
    gaps = {r["previous_finish"] - r["pick_finish"] for r in rows}
    assert 1 in gaps and any(g >= 2 for g in gaps)           # both sides of the threshold are exercised


def test_consent_only_course_needs_senior_standing_in_the_planner(out):
    t = out["cases"]["ee_4465_tree"]
    assert t["op"] == "AND" and t["args"][0]["leaf"] == "CONSENT"
    assert t["args"][1] == {"leaf": "STANDING", "level": "senior", "text": t["args"][1]["text"]}
    assert out["cases"]["ee_choices"]["EE-g15"] == "EE 4464"
    assert not out["cases"]["ee_plan"]["unscheduled"]


def test_bridge_definition_matches_transition_only(out):
    from prereq.analysis.choice import load_graph
    from prereq.analysis.q2s import transition_only
    assert out["bridge"]["set"] == sorted(transition_only(load_graph("data/processed/graph.json")))


def test_bridge_course_rule_in_the_planner(out):
    b = out["bridge"]
    assert b["new_choice"] == "MATH 1262" and not b["new_plan_has_1263"]      # not an option, never pulled in
    assert b["done_group"] and b["done_2263_status"] == "open"                # taken: credit as done
    assert not b["done_plan_has_1262"]


def test_planner_and_simulation_choose_the_same_options_for_a_freshman(out):
    from prereq.analysis import simulate as S
    graph = S.load_graph(S.GRAPH)
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    assert set(out["freshman"]) == set(programs)
    for m, p in programs.items():
        cur = S.Curriculum(graph, p, S.transition_only(graph))
        s = S.State(cur, set(), 0, "F")
        sim = {g["id"]: "+".join(s.chosen(g)) for g in cur.groups if g["kind"] == "choose"}
        assert out["freshman"][m] == sim, m


def test_planner_concentration_replaces_the_general_curriculum(out):
    """web/index.html: a concentration replaces the General Curriculum groups (same place, end of the list); the
    default, and an unknown key, is the General Curriculum, the groups every analysis uses."""
    programs = json.loads(open("data/processed/programs.json", encoding="utf-8").read())
    for m, v in out["concentrations"].items():
        prog = programs[m]
        assert v["default"]["concentration"] is None and v["unknown_key"] is None
        assert v["default"]["ids"] == [g["id"] for g in prog["groups"]]
        core = [g["id"] for g in prog["groups"] if g["source"] != "general curriculum"]
        assert set(v["each"]) == {c["key"] for c in prog["concentrations"]}
        for c in prog["concentrations"]:
            e = v["each"][c["key"]]
            assert e["concentration"] == c["key"] and e["degree"].endswith(f"{c['name']} concentration")
            assert e["ids"] == core + [g["id"] for g in c["groups"]]
            assert len(e["ids"]) == len(set(e["ids"]))
            assert len(e["planned"]) == len(set(e["planned"]))
    emb = out["concentrations"]["CPE"]["each"]["embedded-systems"]
    assert emb["names"]["CPE-embedded-systems-g0"] == ("MATH 1151 & MATH 2343 or MATH 2341 & any BIO, BOT, MCRO, MSCI, "
                                                       "CHEM, MATH, ASTR, GEOL, PHYS, or STAT course")


def test_either_or_branch_rule_matches_the_simulation(out):
    """usedCourses (web/index.html) and pick_branch (choice.py, through simulate.State.used): for a freshman in
    every major and concentration, the same courses from every scheduled course's prerequisite tree. With no
    branch on the plan: fewest extra units, then the earliest finish, then catalog order."""
    from prereq.analysis import simulate as S
    graph = S.load_graph(S.GRAPH)
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    excluded = S.transition_only(graph)
    for key, res in out["used"].items():
        m, _, conc = key.partition("/")
        p = programs[m]
        if conc:
            c = next(c for c in p["concentrations"] if c["key"] == conc)
            p = {**p, "groups": [g for g in p["groups"] if g["source"] != "general curriculum"] + c["groups"]}
        cur = S.Curriculum(graph, p, excluded)
        s = S.State(cur, set(), 0, "F")
        for code, used in res["used"].items():
            assert sorted(s.used(cur.tree(code), set())) == used, (key, code)
    aiml = out["used"]["CS/artificial-intelligence-and-machine-learning"]
    assert aiml["used"]["MATH 2621"] == ["MATH 1151", "MATH 2263"]
    assert "MATH 1264" not in aiml["schedule"] and "MATH 1265" not in aiml["schedule"]


def test_new_subject_courses_finish_in_the_same_term_in_the_planner_and_the_simulation(out):
    """BIO, BOT, COMS, MCRO, PHIL, PSY and WGQS courses in planned groups (scraped December 2026): for a freshman
    from Fall 2027 the planner's finish term equals the simulation's. WGQS 3350 needs junior standing: term 4
    (Fall 2029) at the earliest."""
    from prereq.analysis import simulate as S
    graph = S.load_graph(S.GRAPH)
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    for m, finish in out["new_subjects"].items():
        cur = S.Curriculum(graph, programs[m], S.transition_only(graph))
        s = S.State(cur, set(), 0, "F")
        assert finish and {c: s.finish(c) for c in finish} == finish, m
    assert out["new_subjects"]["CS"]["WGQS 3350"] == 4


def test_removing_a_course_clears_the_picks_adding_one_keeps_them(out):
    """resetPicks: a pick computed from a course the student has since removed came from wrong input."""
    p = out["picks"]
    assert p["before"]["rule"] and p["before"]["choice"] == {"CPE-g27": "CPE 4460+CPE 4461"}
    assert p["added"]["choice"] == p["before"]["choice"]
    assert {g: p["added"]["rule"].get(g) for g in p["before"]["rule"]} == p["before"]["rule"]   # sticky: kept
    assert p["removed"]["rule"] is None and p["removed"]["choice"] is None
    assert "MATH 1262" not in p["removed"]["courses"] and "PHYS 1141" in p["removed"]["courses"]
    assert p["after_refresh"]["rule"]                                                          # stored afresh
