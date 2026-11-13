"""Tests for the quarter-semester alignment and structural diff."""
from prereq.analysis.q2s import CPM, compare, source_text_pairs
from prereq.graph.official_mapping import LINE_RE, NONE, TARGET_RE, pick


def C(code):
    return {"leaf": "COURSE", "code": code}


def graph(trees):
    return {"nodes": [{"id": c, "kind": "catalog", "tree": t} for c, t in trees.items()], "edges": []}


def test_text_pairs_rules():
    g = graph({
        "X 3000": {"op": "OR", "args": [C("CSC 357"), C("CSC 2050")]},                       # 1 to 1
        "Y 3000": {"op": "OR", "args": [C("CSC 248"), C("MATH 248"), C("MATH 2031")]},       # many to 1
        "Z 3000": {"op": "OR", "args": [C("MATH 121"), C("MATH 141"), C("MATH 1261"), C("MATH 1264")]},  # ambiguous
    })
    mapping, _, ambiguous = source_text_pairs(g)
    assert mapping["CSC 357"] == ["CSC 2050"]
    assert mapping["CSC 248"] == ["MATH 2031"] and mapping["MATH 248"] == ["MATH 2031"]
    assert "MATH 141" not in mapping and ambiguous == 1


def test_compare_exact_partial_conflict():
    a = {"A 101": ["A 1001"], "B 101": ["B 1001"], "C 101": []}
    b = {"A 101": ["A 1001"], "B 101": ["B 1001", "B 1002"], "C 101": ["C 1001"]}
    r = compare(a, b, ["A 101", "B 101", "C 101"])
    assert (r["exact"], r["partial"], r["conflict"]) == (1, 1, ["C 101"])


def test_official_line_rule():
    m = LINE_RE.match("MATH 143 Calculus III MATH 1262 Calculus II MATH 141 & MATH 142")
    t = TARGET_RE.search(m.group(3))
    assert pick(m.group(1).split("/"), m.group(2)) == "MATH 143" and t.group(2) == "1262"
    m = LINE_RE.match("MATH 413 Introduction to Analysis II MATH 413 Units applied to List A MATH 4265 major")
    assert TARGET_RE.search(m.group(3)).group(3)            # "Units applied" comes first -> NONE
    assert NONE == "NONE"


def test_cpm_standing_and_float():
    g = graph({
        "A 1": None,
        "B 2": {"op": "AND", "args": [C("A 1")]},
        "P 4": {"op": "AND", "args": [C("B 2"), {"leaf": "STANDING", "level": "senior"}]},
        "S 1": None,
    })
    g["edges"] = [{"source": "A 1", "target": "B 2", "type": "prereq"}, {"source": "B 2", "target": "P 4", "type": "prereq"}]
    req = {"groups": [{"kind": "required", "label": "P", "options": [["P 4"]]},
                      {"kind": "required", "label": "S", "options": [["S 1"]]}]}
    cpm = CPM(g, req, terms_per_level=2, retired=lambda c: False)
    assert cpm.degree_terms(standing=False) == 3          # A -> B -> P
    assert cpm.degree_terms() == 7                        # senior standing: 3 levels x 2 terms, then P
    total, floats = cpm.floats()
    assert floats == {"P 4": 0, "S 1": 6}                  # only required courses are on the plan
