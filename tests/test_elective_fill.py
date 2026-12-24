"""Suggested electives ("Auto-fill electives"): the constraint rows in data/processed/elective_fill.json and the
seven toggle-on cases in data/processed/planner_cases_electives.json (scripts/planner_cases_electives.mjs).

Every check here is recomputed from graph.json, programs.json and the catalog HTML, not read from the planner.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from prereq.graph import elective_fill as EF

LEVELS = ["freshman", "sophomore", "junior", "senior", "graduate"]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fill():
    return load(EF.OUT)


@pytest.fixture(scope="module")
def cases():
    return load("data/processed/planner_cases_electives.json")["cases"]


@pytest.fixture(scope="module")
def nodes():
    return {n["id"]: n for n in load(EF.GRAPH)["nodes"]}


@pytest.fixture(scope="module")
def concurrent():
    return [(e["source"], e["target"]) for e in load(EF.GRAPH)["edges"] if e.get("type") == "concurrent"]


@pytest.fixture(scope="module")
def groups():
    out = {}
    for p in load(EF.PROGRAMS).values():
        for g in p["groups"]:
            out[g["id"]] = g
        for c in p.get("concentrations", []):
            for g in c["groups"]:
                out[g["id"]] = g
    return out


def units(code, nodes):
    """A course's minimum units, as the planner counts it."""
    return int(re.search(r"\d+", nodes[code]["units"]).group(0))       # "(1-4 units)" counts 1


def seasons(code, nodes):
    s = [x.strip() for x in (nodes[code].get("term") or "").split(",") if x.strip() in ("F", "SP", "SU")]
    return s or ["F", "SP"]


def sat(t, done, level, strict=False):
    """strict: a clause that did not parse (OTHER) is not met, as for a suggestion's corequisite."""
    if not t:
        return True
    if "leaf" in t:
        if t["leaf"] == "COURSE":
            return t["code"] in done
        if t["leaf"] == "STANDING":
            return level >= LEVELS.index(t["level"])
        return not (strict and t["leaf"] == "OTHER")
    parts = [sat(a, done, level, strict) for a in t["args"]]
    return all(parts) if t["op"] == "AND" else any(parts)


def level_of(code):
    n = int(code.split()[1][:4])
    return n // 1000 * 1000


def in_row(row, code):
    return ((not row.get("codes") or code in row["codes"])
            and (not row.get("levels") or row["levels"][0] <= level_of(code) <= row["levels"][1])
            and (not row.get("subjects") or code.split()[0] in row["subjects"])
            and (not row.get("not_subjects") or code.split()[0] not in row["not_subjects"]))


def test_generated_files_match_a_fresh_build(fill):
    fresh = EF.build()
    assert fill == json.loads(json.dumps(fresh))
    js = Path(EF.OUT_JS).read_text(encoding="utf-8")
    assert json.loads(js[len("window.ELECTIVE_FILL = "):-2]) == fill


def test_committed_cases_match_a_fresh_run(tmp_path, cases):
    out = tmp_path / "e.json"
    subprocess.run(["node", "scripts/planner_cases_electives.mjs", "--out", str(out)], capture_output=True,
                   text=True, check=True)
    assert load(out)["cases"] == cases
    assert [(c["major"], c.get("concentration")) for c in cases] == [
        ("CS", None), ("CS", "artificial-intelligence-and-machine-learning"), ("EE", None), ("MATH", None),
        ("STAT", None), ("EE", "electronics-controls-and-communications"), ("EE", "power")]


def test_every_quote_is_on_its_line(fill):
    n = 0
    for m in fill["majors"].values():
        for x in m["rows"] + m["notes"]:
            assert x["quote"] in EF.line_text(x["file"], x["line"]), (x["id"], x["quote"])
            n += 1
    assert n == 75                                    # 6 rows for the EE concentrations since fix c


def test_rows_are_generic_constraints(fill, groups):
    keys = {"id", "groups", "codes", "eligible", "levels", "subjects", "not_subjects", "count", "min", "max",
            "quote", "file", "line"}
    for m in fill["majors"].values():
        for r in m["rows"]:
            assert set(r) <= keys and r["count"] in ("units", "courses")
            assert r["min"] is not None or r["max"] is not None
            assert all(g in groups for g in r["groups"])


