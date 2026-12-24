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
    assert out["replan"]["STAT"][0]["choices"]["STAT-g13"] == "STAT 4740+STAT 4750+STAT 4790"   # 3 of List A (fix b)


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


def test_a_group_that_needs_three_options_plans_three(out):
    """STAT-g13, "List A — Select from the following: 9" of 3-unit courses (data/raw/programs/bs-stat.html:569):
    count 3, three distinct courses on the plan (fix b; before, one)."""
    c = out["cases"]["stat_set"]
    assert c["count"] == 3 and len(c["pick"].split("|")) == 3
    assert c["planned"] == sorted(c["pick"].split("|"))


def test_a_set_switches_only_when_the_plan_ends_earlier(out):
    """The rule on a set (settleChoices): a stored set is kept unless the plan with the rule's set ends at least
    one term earlier (buildPlan, unit cap included); a stored set equal to the rule's is returned as it is (no
    switch). Both sides are exercised: stored sets whose plan ends as early as the rule's (kept) and later (switched)."""
    c = out["cases"]["stat_set"]
    for r in c["rows"]:
        assert r["kept"] == r["previous"]                                   # ruleSet alone never switches
        switch = r["previous_end"] is None or c["pick_end"] <= r["previous_end"] - 1
        assert r["result"] == (c["pick"] if switch else r["previous"]), r
    gaps = {(r["previous_end"] - c["pick_end"]) if r["previous_end"] is not None else 99 for r in c["rows"]}
    assert 0 in gaps and any(g >= 1 for g in gaps)
    assert next(r for r in c["rows"] if r["previous"] == c["pick"])["result"] == c["pick"]


def test_a_set_keeps_the_courses_done_and_adds_only_what_is_missing(out):
    """One or two List A courses done: they are in the set, the stored set fills the other places; three done: the
    group is done."""
    c, pick = out["cases"]["stat_set_started"], out["cases"]["stat_set"]["pick"].split("|")
    one, two = c["one"]["result"].split("|"), c["two"]["result"].split("|")
    assert "STAT 5530" in one and len(one) == 3 and set(one) - {"STAT 5530"} <= set(pick)
    assert {"STAT 5530", "STAT 5710"} <= set(two) and len(two) == 3 and set(two) - {"STAT 5530", "STAT 5710"} <= set(pick)
    assert not c["one"]["done"] and not c["two"]["done"] and c["three"]["done"]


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


# ---------------------------------------------------------------- class standing from units (startStanding)

ESS_PAGE = ("data/raw/official/Navigating the Semester Conversion - Engineering Student Services - Cal Poly, "
            "San Luis Obispo.html")


def test_standing_thresholds_come_from_the_ess_page(out):
    """The saved Engineering Student Services page, row "Class Standing", Semesters column: 0-29 Freshman, 30-59
    Sophomore, 60-89 Junior, 90+ Senior. Both the planner and the simulation use 30 semester units per level."""
    import html
    import re
    from prereq.analysis import simulate as S
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", open(ESS_PAGE, encoding="utf-8").read())))
    row = text[text.index("Class Standing"):][:400]
    quarter, semester = [m.group(1) for m in re.finditer(r"Units Completed: (.*?)(?=Units Completed:|What is)", row)]
    assert quarter.split() == ["0-44", "Freshman", "45-89", "Sophomore", "90-134", "Junior", "135+", "Senior"]
    assert semester.split() == ["0-29", "Freshman", "30-59", "Sophomore", "60-89", "Junior", "90+", "Senior"]
    starts = [int(re.match(r"\d+", x).group()) for x in semester.split()[0::2]]
    assert starts == [0, 30, 60, 90]
    assert all(b - a == S.UNITS_PER_LEVEL for a, b in zip(starts, starts[1:]))
    assert out["standing"]["units_per_level"] == S.UNITS_PER_LEVEL == 30


