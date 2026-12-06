"""The web planner's option and branch rules, as the simulation and the CPM use them."""
from prereq.analysis.choice import choose_option, extra_units, is_elective, pick_branch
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


def test_choose_option_units_then_terms_then_catalog_order():
    extra = {"a": 4, "b": 0, "c": 0, "d": 0}
    terms = {"a": 1, "b": 3, "c": 2, "d": 2}
    assert choose_option(["a", "b", "c", "d"], extra=extra.get, terms=terms.get) == "c"   # c and d tie: c is listed first
    assert choose_option(["a", "b"], extra=extra.get, terms=terms.get) == "b"             # fewer units beats fewer terms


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
    pick = lambda args, have: pick_branch(args, used=used.get, steps=steps.get, have=have)
    assert pick(["a", "k"], {"A 1"}) == "a"           # on the plan, though slower
    assert pick(["a", "k"], set()) == "k"             # nothing on the plan: the quickest
    assert pick(["a", "p"], {"A 1"}) == "p"           # a placement uses no course: met, and quicker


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
