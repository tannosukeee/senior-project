"""The web planner's option and branch rules, as the simulation and the CPM use them."""
import json

from prereq.analysis.choice import (CAPSTONE_PAIRS, SWITCH_TERMS, choose_option, claim_options, consent_needs_senior,
                                    count_of, extra_units, finish_terms, group_done, is_elective, load_graph,
                                    pick_branch, sticky_option, sticky_set)
from prereq.analysis.q2s import CPM
from prereq.analysis.simulate import Curriculum, State


def C(code):
    return {"leaf": "COURSE", "code": code}


def OR(*args):
    return {"op": "OR", "args": list(args)}


def node(code, tree=None, units="(4 units)"):
    return {"id": code, "kind": "catalog", "tree": tree, "term": "F, SP", "units": units, "title": code}


# Senior project: X 4 is quick (one term of prerequisites) but needs Z 1, which the degree does not require;
# Y 4 is slower but its prerequisite chain (R 0 -> R 1) is required anyway. W 4 ties with Y 4.
# Q 2 needs A 1 or K 1: K 1 is quicker, A 1 is required. P 2 can be met by a placement or by A 1.
NODES = [node("Z 1"), node("X 4", C("Z 1")), node("R 0"), node("R 1", C("R 0")), node("Y 4", C("R 1")),
         node("W 4", C("R 1")), node("A 0"), node("A 1", C("A 0")), node("K 1"),
         node("Q 2", OR(C("A 1"), C("K 1"))), node("P 2", OR({"leaf": "PLACEMENT"}, C("A 1")))]
GRAPH = {"nodes": NODES, "edges": [{"source": a, "target": b, "type": "prereq"} for a, b in
                                   [("Z 1", "X 4"), ("R 0", "R 1"), ("R 1", "Y 4"), ("R 1", "W 4"), ("A 0", "A 1"),
                                    ("A 1", "Q 2"), ("K 1", "Q 2"), ("A 1", "P 2")]]}
SENIOR = {"id": "g1", "kind": "choose", "units": [4, 4], "label": "Senior Project", "elective": False,
          "options": [["X 4"], ["Y 4"], ["W 4"]]}
PROGRAM = {"name": "Toy", "groups": [
    {"id": "g0", "kind": "required", "units": [4, 4], "label": "R", "elective": False, "options": [["R 1"]]},
    {"id": "g2", "kind": "required", "units": [4, 4], "label": "A", "elective": False, "options": [["A 1"]]},
    {"id": "g3", "kind": "required", "units": [4, 4], "label": "Q", "elective": False, "options": [["Q 2"]]},
    {"id": "g4", "kind": "required", "units": [4, 4], "label": "P", "elective": False, "options": [["P 2"]]},
    SENIOR,
    {"id": "g5", "kind": "choose", "units": [9, 16], "label": "Technical Electives", "elective": True,
     "options": [["K 1"], ["Z 1"]]},
]}


def test_is_elective_reads_the_flag():
    assert is_elective({"label": "Anything", "elective": True})
    assert not is_elective({"label": "Technical Electives", "elective": False})
    assert not is_elective({"label": "Technical Electives"})        # no flag: a requirement


def test_choose_option_units_then_finish_then_catalog_order():
    extra = {"a": 4, "b": 0, "c": 0, "d": 0}
    finish = {"a": 1, "b": 3, "c": 2, "d": 2}
    assert choose_option(["a", "b", "c", "d"], extra=extra.get, finish=finish.get) == "c"   # c and d tie: c is listed first
    assert choose_option(["a", "b"], extra=extra.get, finish=finish.get) == "b"             # fewer units beats an earlier finish