def test_rows_per_major(fill):
    rows = {m: [(r["groups"], r["count"], r["min"], r["max"]) for r in x["rows"]] for m, x in fill["majors"].items()}
    assert rows["EE"] == [(["EE-g31", "EE-g32", "EE-g33"], "units", 15, None), (["EE-g31"], "units", 8, None),
                          (["EE-g32"], "units", None, 4), (["EE-g33"], "units", None, 4),
                          (["EE-g32", "EE-g33"], "units", None, 7),
                          # the concentrations' footnotes (fix c): bs-ee.html:583 and :586
                          (["EE-electronics-controls-and-communications-g0", "EE-g33"], "units", 15, None),
                          (["EE-electronics-controls-and-communications-g0"], "units", 11, None),
                          (["EE-g33"], "units", None, 4),
                          (["EE-power-g1", "EE-power-g2"], "units", 12, None), (["EE-power-g1"], "units", 8, None),
                          (["EE-power-g2"], "units", None, 4)]
    assert rows["MATH"] == [(["MATH-g17"], "courses", 7, 7), (["MATH-g17"], "units", 21, 23),
                            (["MATH-g17"], "units", None, 14), (["MATH-g17"], "units", None, 4),
                            (["MATH-g17"], "units", None, 8)]
    cs3 = fill["majors"]["CS"]["rows"][2]
    assert cs3["min"] == 23 and "CS-g23" in cs3["groups"] and "CS-g24" in cs3["groups"]
    hw = [r for r in fill["majors"]["CPE"]["rows"] if r.get("levels")]
    assert [(r["levels"], r["min"]) for r in hw] == [([3000, 5000], 3)]
    caps = [(r["id"], r["max"], len(r["codes"])) for m in fill["majors"].values() for r in m["rows"] if r.get("codes")]
    assert ("CS-r4", 6, 29) in caps and ("CS-r5", 4, 11) in caps and ("PHYS-r1", 4, 6) in caps


def test_exclusion_rule(fill, nodes):
    ex = fill["excluded"]
    for c in ("CSC 4091", "DATA 4720", "ENGR 2995", "ENGR 4995", "EE 5500", "ME 2204", "ENGR 4460", "MATH 4981",
              "CSC 4400", "CPE 4400"):
        assert c in ex, c
    for c in ("MATH 3011", "CSC 5449", "CSC 4092", "CSC 4610", "EE 4406"):
        assert c not in ex, c
    assert EF.needs_consent({"op": "AND", "args": [{"leaf": "STANDING"}, {"leaf": "CONSENT"}]})
    assert not EF.needs_consent({"op": "OR", "args": [{"leaf": "COURSE"}, {"leaf": "CONSENT"}]})


def test_caps_that_only_cover_excluded_courses_never_bind(fill):
    """These caps name only excluded courses (or, for PHYS, a list that is never filled): no suggestion can count
    toward them, so they are recorded with their quote and never verified by a case."""
    rows = {r["id"]: r for m in fill["majors"].values() for r in m["rows"]}
    never = sorted(k for k, r in rows.items() if r.get("codes") and not r["eligible"])
    assert never == sorted(["CS-r10", "CS-r13", "CS-r14", "CS-r19", "CS-r25", "SE-r3", "CPE-r3", "CPE-r4", "PHYS-r1"])
    # the others can bind through the research and projects series or the CSC 4291 seminar
    assert rows["CS-r4"]["eligible"] and rows["CS-r5"]["eligible"] == ["CSC 4291"]


def test_required_plan_is_the_toggle_off_plan(cases):
    for c in cases:
        assert len(c["terms"]) == len(c["off"])
        assert [t["required"] for t in c["terms"]] == [t["courses"] for t in c["off"]]


def test_no_term_over_its_cap(cases, nodes):
    for c in cases:
        for t in c["terms"]:
            sugg = sum(x["units"] for x in t["suggested"])
            assert sugg == sum(units(x, nodes) for s in t["suggested"] for x in s["courses"])
            assert t["units"] == t["requiredUnits"] + sugg
            if sugg:
                assert t["units"] <= t["cap"]


def test_every_suggestion_is_valid_where_it_is(cases, nodes, concurrent, fill):
    for c in cases:
        level, earned, done = 0, 0, set()
        terms = c["terms"]
        for k, t in enumerate(terms):
            here = set(t["required"]) | {x for s in t["suggested"] for x in s["courses"]}
            for s in t["suggested"]:
                for code in s["courses"]:
                    n = nodes[code]
                    assert code not in fill["excluded"]
                    assert t["season"] in seasons(code, nodes), (c["label"], code)
                    assert sat(n.get("tree"), done, level), (c["label"], code, t["label"])
                    assert sat(n.get("coreq"), done | here, level, strict=True), (c["label"], code)
                    for a, b in concurrent:
                        if code in (a, b):
                            assert (b if code == a else a) in here | done, (code, a, b)
            done |= here
            earned += min(t["cap"], 15)
            while earned >= 30 and level < 4:
                earned -= 30
                level += 1


def test_no_extra_prerequisites(cases, nodes):
    """Nothing is pulled in for a suggestion: the plan holds the toggle-off courses and the suggestions, and each
    suggestion's prerequisite holds on those alone (test_every_suggestion_is_valid_where_it_is)."""
    for c in cases:
        assert set(c["planned"]) == {x for t in c["off"] for x in t["courses"]}
        assert set(c["planned"]) == {x for t in c["terms"] for x in t["required"]}