def test_simulation_standing_term_counts_units_already_earned():
    """State.standing_term (unchanged; the simulation's students start with 0): 20 units earned toward sophomore
    leave 10, one fall or spring term."""
    from prereq.analysis import simulate as S
    assert S.State(None, set(), 0, "F", earned=20).standing_term("sophomore") == 1
    assert S.State(None, set(), 0, "F", earned=0).standing_term("sophomore") == 2
    assert S.State(None, set(), 0, "F", earned=20).standing_term("junior") == 3


def test_start_standing_rule(out):
    """u = listed units + other units; level = min(senior, u // 30), earned = u - 30 x level, with the selected
    standing as a floor (then earned 0); at senior earned is 0; units never make a graduate."""
    c = {k: (v["level"], v["earned"], v["rule"]) for k, v in out["standing"]["cases"].items()}
    assert c["freshman+0"] == (0, 0, "units") and c["absent"] == c["freshman+0"]       # no field: 0
    assert c["freshman+29"] == (0, 29, "units") and c["freshman+30"] == (1, 0, "units")
    assert c["freshman+59"] == (1, 29, "units") and c["freshman+60"] == (2, 0, "units")
    assert c["freshman+89"] == (2, 29, "units") and c["freshman+90"] == (3, 0, "units")
    assert c["freshman+200"] == (3, 0, "units")                                          # capped at senior
    assert c["sophomore+10"] == (1, 0, "selected") and c["sophomore+45"] == (1, 15, "units")
    assert c["senior+0"] == (3, 0, "selected") and c["graduate+200"] == (4, 0, "selected")
    s = out["standing"]["cases"]
    assert s["sample+0"]["listed"] == 16 and c["sample+0"] == (1, 0, "selected")         # the sample student: as before
    assert c["sample+14"] == (1, 0, "units") and c["sample+44"] == (2, 0, "units")
    assert c["sample_freshman+0"] == (0, 16, "units")                                    # listed units count
    assert out["standing"]["terms45"] == {"sophomore": 0, "junior": 1, "senior": 3}      # 15 of 30 toward junior


def test_planning_as_line_names_the_rule(out):
    n = out["standing"]["notes"]
    assert n["sample+44"] == "Planning as: junior (60 units: 16 from listed courses, 44 other)"
    assert n["sample+0"] == "Planning as: sophomore (your selected standing; listed and other units add up to 16)"
    assert n["freshman+0"] == "Planning as: freshman (0 units: 0 from listed courses, 0 other)"
    assert n["graduate+200"] == "Planning as: graduate (your selected standing; listed and other units add up to 200)"


def test_units_box_validation(out):
    p = out["standing"]["parse"]
    for raw, value in [("", 0), (" ", 0), ("0", 0), ("45", 45), (" 45 ", 45), ("200", 200)]:
        assert p[raw] == {"value": value}, raw
    for raw in ["201", "1000", "-5", "12.5", "abc", "1e2", "4 5"]:
        assert p[raw] == {"error": "Enter a whole number of semester units from 0 to 200."}, raw


def test_planner_with_other_units_finishes_like_the_simulation(out):
    """For every major, a freshman from Fall 2027 with 0, 15, 30 or 45 other units: each scheduled course whose tree
    has a standing leaf finishes in the same term in the planner (finishOfOption) as in the simulation's State
    started from the same level and units earned (standing_term). With 0 units the start is level 0, 0 earned:
    the simulation's own students."""
    from prereq.analysis import simulate as S
    graph = S.load_graph(S.GRAPH)
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    expect = {0: (0, 0), 15: (0, 15), 30: (1, 0), 45: (1, 15)}
    for m, by_e in out["standing"]["finish"].items():
        cur = S.Curriculum(graph, programs[m], S.transition_only(graph))
        for e, x in by_e.items():
            assert (x["level"], x["earned"]) == expect[int(e)], (m, e)
            s = S.State(cur, set(), x["level"], "F", earned=x["earned"])
            assert x["finish"] and {c: s.finish(c) for c in x["finish"]} == x["finish"], (m, e)
    cs = out["standing"]["finish"]["CS"]
    assert cs["0"]["finish"]["WGQS 3350"] == 4 and cs["45"]["finish"]["WGQS 3350"] == 1  # junior standing, earlier