def test_finish_terms_counts_offerings_and_standing():
    # Term 0 is a fall. FA is offered in fall only, B both terms, S needs senior standing (term 6).
    trees = {"FA": None, "B": None, "X": C("FA"), "Y": C("B"), "S": {"leaf": "STANDING", "level": "senior"}}
    season = lambda k: "F" if k % 2 == 0 else "SP"
    offered = lambda c, k: c == "FA" and season(k) == "F" or c != "FA"
    f = finish_terms(tree=trees.get, args=lambda t: t["args"], offered=offered,
                     standing_term=lambda lv: ["freshman", "sophomore", "junior", "senior"].index(lv) * 2)
    assert f("FA") == 0 and f("X") == 1 and f("S") == 6
    g = finish_terms(tree=trees.get, args=lambda t: t["args"], offered=offered, standing_term=lambda lv: 0,
                     not_before={"FA": 1})
    assert g("FA") == 2 and g("X") == 3                      # fall only: the next chance after term 1 is term 2
    # Same number of prerequisite steps, but X waits a year for fall-only FA when started in spring.
    sp = finish_terms(tree=trees.get, args=lambda t: t["args"], standing_term=lambda lv: 0,
                      offered=lambda c, k: c != "FA" or season(k + 1) == "F")
    assert sp("X") == 2 and sp("Y") == 1


def test_capstone_pairs_second_requires_first():
    nodes = {n["id"]: n for n in json.loads(open("data/processed/graph.json", encoding="utf-8").read())["nodes"]}

    def codes(t):
        if not t:
            return set()
        if "leaf" in t:
            return {t.get("code")}
        return set().union(*(codes(a) for a in t["args"]))

    for a, b in CAPSTONE_PAIRS:
        assert a in codes(nodes[b]["tree"]), (a, b)


def test_extra_units_counts_only_pulled_in_prerequisites():
    byid = {n["id"]: n for n in NODES}
    kw = dict(tree=lambda c: byid[c]["tree"], args=lambda t: t["args"], catalog=lambda c: c in byid,
              units=lambda c: 4, free=lambda c: c in {"R 1", "A 1"})
    assert extra_units(["X 4"], **kw) == 4            # Z 1
    assert extra_units(["Y 4"], **kw) == 0            # R 1 is required: its own prerequisite R 0 is not counted
    assert extra_units(["Q 2"], **kw) == 0            # either/or met by the required A 1


def test_pick_branch_prefers_a_branch_on_the_plan():
    steps = {"a": 2, "k": 1, "p": 0}
    used = {"a": {"A 1"}, "k": {"K 1"}, "p": set()}
    units = {"a": 4, "k": 4, "p": 0}
    pick = lambda args, have: pick_branch(args, used=used.get, steps=steps.get, have=have,
                                          extra=units.get, finish=steps.get)
    assert pick(["a", "k"], {"A 1"}) == "a"           # on the plan, though slower
    assert pick(["a", "k"], set()) == "k"             # nothing on the plan, same units: the earliest finish
    assert pick(["a", "p"], {"A 1"}) == "p"           # a placement uses no course: met, and quicker


def test_pick_branch_with_none_on_the_plan_uses_the_option_rule_keys():
    """Fewest extra units, then the earliest finish, then catalog order (the first listed)."""
    used = {"slow": {"S 1"}, "fast": {"F 1", "F 0"}, "twin": {"T 1"}}
    units = {"slow": 3, "fast": 8, "twin": 3}
    finish = {"slow": 2, "fast": 1, "twin": 2}
    pick = lambda args: pick_branch(args, used=used.get, steps=finish.get, have=set(), extra=units.get, finish=finish.get)
    assert pick(["fast", "slow"]) == "slow"           # fewer units wins over a quicker branch
    assert pick(["slow", "twin"]) == "slow" and pick(["twin", "slow"]) == "twin"     # full tie: catalog order
    finish["twin"] = 1
    assert pick(["slow", "twin"]) == "twin"           # same units: the earlier finish