def test_no_course_counts_twice(cases):
    for c in cases:
        seen = [x for t in c["terms"] for s in t["suggested"] for x in s["courses"]]
        assert len(seen) == len(set(seen))
        required = {x for t in c["terms"] for x in t["required"]}
        assert not set(seen) & required
        per_group = [x for g in c["groups"] for x in g["suggested"]]
        assert sorted(per_group) == sorted(seen)


def test_every_row_holds_or_its_shortfall_is_reported(cases, fill, groups, nodes):
    for c in cases:
        rows = [r for r in fill["majors"][c["major"]]["rows"] if r["id"] in {x["id"] for x in c["rows"]}]
        assert rows
        sugg = {g["id"]: g["suggested"] for g in c["groups"]}
        claimed = {g["id"]: g["courses"] for g in c["claimed"]}
        for r, got in zip(rows, c["rows"]):
            assert got["id"] == r["id"]
            courses = [x for gid in r["groups"] for x in (sugg.get(gid) or claimed.get(gid) or [])]
            value = sum((units(x, nodes) if r["count"] == "units" else 1) for x in courses if in_row(r, x))
            assert got["value"] == value, (c["label"], r["id"])
            if r["max"] is not None:
                assert value <= r["max"], (c["label"], r["id"])
            if r["min"] is not None:
                assert got["short"] == max(0, r["min"] - value), (c["label"], r["id"])


def test_cases_fill_their_lists(cases):
    short = {c["label"]: [r["id"] for r in c["rows"] if r["short"]] for c in cases}
    assert short == {c["label"]: (["STAT-r1"] if c["major"] == "STAT" else []) for c in cases}
    ai = {g["id"][-3:]: g["suggested"] for g in cases[1]["groups"]}
    assert ai["-g4"] == ["CSC 4610", "CSC 4667"]                       # a range row keeps the option rule's order
    ee = {r["id"]: r["value"] for r in next(c for c in cases if c["major"] == "EE")["rows"]}
    assert ee["EE-r1"] == 15 and ee["EE-r2"] == 8                    # no overshoot
    conc = lambda key: {r["id"]: r["value"] for r in next(c for c in cases if c.get("concentration") == key)["rows"]}
    ecc, power = conc("electronics-controls-and-communications"), conc("power")
    assert set(ecc) == {"EE-r4", "EE-r6", "EE-r7", "EE-r8"} and set(power) == {"EE-r9", "EE-r10", "EE-r11"}
    assert ecc["EE-r6"] == 15 and ecc["EE-r7"] >= 11 and ecc["EE-r8"] <= 4     # the General Curriculum's EE-r1 is not
    assert power["EE-r9"] == 12 and power["EE-r10"] >= 8 and power["EE-r11"] <= 4   # applied: not all its groups
    assert "ME 4435" not in {x for c in cases for g in c["groups"] for x in g["suggested"]}
    math = next(c for c in cases if c["major"] == "MATH")
    assert len([x for g in math["groups"] if g["id"] == "MATH-g17" for x in g["suggested"]]) == 7
    assert not [x for g in math["groups"] if g["id"] != "MATH-g17" for x in g["suggested"]]


def test_ge_that_does_not_fit(cases):
    """The numbers docs/report/limitations.md cites: GE units minus the room left after the suggestions."""
    short = {"artificial-intelligence-and-machine-learning": " AI", "electronics-controls-and-communications": " ECC",
             "power": " Power"}
    got = {c["major"] + short.get(c.get("concentration"), ""):
           max(0, c["ge"] - sum(max(0, t["cap"] - t["units"]) for t in c["terms"])) for c in cases}
    # STAT 36 before fix b (40 - 2 - 2); with List A planned as three courses a fifth term (STAT 4740, STAT 4790 and
    # the List B suggestions, 14 units) leaves 2 more units of room: 40 - 2 - 2 - 2 = 34.
    assert got == {"CS": 8, "CS AI": 12, "EE": 0, "MATH": 15, "STAT": 34, "EE ECC": 0, "EE Power": 0}


def test_unparsed_corequisite_blocks_a_suggestion(nodes):
    t = nodes["ME 4435"]["coreq"]
    assert sat(t, set(), 3) and not sat(t, set(), 3, strict=True)


def test_min_rows_with_no_max_are_not_overshot_without_need(cases, fill):
    """EE's 15-unit total and the CS 23-unit table row (min, no max) end exactly at their min: no overshoot."""
    for c in cases:
        for r in c["rows"]:
            if r["min"] is not None and r["max"] is None and r["id"] in ("EE-r1", "CS-r3"):
                assert r["value"] == r["min"], (c["label"], r["id"], r["value"])