def test_branch_units_counts_the_branch_and_what_it_pulls_in():
    from prereq.analysis.choice import INF, branch_units
    trees = {"B 2": {"leaf": "COURSE", "code": "B 1"}, "B 1": None, "C 1": None}
    kw = dict(tree=trees.get, args=lambda t: t["args"], catalog=lambda c: c in trees, units=lambda c: 4)
    leaf = lambda c: {"leaf": "COURSE", "code": c}
    assert branch_units(leaf("B 2"), have=lambda c: False, **kw) == 8          # B 2 and its prerequisite B 1
    assert branch_units(leaf("B 2"), have=lambda c: c == "B 1", **kw) == 4     # B 1 is on the plan
    assert branch_units(leaf("X 9"), have=lambda c: False, **kw) == INF        # no catalog data: cannot be taken
    assert branch_units({"leaf": "PLACEMENT"}, have=lambda c: False, **kw) == 0


def test_capstone_pairs_are_the_same_in_the_planner():
    import re
    page = open("web/index.html", encoding="utf-8").read()
    block = re.search(r"const CAPSTONE_PAIRS = \[(.*?)\]\];", page, re.S).group(1)
    assert [tuple(p) for p in re.findall(r'\["([A-Z]+ \d+)", "([A-Z]+ \d+)"', block)] == list(CAPSTONE_PAIRS)
    assert ("ME 4465", "ME 4466") in CAPSTONE_PAIRS


def test_simulation_uses_the_rule():
    cur = Curriculum(GRAPH, PROGRAM, set())
    assert [g["id"] for g in cur.groups] == ["g0", "g2", "g3", "g4", "g1"]   # the elective list is left out
    s = State(cur, set(), 0)
    assert s.chosen(SENIOR) == ["Y 4"]                # not the quicker X 4, which pulls in Z 1
    plan = s.plan()
    assert "K 1" not in plan and "Z 1" not in plan   # Q 2 is met by the required A 1
    assert s.used(cur.tree("P 2"), set()) == set()    # P 2 is met by the placement


def test_cpm_uses_the_rule():
    cpm = CPM(GRAPH, {"groups": PROGRAM["groups"]}, terms_per_level=2, retired=lambda c: False)
    assert "g5" not in [g["id"] for g in cpm.groups]
    assert cpm.chosen(SENIOR) == ["Y 4"]
    assert cpm.degree_terms() == 3                    # R 0 -> R 1 -> Y 4: the chosen option, not the quickest
    total, floats = cpm.floats()
    assert total == 3 and min(floats.values()) >= 0
    assert "K 1" not in cpm.used(cpm.byid["Q 2"]["tree"], set())


def test_simulation_prefers_the_option_that_finishes_first():
    # Two options with the same prerequisite steps: F 4 is offered in fall only, S 4 in spring and fall.
    nodes = [dict(node("F 4"), term="F"), node("S 4")]
    g = {"id": "s", "kind": "choose", "units": [4, 4], "label": "Senior Project", "elective": False,
         "options": [["F 4"], ["S 4"]]}
    cur = Curriculum({"nodes": nodes, "edges": []}, {"name": "T", "groups": [g]}, set())
    assert State(cur, set(), 0, "F").chosen(g) == ["F 4"]     # both finish in term 0: catalog order
    assert State(cur, set(), 0, "SP").chosen(g) == ["S 4"]    # in spring, F 4 waits until the fall


def test_simulation_keeps_a_capstone_pair_together():
    # CSC 4160 (fall) has no prerequisite; CSC 4161 (spring) needs it and senior standing.
    nodes = [dict(node("CSC 4160"), term="F"),
             dict(node("CSC 4161", {"op": "AND", "args": [{"leaf": "STANDING", "level": "senior"}, C("CSC 4160")]}),
                  term="SP")]
    g = {"id": "s", "kind": "required", "units": [8, 8], "label": "Capstone", "elective": False,
         "options": [["CSC 4160", "CSC 4161"]]}
    cur = Curriculum({"nodes": nodes, "edges": [{"source": "CSC 4160", "target": "CSC 4161", "type": "prereq"}]},
                     {"name": "T", "groups": [g]}, set())
    s = State(cur, set(), 0, "F")                     # a freshman in fall: CSC 4161 can come in term 7 at the earliest
    assert s.finish("CSC 4161") == 7
    assert s.hold_back(s.plan()) == {"CSC 4160"}      # wait for the fall of senior year
    s = State(cur, set(), 2, "F", False, 15)          # senior from spring: CSC 4160 now, CSC 4161 next spring
    assert s.hold_back(s.plan()) == set()


def test_sticky_option_started_then_previous_then_earlier_finish():
    fin = {"A": 2, "B": 2, "C": 1}
    kw = dict(extra=lambda o: 0, finish=lambda o: fin[o[0]])
    opts = [["A"], ["B"], ["C"]]
    assert sticky_option(opts, started=lambda o: False, **kw) == ["C"]                    # the rule
    assert sticky_option(opts, started=lambda o: o == ["B"], **kw) == ["B"]               # started wins
    assert sticky_option(opts, started=lambda o: o != ["C"], **kw) == ["A"]               # catalog order among started
    fin["C"] = 2
    assert sticky_option(opts, started=lambda o: False, previous=["B"], **kw) == ["B"]    # a tie keeps the old choice
    fin["C"] = 1
    assert sticky_option(opts, started=lambda o: False, previous=["B"], **kw) == ["B"]    # one term earlier: keep
    fin["C"] = 0
    assert sticky_option(opts, started=lambda o: False, previous=["B"], **kw) == ["C"]    # two terms earlier: switch
    assert sticky_option(opts, started=lambda o: o == ["A"], previous=["B"], **kw) == ["A"]   # started beats previous


def test_claim_options_one_course_counts_once():
    g1 = {"options": [["M"], ["N"]]}
    g2 = {"options": [["M"], ["P"]]}
    usable = claim_options([g1, g2], done=set(), chosen=lambda g, ok: ok[0])
    assert usable[id(g1)] == [["M"], ["N"]] and usable[id(g2)] == [["P"]]
    usable = claim_options([g1, g2], done={"M", "N"}, chosen=lambda g, ok: ok[0])   # g1 counts M, its first done option
    assert usable[id(g2)] == [["P"]]


def test_simulation_choice_is_sticky_from_term_to_term():
    # S 4 is offered in spring only, B 4 in fall and spring. In fall B 4 finishes first; next spring both
    # finish in term 0 and catalog order alone would switch to S 4. The student keeps B 4.
    nodes = [dict(node("S 4"), term="SP"), node("B 4")]
    g = {"id": "s", "kind": "choose", "units": [4, 4], "label": "Senior Project", "elective": False,
         "options": [["S 4"], ["B 4"]]}
    cur = Curriculum({"nodes": nodes, "edges": []}, {"name": "T", "groups": [g]}, set())
    fall = State(cur, set(), 0, "F")
    assert fall.chosen(g) == ["B 4"]
    assert State(cur, set(), 0, "SP").chosen(g) == ["S 4"]                         # no memory: the advice flips
    assert State(cur, set(), 0, "SP", prev=fall.choices()).chosen(g) == ["B 4"]    # sticky
    assert State(cur, set(), 0, "SP", prev=fall.choices(), started={"S 4"}).chosen(g) == ["S 4"]   # S 4 attempted


def test_simulation_course_counts_for_one_group_only():
    nodes = [node("M 1"), node("N 1"), node("P 1")]
    g1 = {"id": "a", "kind": "choose", "units": [4, 4], "label": "A", "elective": False, "options": [["M 1"], ["N 1"]]}
    g2 = {"id": "b", "kind": "choose", "units": [4, 4], "label": "B", "elective": False, "options": [["M 1"], ["P 1"]]}
    cur = Curriculum({"nodes": nodes, "edges": []}, {"name": "T", "groups": [g1, g2]}, set())
    s = State(cur, set(), 0, "F")
    assert s.chosen(g1) == ["M 1"] and s.chosen(g2) == ["P 1"]
    assert State(cur, {"M 1"}, 0, "F").open_groups() == [g2]     # M 1 done counts for g1 only


def test_switch_threshold_is_two_terms_in_both_places():
    import re
    page = open("web/index.html", encoding="utf-8").read()
    assert SWITCH_TERMS == 2 and re.search(r"const SWITCH_TERMS = 2;", page)


def test_consent_only_4000_level_course_needs_senior_standing():
    consent = {"leaf": "CONSENT", "text": "Consent of instructor."}
    graph = {"nodes": [dict(node("EE 4465"), tree=consent), dict(node("EE 3465"), tree=consent),
                       dict(node("EE 4466"), tree=OR(consent, C("EE 4465"))), node("EE 4467")], "edges": []}
    assert consent_needs_senior(graph) == ["EE 4465"]
    t = graph["nodes"][0]["tree"]
    assert t["op"] == "AND" and t["args"][0] == consent and t["args"][1]["leaf"] == "STANDING" \
        and t["args"][1]["level"] == "senior"
    g = Curriculum(graph, {"name": "T", "groups": []}, set())
    assert State(g, set(), 0, "F").finish("EE 4465") > 0 and State(g, set(), 3, "F").finish("EE 4465") == 0


def test_ee_4465_is_the_only_planned_consent_case():
    """Source: graph.json prereq_text "Consent of instructor." for EE 4465."""
    graph = load_graph("data/processed/graph.json")
    programs = json.load(open("data/processed/programs.json", encoding="utf-8"))
    raw = {n["id"]: n for n in json.load(open("data/processed/graph.json", encoding="utf-8"))["nodes"]}
    changed = {n["id"] for n in graph["nodes"] if n.get("tree") != raw[n["id"]].get("tree")}
    planned = {c for p in programs.values() for g in p["groups"] if g["kind"] != "note" and not g["elective"]
               for o in g["options"] for c in o}
    assert changed & planned == {"EE 4465"}
    assert raw["EE 4465"]["prereq_text"] == "Consent of instructor."


def test_no_simulated_student_changes_a_choice_more_than_once():
    """simulation.json records, per major and group, the most changes of option for one student."""
    import os
    if not os.path.exists("data/processed/simulation.json"):
        import pytest
        pytest.skip("run prereq.analysis.simulate")
    sim = json.load(open("data/processed/simulation.json", encoding="utf-8"))["results"]
    assert len(sim) == 8 and all("option_switches" in r for r in sim.values())
    worst = {(m, g): v["max"] for m, r in sim.items() for g, v in r["option_switches"].items()}
    assert all(v <= 1 for v in worst.values()), {k: v for k, v in worst.items() if v > 1}


def test_bridge_course_rule_in_the_simulation():
    # B 1 is a bridge course: an option of the group and one way to meet N 2's prerequisite.
    nodes = [dict(node("B 1", {"leaf": "PLACEMENT", "text": "Appropriate Math Placement"}), title="Bridge Calculus"),
             dict(node("C 1"), title="Bridge Engineering"),               # not placement-only: not a bridge
             node("A 1"), node("N 2", OR(C("A 1"), C("B 1")))]
    g = {"id": "g", "kind": "choose", "units": [4, 4], "label": "Calculus", "elective": False,
         "options": [["B 1"], ["A 1"]]}
    req = {"id": "r", "kind": "required", "units": [4, 4], "label": "N", "elective": False, "options": [["N 2"]]}
    graph = {"nodes": nodes, "edges": [{"source": "A 1", "target": "N 2", "type": "prereq"},
                                       {"source": "B 1", "target": "N 2", "type": "prereq"}]}
    from prereq.analysis.q2s import transition_only
    cur = Curriculum(graph, {"name": "T", "groups": [g, req]}, transition_only(graph))
    new = State(cur, set(), 0, "F")
    assert new.chosen(g) == ["A 1"] and "B 1" not in new.plan()          # not an option, never pulled in
    taken = State(cur, {"B 1"}, 0, "F")                                   # a transfer student took it
    assert taken.open_groups() == [req] and taken.satisfied(nodes[3]["tree"])
    assert transition_only(graph) == {"B 1"}


# ---- a group that needs n distinct options (fix b: STAT-g13, 3 of List A)

SET = [["A"], ["B"], ["C"], ["D"]]
FIN = {"A": 3, "B": 1, "C": 2, "D": 1}


def pick_set(previous=None, started=(), extra=lambda o: 0):
    return sticky_set(SET, 2, extra=extra, finish=lambda o: FIN[o[0]], started=lambda o: o[0] in started,
                      previous=previous)


def test_count_and_done():
    assert count_of({"options": SET}) == 1 and count_of({"count": 3, "options": SET}) == 3
    g = {"count": 2, "options": SET}
    assert not group_done(g, SET, {"A"}) and group_done(g, SET, {"A", "C"})
    assert group_done({"options": SET}, SET, {"A"})                  # one option, as before


def test_sticky_set_takes_the_best_n_in_catalog_order():
    assert pick_set() == (["B"], ["D"])                               # earliest finish; a tie goes to catalog order
    assert pick_set(extra=lambda o: 4 if o == ["B"] else 0) == (["C"], ["D"])      # extra units first


def test_sticky_set_keeps_the_started_options_and_the_stored_set():
    assert pick_set(started={"A"}) == (["A"], ["B"])                  # started first, then the best other
    assert pick_set(previous=(["A"], ["C"])) == (["A"], ["C"])        # no degree finish given: the stored set stays
    assert pick_set(previous=(["B"], ["D"])) == (["B"], ["D"])        # unchanged: the same tuple, no switch
    assert pick_set(started={"A"}, previous=(["C"], ["D"])) == (["A"], ["D"])      # started A takes one place, the
    # best stored option the other
    assert pick_set(previous=(["A"], ["E"])) == (["B"], ["D"])        # a stored option no longer offered: the rule's


def test_sticky_set_switches_when_the_degree_finishes_a_term_earlier():
    """A set of more than one switches on the whole degree's finish (cap included), not on the option finish:
    one term earlier is enough; the same term keeps the stored set, however much earlier its options finish."""
    calls = []

    def pick(prev, degree):
        def deg(s):
            calls.append(s)
            return degree["".join(o[0] for o in s)]
        return sticky_set(SET, 2, extra=lambda o: 0, finish=lambda o: {"A": 9, "B": 1, "C": 2, "D": 1}[o[0]],
                          started=lambda o: False, previous=prev, degree_finish=deg)
    new, old = (["B"], ["D"]), (["A"], ["C"])
    assert pick(old, {"BD": 5, "AC": 6}) == new                     # a term earlier: switch
    assert pick(old, {"BD": 6, "AC": 6}) == old                       # same term: kept (option finish 1 vs 9 ignored)
    calls.clear()
    assert pick(new, {}) == new and not calls                       # unchanged: no look-ahead, no switch


def test_sticky_set_of_one_is_sticky_option():
    for prev in (None, ["A"], ["C"]):
        one = sticky_set(SET, 1, extra=lambda o: 0, finish=lambda o: FIN[o[0]], started=lambda o: False,
                         previous=None if prev is None else (prev,))
        assert list(one) == [sticky_option(SET, extra=lambda o: 0, finish=lambda o: FIN[o[0]], started=lambda o: False,
                                           previous=prev)], prev


def test_claim_options_with_a_count():
    """A group that needs 2 claims two finished options, or the courses of its chosen set; a later group cannot
    use them."""
    g, later = {"count": 2, "options": SET}, {"options": [["A"], ["E"]]}
    usable = claim_options([g, later], done={"A", "B"}, chosen=lambda h, ok: [])
    assert usable[id(later)] == [["E"]]
    usable = claim_options([g, later], done={"A"}, chosen=lambda h, ok: ["A", "C"] if h is g else ["E"])
    assert usable[id(later)] == [["E"]]
