"""Polyratings per-course aggregates (prereq.analysis.polyratings).

Fixture tests always run. Tests that read the dump (data/raw/polyratings/professor-dump.json, gitignored; get it with
scripts/fetch_polyratings.py) skip when it is absent."""
import json
import math
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from prereq.analysis import polyratings as P
from prereq.analysis.choice import load_graph

ROOT = Path(__file__).resolve().parents[1]
HAVE_DUMP = (ROOT / P.DUMP).exists()
needs_dump = pytest.mark.skipif(not HAVE_DUMP, reason="Polyratings dump absent: run scripts/fetch_polyratings.py")

# ---------------------------------------------------------------- fixtures


def review(grade="A", rating=3, clear=3, diff=3, date="2024-05-01T08:00:00.000Z"):
    return {"grade": grade, "overallRating": rating, "presentsMaterialClearly": clear,
            "recognizesStudentDifficulties": diff, "postDate": date, "rating": "SECRET REVIEW TEXT",
            "gradeLevel": "Junior", "courseType": "Elective", "id": "r", "professor": "x"}


def prof(pid, reviews, avg=(9.0, 9.0, 9.0)):
    return {"id": pid, "firstName": "Ada", "lastName": f"Name{pid}", "department": "CSC",
            "overallRating": avg[0], "materialClear": avg[1], "studentDifficulties": avg[2],
            "numEvals": sum(len(v) for v in reviews.values()), "courses": sorted(reviews), "tags": {},
            "reviews": reviews}


# Quarter mapping, one case per rule:
#   CSC 101 -> CSC 1001                      one-to-one: counts
#   CSC 102 -> CSC 1002, CSC 1003            one-to-many: excluded
#   CSC 201, CSC 202 -> CSC 2000             merge: excluded, reported per quarter code
#   CPE 301, CSC 301 -> CSC 3001             one cross-listed quarter course: counts
#   CSC 401 -> CSC 4001; CSC 402 -> CSC 4001, CSC 4002   a split does not make CSC 4001 a merge: CSC 401 counts
#   CSC 501 -> []                            no semester equivalent
#   CSC 999                                  no mapping
QMAP = {"CSC 101": ["CSC 1001"], "CSC 102": ["CSC 1002", "CSC 1003"], "CSC 201": ["CSC 2000"],
        "CSC 202": ["CSC 2000"], "CPE 301": ["CSC 3001"], "CSC 301": ["CSC 3001"], "CSC 401": ["CSC 4001"],
        "CSC 402": ["CSC 4001", "CSC 4002"], "CSC 501": []}
GROUPS = {"CPE 301": "CPE 301", "CSC 301": "CPE 301"}
SCOPE = {c: ["CS"] for c in ["CSC 1001", "CSC 1002", "CSC 2000", "CSC 3001", "CSC 4001", "CSC 5000"]}
PER_MAJOR = {m: {"general": 0, "concentrations_only": 0, "total": 0} for m in P.MAJORS}
CANON = {"CPE 5000": "CSC 5000"}.get


def fixture_professors():
    return [
        prof("p1", {"CSC 101": [review("A", 4, 4, 4), review("B", 2, 2, 2)],
                    "CSC 102": [review()], "CSC 201": [review(), review()], "CSC 202": [review()],
                    "CPE 301": [review("C", 1, 1, 1)], "CSC 301": [review("A", 3, 3, 3)],
                    "CSC 401": [review()], "CSC 501": [review()], "CSC 999": [review()],
                    "CPE 5000": [review("N/A", 0, 0, 0, "Wed Mar 11 2026 01:13:11 GMT+0000 (Coordinated Universal Time)")]}),
        # every review equals the averages (copied); one has a fractional rating as well
        prof("p2", {"CSC 101": [review("A", 3.5, 3.25, 3.0, "2005-01-01T08:00:00.000Z")] * 2},
             avg=(3.5, 3.25, 3.0)),
        # fractional, not copied (a stale average)
        prof("p3", {"CSC 101": [review("F", 1.5, 2, 2, "2010-01-01T08:00:00.000Z")]}),
    ]


def fixture_result():
    return P.analyse(fixture_professors(), SCOPE, PER_MAJOR, QMAP, GROUPS, lambda c: CANON(c, c),
                     titles={"CSC 1001": "Intro"}, sources={q: "formerly" for q in QMAP})


# ---------------------------------------------------------------- mapping rules


def test_quarter_status_rules():
    st = P.quarter_status(QMAP, GROUPS)
    assert st["CSC 101"] == ("counted", ["CSC 1001"])
    assert st["CSC 102"][0] == "one_to_many"
    assert st["CSC 201"][0] == st["CSC 202"][0] == "merged"
    assert st["CPE 301"] == st["CSC 301"] == ("counted", ["CSC 3001"])      # cross-listed, not a merge
    assert st["CSC 401"] == ("counted", ["CSC 4001"])                       # CSC 402 is a split
    assert st["CSC 402"][0] == "one_to_many"
    assert st["CSC 501"] == ("no_equivalent", [])


def test_classify_semester_and_missing():
    st = P.quarter_status(QMAP, GROUPS)
    canon = lambda c: CANON(c, c)
    assert P.classify("CPE 5000", st, canon) == ("counted", ["CSC 5000"])
    assert P.classify("CSC 1001L", st, canon) == ("counted", ["CSC 1001L"])
    assert P.classify("CSC 999", st, canon) == ("missing", [])
    assert P.classify("CSC 1", st, canon) == ("missing", [])


def test_fixture_counts_and_exclusions():
    res = fixture_result()
    c, ex = res["courses"], res["summary"]["exclusions"]["all"]
    assert c["CSC 1001"]["variants"]["all"]["n_reviews"] == 5                # p1 x2, p2 x2, p3 x1
    assert c["CSC 3001"]["variants"]["all"]["n_reviews"] == 2
    assert c["CSC 4001"]["variants"]["all"]["n_reviews"] == 1
    assert c["CSC 5000"]["variants"]["all"]["n_reviews"] == 1                # semester code, canonicalised
    assert c["CSC 2000"]["variants"]["all"]["n_reviews"] == 0                # merged: not pooled
    assert c["CSC 1002"]["variants"]["all"]["n_reviews"] == 0                # one-to-many: not counted
    assert ex["one_to_many"]["CSC 102"]["reviews"] == 1 and ex["one_to_many_reviews"] == 1
    assert ex["one_to_many"]["CSC 102"]["in_scope_targets"] == ["CSC 1002"]
    assert ex["merged"]["CSC 2000"] == {"CSC 201": {"reviews": 2, "source": "formerly", "status": "merged"},
                                        "CSC 202": {"reviews": 1, "source": "formerly", "status": "merged"}}
    assert ex["merged_reviews"] == 3
    assert ex["no_equivalent_in_scope_subjects"]["reviews"] == 1
    assert ex["missing_in_scope_subjects"]["reviews"] == 1
    assert ex["counted_in_scope"] == 9
    assert sum(ex["all_reviews_by_status"].values()) == 15
    assert ex["all_reviews_by_status"] == {"counted": 9, "one_to_many": 1, "merged": 3, "no_equivalent": 1,
                                           "missing": 1}


def test_variants_copied_and_fractional():
    res = fixture_result()
    n = {v: res["courses"]["CSC 1001"]["variants"][v]["n_reviews"] for v in P.VARIANTS}
    assert n == {"all": 5, "excl_copied": 3, "excl_copied_or_fractional": 2, "recent": 2}
    cp = res["summary"]["copied"]
    assert cp["by_kind"] == {"copied": 2, "fractional_not_copied": 1, "whole_not_copied": 6}


def test_distinct_professors_and_years():
    y = fixture_result()["courses"]["CSC 1001"]["variants"]["all"]
    assert y["n_professors"] == 3
    assert (y["first_year"], y["last_year"], y["median_year"]) == (2005, 2024, 2010.0)
    assert P.post_year("Wed Mar 11 2026 01:13:11 GMT+0000 (Coordinated Universal Time)") == 2026
    with pytest.raises(ValueError):
        P.post_year("March 2026")


# ---------------------------------------------------------------- shrinkage


def test_shrink_formula():
    assert P.shrink(3, 5, 0.5) == pytest.approx((3 + 10 * 0.5) / 15)
    assert P.shrink(0, 0, 0.42) == pytest.approx(0.42)
    assert P.C == 10


def test_signals_use_per_signal_n_and_pool_prior():
    res = fixture_result()
    v = res["courses"]["CSC 5000"]["variants"]["all"]                       # one review, one professor: counts only
    pri = res["meta"]["priors"]["all"]
    assert v["n_graded"] == 0 and v["n_rated"] == 1 and v["values"] is False
    assert not set(v) & (VALUE_KEYS | {"grades"})
    # prior: pooled over every counted in-scope review (9: 8 letter grades, 5 of them A)
    assert pri["a_share"] == pytest.approx(5 / 8, abs=1e-4)
    ratings = [4, 2, 3.5, 3.5, 1.5, 1, 3, 3, 0]
    assert pri["student_rating"] == pytest.approx(sum(ratings) / len(ratings), abs=1e-4)
    w = res["courses"]["CSC 1001"]["variants"]["all"]                       # 2-2-1 over 3 professors: values
    assert w["values"] and w["a_share_shrunk"] == pytest.approx(P.shrink(3, 5, 5 / 8), abs=1e-4)
    assert w["mean_rating_shrunk"] == pytest.approx(P.shrink(14.5, 5, pri["student_rating"]), abs=1e-4)


# ---------------------------------------------------------------- determinism and privacy

ALLOWED_COURSE_KEYS = {"title", "majors", "variants"}
VALUE_KEYS = set(P.VALUE_KEYS)
SIGNAL_COUNT_KEYS = {"n_reviews", "n_professors", "first_year", "last_year", "median_year", "n_graded", "n_rated",
                     "values"}
ALLOWED_SIGNAL_KEYS = SIGNAL_COUNT_KEYS | VALUE_KEYS | {"grades"}
# dump fields that identify a professor or carry a review's own words
FORBIDDEN_KEYS = {"id", "professor", "prof", "firstName", "lastName", "name", "department", "tags", "rating",
                  "triple", "numEvals", "materialClear", "studentDifficulties", "overallRating"}


def keys_of(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield f"{path}.{k}"
            yield from keys_of(v, f"{path}.{k}")
    elif isinstance(o, list):
        for x in o:
            yield from keys_of(x, path)


DISPLAY_COUNT_KEYS = {"title", "majors", "groups", "n_reviews", "n_graded", "n_rated", "n_professors", "first_year",
                      "last_year", "shown", "shown_without_share_rule"}
DISPLAY_VALUE_KEYS = {"n_a", "a_share", "a_share_shrunk", "mean_rating", "mean_rating_shrunk",   # n_a gives the A-share
                      "grade_counts", "grade_mean", "grade_mean_shrunk", "grade_label"}


def check_display(d):
    """Not shown: counts only. Shown: passes the rule, so never one professor's numbers alone."""
    for c, x in d["courses"].items():
        if x["shown"]:
            assert set(x) == DISPLAY_COUNT_KEYS | DISPLAY_VALUE_KEYS, c
            assert x["n_graded"] >= P.SHOW_MIN_GRADED and x["n_professors"] >= P.SHOW_MIN_PROFESSORS, c
        else:
            assert set(x) == DISPLAY_COUNT_KEYS, c
    for k in keys_of(d):
        assert k.rsplit(".", 1)[1] not in FORBIDDEN_KEYS, k


def check_private(res, text, professors):
    for c in res["courses"].values():
        assert set(c) == ALLOWED_COURSE_KEYS
        for v in c["variants"].values():
            assert set(v) == (ALLOWED_SIGNAL_KEYS if v["values"] else SIGNAL_COUNT_KEYS)
    for k in keys_of(res):
        assert k.rsplit(".", 1)[1] not in FORBIDDEN_KEYS, k
    # A last name may also be an ordinary word: allowed only where the same word is in a course title or in the
    # report's fixed wording.
    words = set(re.findall(r"[A-Za-z]+", P.report_text(fixture_result())))
    words |= {w for c in res["courses"].values() for w in re.findall(r"[A-Za-z]+", c["title"] or "")}
    in_text = set(re.findall(r"[A-Za-z]+", text))
    for p in professors:
        assert p["id"] not in text
        assert f'{p["firstName"]} {p["lastName"]}' not in text
        parts = re.findall(r"[A-Za-z]+", p["lastName"])
        if parts and not set(parts) <= words:
            assert not set(parts) <= in_text or not re.search(rf"\b{re.escape(p['lastName'].strip())}\b", text), \
                p["lastName"]
        for rs in p["reviews"].values():
            for r in rs:
                t = (r.get("rating") or "").strip()
                assert len(t) < 40 or t not in text


def test_fixture_deterministic_and_private():
    a = P.dump_json(fixture_result())
    b = P.dump_json(fixture_result())
    assert a == b
    assert P.report_text(fixture_result()) == P.report_text(fixture_result())
    res = json.loads(a)
    check_private(res, a + P.report_text(res), fixture_professors())
    assert "SECRET REVIEW TEXT" not in a and "Ada" not in a


@needs_dump
def test_outputs_match_fresh_run_and_are_private(monkeypatch):
    monkeypatch.chdir(ROOT)
    first, second = P.build(), P.build()
    j1, d1 = P.electives_json(first), P.display_json(first)
    assert j1 == P.electives_json(second) and d1 == P.display_json(second)
    assert (ROOT / P.OUT_JSON).read_text(encoding="utf-8") == j1, "rerun prereq.analysis.polyratings"
    assert (ROOT / P.OUT_DISPLAY).read_text(encoding="utf-8") == d1, "rerun prereq.analysis.polyratings"
    md = P.report_text(first)
    assert (ROOT / P.OUT_MD).read_text(encoding="utf-8") == md
    professors = json.loads((ROOT / P.DUMP).read_text(encoding="utf-8"))
    check_private(json.loads(j1), j1 + d1 + md, professors)
    check_display(json.loads(d1))


# ---------------------------------------------------------------- inputs, scope, licence


def test_mapping_matches_q2s_for_csc_and_math(monkeypatch):
    monkeypatch.chdir(ROOT)
    g = load_graph(P.SEM_GRAPH)
    rows = json.loads(P.SEM_ROWS.read_text(encoding="utf-8"))
    qm = P.quarter_mapping(rows, g, json.loads(P.OFFICIAL.read_text(encoding="utf-8")))
    al = json.loads(Path("data/processed/q2s.json").read_text(encoding="utf-8"))["alignment"]
    assert {q: qm[q] for q in al["aligned"]} == {q: (sorted(t), al["provenance"][q]) for q, t in al["aligned"].items()}


def test_cross_listed_quarter_codes_are_one_course(monkeypatch):
    monkeypatch.chdir(ROOT)
    rows = json.loads(P.SEM_ROWS.read_text(encoding="utf-8"))
    groups = P.quarter_alias_groups(rows, P.quarter_crosslistings())
    assert groups["CPE 357"] == groups["CSC 357"]
    assert groups["HNRS 241"] == groups["MATH 241"]
    assert "CSC 248" not in groups                                           # not marked cross-listed anywhere


def test_scope_from_elective_groups(monkeypatch):
    monkeypatch.chdir(ROOT)
    programs = json.loads(P.PROGRAMS.read_text(encoding="utf-8"))
    scope, per_major = P.elective_scope(programs)
    assert set(per_major) == set(P.MAJORS)
    for major, x in per_major.items():
        assert x["total"] == sum(1 for c in scope if major in scope[c])
    assert per_major["CPE"]["general"] == 0 and per_major["CPE"]["total"] > 0   # CPE electives are in concentrations
    required = {c for m in P.MAJORS for g in programs[m]["groups"] if not g.get("elective") for o in g["options"]
                for c in o}
    assert "CSC 3445" in scope and "CSC 1000" not in scope and "CSC 1000" in required


def test_pin_matches_fetch_script():
    text = (ROOT / "scripts/fetch_polyratings.py").read_text(encoding="utf-8")
    assert f'SHA = "{P.SHA}"' in text
    assert f'"professor-dump.json": ("{P.DUMP_BLOB}"' in text
    source = (ROOT / "data/raw/polyratings/SOURCE.md").read_text(encoding="utf-8")
    assert P.SHA in source and "AGPL-3.0" in source


def test_licence_and_notice():
    lic = (ROOT / P.OUT_DIR / "LICENSE").read_text(encoding="utf-8")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in lic and "Version 3" in lic
    notice = (ROOT / P.OUT_DIR / "NOTICE").read_text(encoding="utf-8")
    assert P.SHA in notice and "https://github.com/Polyratings/polyratings-data" in notice
    assert notice == P.NOTICE


# Words that never describe a course here (stage 2 rule for the UI, the planner's data file and these tests'
# expected strings). Built from parts so that no expected string in this file contains them.
BANNED = re.compile(r"\b(" + "|".join(["diffi" + "culty", "diffi" + "cult", "ea" + "sy", "ha" + "rd"]) + r")\b", re.I)
# The one exception (stage 3): the label by reported grades, as the value of a course's `grade_label` key and nowhere
# else in the files (the page shows it as "<label> by reported grades": tests/e2e/test_user_flow.py).
LABEL_VALUE = re.compile(r'"grade_label": ?"(' + "|".join(P.LABEL_NAMES) + ')"')


def without_label_values(text):
    return LABEL_VALUE.sub("", text)


def test_banned_pattern_works():
    assert BANNED.search("a Diffi" + "cult course") and BANNED.search("ha" + "rd")
    assert not BANNED.search("Computer Hardware Engineering") and not BANNED.search("Eastern")
    assert not BANNED.search(without_label_values('{"grade_label": "' + "Ea" + 'sy", "grade_label":"' + "Ha" + 'rd"}'))
    assert BANNED.search(without_label_values('{"label": "' + "Ea" + 'sy"}'))         # any other key still fails
    assert BANNED.search(without_label_values('{"grade_label": "' + "Ha" + 'rd course"}'))


def test_no_banned_wording_in_outputs():
    """No output calls a number by those words except the label value itself: the report, NOTICE and electives.json
    not at all, display.json and the planner's data file only as `grade_label` values."""
    for path in [P.OUT_MD, P.OUT_DIR / "NOTICE", P.OUT_JSON]:
        text = (ROOT / path).read_text(encoding="utf-8")
        assert not BANNED.search(text), (path, BANNED.search(text))
    for path in [P.OUT_DISPLAY, P.OUT_WEB]:
        text = without_label_values((ROOT / path).read_text(encoding="utf-8"))
        assert not BANNED.search(text), (path, BANNED.search(text))


# ---------------------------------------------------------------- stage 1b: era, display threshold, audit, groups


def rv(year, grade, prof="p1"):
    return {"year": year, "grade": grade, "prof": prof}


def spread(rs):
    """The same reviews, alternating between two professors (passes the privacy rule)."""
    return [dict(r, prof=f"p{i % 2}") for i, r in enumerate(rs)]


def test_era_split_boundary():
    before, after = P.era_split([rv(2020, "A"), rv(2021, "B"), rv(2022, "C"), rv(2026, "A")])
    assert [r["year"] for r in before] == [2020, 2021] and [r["year"] for r in after] == [2022, 2026]
    assert P.ERA_YEAR == 2022


def test_era_report_counts_only_letter_grades_and_needs_both_periods():
    by_course = {c: spread(rs) for c, rs in {
        # before: 10 letter grades, 4 A (N/A not counted); after: 10, 8 A  -> rose by 0.4
        "X 1000": [rv(2010, "A")] * 4 + [rv(2010, "B")] * 6 + [rv(2010, "N/A")] * 5
                  + [rv(2023, "A")] * 8 + [rv(2023, "C")] * 2,
        # before 10 (5 A), after 10 (3 A) -> fell by 0.2
        "Y 1000": [rv(2005, "A")] * 5 + [rv(2005, "B")] * 5 + [rv(2024, "A")] * 3 + [rv(2024, "F")] * 7,
        # same share both periods
        "Z 1000": [rv(2001, "A")] * 5 + [rv(2001, "B")] * 5 + [rv(2025, "A")] * 5 + [rv(2025, "B")] * 5,
        # only 9 letter grades after 2022 (one CR): left out
        "W 1000": [rv(2001, "A")] * 10 + [rv(2025, "A")] * 9 + [rv(2025, "CR")],
    }.items()}
    # one professor before 2022: qualifies, but no values and not in the statistics
    by_course["V 1000"] = [rv(2001, "A", "p9")] * 10 + spread([rv(2025, "A")] * 10)
    e = P.era_report(by_course)
    assert e["n_qualifying"] == 4 and e["n_courses"] == 3
    assert e["courses"]["V 1000"] == {"before": {"n_graded": 10}, "after": {"n_graded": 10}, "values": False}
    del by_course["V 1000"]
    e = P.era_report(by_course)
    assert sorted(e["courses"]) == ["X 1000", "Y 1000", "Z 1000"]
    assert e["courses"]["X 1000"] == {"before": {"n_graded": 10, "a_share": 0.4},
                                      "after": {"n_graded": 10, "a_share": 0.8}, "values": True}
    assert (e["rose"], e["fell"], e["same"]) == (1, 1, 1)
    assert e["mean_difference"] == pytest.approx((0.4 - 0.2 + 0) / 3, abs=1e-4)
    # before: X .4, Y .5, Z .5 ; after: X .8, Y .3, Z .5  -> ranks (1, 2.5, 2.5) vs (3, 1, 2)
    assert e["spearman"] == pytest.approx(P.spearman([0.4, 0.5, 0.5], [0.8, 0.3, 0.5]), abs=1e-4)
    assert e["spearman"] < 0
    assert P.era_report({})["spearman"] is None and P.era_report({})["mean_difference"] is None


def test_display_threshold():
    two_profs = [rv(2024, "A", "p1")] * 4 + [rv(2024, "B", "p2")]
    assert P.passes_threshold(two_profs)
    assert not P.passes_threshold([rv(2024, "A", "p1")] * 9)                  # one professor
    assert not P.passes_threshold(two_profs[:4] + [rv(2024, "N/A", "p2")])     # 4 letter grades; N/A's professor not counted
    assert not P.passes_threshold([rv(2024, "A", "p1")] * 3 + [rv(2024, "B", "p2")])  # 4 letter grades
    scope = {"A 1000": ["CS", "SE"], "B 1000": ["CS"], "C 1000": ["EE"]}
    by_course = {
        "A 1000": two_profs,                                                    # passes 2022+ and all years
        "B 1000": [rv(2010, "A", "p1")] * 3 + [rv(2024, "A", "p2")] * 2,        # passes only all years
        "C 1000": [rv(2010, "A", "p1")],
    }
    t = P.threshold_report(by_course, scope)
    assert t["courses"] == {"from_2022": ["A 1000"], "all_years": ["A 1000", "B 1000"]}
    assert t["per_major"]["CS"] == {"courses": 2, "from_2022": 1, "all_years": 2}
    assert t["per_major"]["SE"] == {"courses": 1, "from_2022": 1, "all_years": 1}
    assert t["per_major"]["EE"] == {"courses": 1, "from_2022": 0, "all_years": 0}
    assert t["per_major"]["ME"] == {"courses": 0, "from_2022": 0, "all_years": 0}


def test_threshold_and_era_in_fixture_result():
    res = fixture_result()
    t = res["summary"]["display_threshold"]["all"]
    # CSC 1001 has 5 letter grades from 3 professors over all years, 1 of them from 2022 on
    assert "CSC 1001" in t["courses"]["all_years"] and "CSC 1001" not in t["courses"]["from_2022"]
    assert res["summary"]["era"]["all"]["n_courses"] == 0


def test_zero_review_audit_reasons():
    source_maps = {"official": {"CSC 300": ["CSC 3000"], "CSC 600": ["CSC 6000", "CSC 6000L"]},
                   "formerly": {"CSC 301": ["CSC 3001"], "CSC 500": ["CSC 5001"], "CSC 501": ["CSC 5001"]},
                   "req-text": {"CSC 300": ["CSC 3001", "CSC 3000"], "CSC 400": ["CSC 4000"]}}
    qmap = {q: t for q, (t, _) in P.consolidate(source_maps).items()}
    assert qmap["CSC 300"] == ["CSC 3000"]                                      # official comes first
    st = P.quarter_status(qmap, {})
    n_all = {"CSC 3001": 0, "CSC 4000": 0, "CSC 5001": 0, "CSC 6000L": 0, "CSC 7000": 0, "CSC 3000": 4,
             "MATH 9000": 0}
    counts = {"CSC 300": 4, "CSC 301": 0, "CSC 500": 6, "CSC 600": 3}
    a = P.zero_review_audit(n_all, source_maps, st, counts, {"CSC 3001": "T"})
    assert sorted(a) == ["CSC 3001", "CSC 4000", "CSC 5001", "CSC 6000L", "CSC 7000"]   # MATH not audited
    assert a["CSC 3001"]["why"] == "reviews excluded: counted for CSC 3000"
    assert a["CSC 3001"]["predecessors"]["CSC 300"]["sources"] == {"req-text": ["CSC 3001", "CSC 3000"]}
    assert a["CSC 3001"]["predecessors"]["CSC 301"] == {
        "sources": {"formerly": ["CSC 3001"]}, "dump_reviews": 0, "status": "counted",
        "consolidated_targets": ["CSC 3001"]}
    assert a["CSC 4000"]["why"] == "predecessors have no reviews in the dump"
    assert a["CSC 5001"]["why"] == "reviews excluded: merged"
    assert a["CSC 6000L"]["why"] == "reviews excluded: one_to_many"
    assert a["CSC 7000"] == {"title": None, "predecessors": {}, "why": "no predecessor found"}
    # a merge into another course names it
    st2 = P.quarter_status({"CSC 800": ["CSC 8000"], "CSC 801": ["CSC 8000"]}, {})
    b = P.zero_review_audit({"CSC 8001": 0}, {"formerly": {"CSC 800": ["CSC 8001"]}}, st2, {"CSC 800": 2}, {})
    assert b["CSC 8001"]["predecessors"]["CSC 800"]["status"] == "merged into CSC 8000"


def test_elective_groups_listing(monkeypatch):
    monkeypatch.chdir(ROOT)
    programs = json.loads(P.PROGRAMS.read_text(encoding="utf-8"))
    groups = P.elective_groups(programs)
    scope, _ = P.elective_scope(programs)
    by_id = {g["group"]: g for g in groups}
    assert by_id["CS-g24"]["label"] == "Technical Electives" and by_id["CS-g24"]["where"] == "major groups"
    assert by_id["CPE-security-g5"]["where"] == "Security"
    assert all(sum(g["subjects"].values()) == g["courses"] for g in groups)
    # the kept groups cover the scope exactly; dropped groups are the "External" ones
    assert {c for g in groups if g["kept"] for c in g["codes"]} == set(scope)
    dropped = [g for g in groups if not g["kept"]]
    assert dropped and all("external" in g["label"].lower() for g in dropped)
    assert all("external" not in g["label"].lower() for g in groups if g["kept"])
    assert by_id["CS-g25"]["kept"] is False and by_id["CS-g24"]["kept"] is True
    assert {g["major"] for g in groups} == set(P.MAJORS)


# ---------------------------------------------------------------- stage 1c: scope filter, corrections, display set


def test_kept_group_drops_external_any_case():
    assert P.kept_group({"elective": True, "label": "Technical Electives"})
    assert not P.kept_group({"elective": True, "label": "Approved External Electives"})
    assert not P.kept_group({"elective": True, "label": "EXTERNAL electives"})
    assert not P.kept_group({"elective": False, "label": "Technical Electives"})


def test_correction_formerly_over_official():
    maps = {"official": {"CSC 323": ["CSC 3201"], "CSC 101": ["CSC 1001"], "BIO 213": []},
            "formerly": {"CSC 323": ["CSC 3203"], "CSC 101": ["CSC 1001", "CSC 1002"], "BIO 213": ["BIO 2213"]},
            "req-text": {}}
    qmap, src, weak, changes = P.corrected_mapping(maps)
    assert qmap["CSC 323"] == ["CSC 3203"] and src["CSC 323"] == "formerly"        # no shared target
    assert qmap["BIO 213"] == ["BIO 2213"]                                         # official "no equivalent"
    assert qmap["CSC 101"] == ["CSC 1001"] and src["CSC 101"] == "official"        # they share CSC 1001: official kept
    assert [(c["code"], c["rule"]) for c in changes] == [("BIO 213", "formerly-over-official"),
                                                         ("CSC 323", "formerly-over-official")]


def test_correction_lecture_lab():
    maps = {"official": {"CSC 202": ["CSC 2001", "CSC 2001L"], "EE 241": ["EE 2115L", "EE 2241"]},
            "formerly": {}, "req-text": {}}
    qmap, _, _, changes = P.corrected_mapping(maps)
    assert qmap["CSC 202"] == ["CSC 2001"]
    assert qmap["EE 241"] == ["EE 2115L", "EE 2241"]                               # EE 2115 not a target: lab kept
    assert changes == [{"code": "CSC 202", "before": ["CSC 2001", "CSC 2001L"], "after": ["CSC 2001"],
                        "rule": "lecture-lab"}]


def test_correction_requirement_text_makes_no_merge():
    maps = {"official": {"CHEM 124": ["CHEM 1120"], "CSC 308": ["CSC 3100"], "CSC 309": ["CSC 3100"]},
            "formerly": {"EE 255": ["EE 3255"]},
            "req-text": {"EE 225": ["EE 3255"], "CHEM 111": ["CHEM 1120"], "CHEM 127": ["CHEM 1120"],
                         "GEOL 301": ["GEOL 2240"], "X 101": ["X 1000"], "X 102": ["X 1000"]}}
    qmap, _, weak, _ = P.corrected_mapping(maps)
    assert weak == {"EE 225", "CHEM 111", "CHEM 127", "GEOL 301", "X 101", "X 102"}
    st = P.quarter_status(qmap, {}, weak)
    assert st["EE 255"] == ("counted", ["EE 3255"]) and st["EE 225"][0] == "merged"
    assert st["CHEM 124"] == ("counted", ["CHEM 1120"])
    assert st["CHEM 111"][0] == st["CHEM 127"][0] == "merged"                       # excluded, not pooled
    assert st["GEOL 301"] == ("counted", ["GEOL 2240"])                           # its course's only predecessor
    assert st["CSC 308"][0] == st["CSC 309"][0] == "merged"                       # two strong codes: still a merge
    assert st["X 101"][0] == st["X 102"][0] == "merged"                           # weak codes alone still merge
    assert P.quarter_status(qmap, {})["EE 255"][0] == "merged"                     # without the rule


def test_correction_report_rules_and_follow_on():
    raw = {"CSC 321": ["CSC 3201"], "CSC 323": ["CSC 3201"], "EE 255": ["EE 3255"], "EE 225": ["EE 3255"]}
    maps = {"official": {"CSC 321": ["CSC 3201"], "CSC 323": ["CSC 3201"]}, "formerly": {"CSC 323": ["CSC 3203"],
            "EE 255": ["EE 3255"]}, "req-text": {"EE 225": ["EE 3255"]}}
    qmap, _, weak, changes = P.corrected_mapping(maps)
    assert {q: t for q, (t, _) in P.consolidate(maps).items()} == raw
    rep = P.correction_report(raw, qmap, {}, weak, changes, {"CSC 321": 4, "CSC 323": 3, "EE 255": 52},
                              {"CSC 3201", "CSC 3203", "EE 3255"})
    rules = {q: r["rules"] for q, r in rep["codes"].items()}
    assert rules == {"CSC 321": ["follows from another change"], "CSC 323": ["formerly-over-official"],
                     "EE 255": ["requirement-text-no-merge"]}
    assert rep["by_rule"]["requirement-text-no-merge"]["reviews_into_scope"] == 52
    assert rep["by_rule"]["formerly-over-official"]["reviews_into_scope"] == 3


def test_recent_set():
    assert P.in_variant({"year": 2022, "copied": False, "fractional": False}, "recent")
    assert not P.in_variant({"year": 2021, "copied": False, "fractional": False}, "recent")
    assert not P.in_variant({"year": 2025, "copied": True, "fractional": False}, "recent")
    assert not P.in_variant({"year": 2025, "copied": False, "fractional": True}, "recent")


def test_display_report_counts_only_when_not_shown():
    by_course = {"A 1000": [dict(rv(2024, "A", "p1"), rating=4)] * 7 + [dict(rv(2025, "B", "p2"), rating=2)] * 3,
                 "B 1000": [dict(rv(2024, "A", "p1"), rating=4)] * 9 + [dict(rv(2025, "B", "p2"), rating=2)]}
    scope = {"A 1000": ["CS"], "B 1000": ["CS"], "C 1000": ["EE"]}
    groups = [{"major": "CS", "group": "CS-g1", "label": "Technical Electives", "where": "major groups",
               "kept": True, "codes": ["A 1000", "B 1000"]},
              {"major": "CS", "group": "CS-g2", "label": "External", "where": "major groups", "kept": False,
               "codes": ["C 1000"]}]
    d = P.display_report(by_course, scope, groups, {"a_share": 0.5, "student_rating": 3.0}, {})
    check_display(d)
    a, b = d["courses"]["A 1000"], d["courses"]["B 1000"]
    assert a["shown"] and a["n_graded"] == 10 and a["n_professors"] == 2 and a["groups"] == ["CS-g1"]
    assert a["a_share"] == 0.7 and a["a_share_shrunk"] == pytest.approx(P.shrink(7, 10, 0.5), abs=1e-4)
    assert a["mean_rating_shrunk"] == pytest.approx(P.shrink(34, 10, 3.0), abs=1e-4)
    assert (a["first_year"], a["last_year"]) == (2024, 2025)
    # 9-1: two professors and 5+ letter grades (shown before the share rule), but fails it
    assert b["shown_without_share_rule"] and not b["shown"]
    assert not set(b) & DISPLAY_VALUE_KEYS and b["n_professors"] == 2
    assert d["courses"]["C 1000"]["groups"] == []
    assert d["coverage"]["per_major"]["CS"] == {"courses": 2, "shown": 1, "shown_without_share_rule": 2}
    assert d["coverage"]["per_group"] == [{"major": "CS", "group": "CS-g1", "label": "Technical Electives",
                                           "where": "major groups", "courses": 2, "shown": 1}]
    assert d["meta"]["C"] == 10 and d["meta"]["priors"] == {"a_share": 0.5, "student_rating": 3.0}
    # label by reported grades: shown courses only; prior over the shown courses' letter grades only (not B 1000's)
    assert a["grade_counts"] == {"A": 7, "B": 3, "C": 0, "D": 0, "F": 0} and a["grade_mean"] == 3.7
    assert d["meta"]["grade_prior"] == {"points": 37, "n": 10, "mean": 3.7}
    assert a["grade_mean_shrunk"] == 3.7 and a["grade_label"] == "Easy"
    assert d["meta"]["grade_labels"] == P.GRADE_LABELS and d["meta"]["period"] == "2022-2025"


def test_q2s_outputs_unchanged():
    """The correction layer lives in polyratings.py only: q2s.json's values, the quarter mapping and
    embed_mapping.json match git HEAD. q2s.json is compared as values: its "floats" follow the iteration order of
    a set of course codes, which changes with Python's hash seed from run to run. q2s.py itself is not pinned:
    fix b gave CPM.chosen the rule for a group that needs several options (choice.sticky_set)."""
    import json
    import subprocess
    for path in ["data/processed/q2s.json", "src/prereq/graph/quarter.py", "data/processed/embed_mapping.json"]:
        try:
            head = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            pytest.skip("not a git checkout")
        now = (ROOT / path).read_bytes()
        assert (json.loads(now) == json.loads(head)) if path.endswith("q2s.json") else now == head, path


# ---------------------------------------------------------------- stage 1d: one privacy rule for every output


def reviews_by_prof(counts):
    return [rv(2024, "A", f"p{i}") for i, n in enumerate(counts) for _ in range(n)]


def test_privacy_rule_fixtures():
    assert P.MAX_PROFESSOR_SHARE == 0.75 and P.MIN_PROFESSORS == 2
    assert not P.values_allowed(reviews_by_prof([9, 1]))          # top professor 90%
    assert P.values_allowed(reviews_by_prof([7, 3]))              # 70%
    assert not P.values_allowed(reviews_by_prof([12]))            # one professor
    assert P.values_allowed(reviews_by_prof([3, 1]))              # exactly 75%: passes
    assert not P.values_allowed(reviews_by_prof([4, 1]))          # 80%
    assert P.values_allowed(reviews_by_prof([1, 1]))


def test_course_signals_follow_the_rule():
    pri = {"a_share": 0.5, "student_rating": 3.0}
    for counts, ok in [([9, 1], False), ([7, 3], True), ([5], False)]:
        rs = [dict(r, rating=3) for r in reviews_by_prof(counts)]
        sig = P.course_signals(rs, pri)
        assert sig["values"] is ok
        assert bool(set(sig) & (VALUE_KEYS | {"grades"})) is ok
        assert sig["n_reviews"] == sum(counts) and sig["n_professors"] == len(counts)
    assert P.course_signals([], pri)["values"] is False
    assert P.shown_rule([dict(r, grade="N/A") for r in reviews_by_prof([3, 3])]) is False   # no letter grades
    assert P.shown_rule(reviews_by_prof([3, 2])) and not P.shown_rule(reviews_by_prof([3, 1]))  # 4 graded


def check_rule_in_outputs(electives, display, md):
    """No course failing the rule carries a value key, in any output; the report shows "-" for it."""
    failing = defaultdict(set)
    for c, x in electives["courses"].items():
        for v, y in x["variants"].items():
            if not y["values"]:
                assert not set(y) & (VALUE_KEYS | {"grades"}), (c, v)
                failing[v].add(c)
            else:
                assert y["n_professors"] >= P.MIN_PROFESSORS
    for v, e in electives["summary"]["era"].items():
        for c, row in e["courses"].items():
            if not row["values"]:
                assert "a_share" not in row["before"] and "a_share" not in row["after"], (c, v)
    for c, x in display["courses"].items():
        if not x["shown"]:
            assert not set(x) & DISPLAY_VALUE_KEYS, c
    assert display["meta"]["max_professor_share"] == electives["meta"]["max_professor_share"] == 0.75
    # report: the course table cells (n, A-share shrunk, rating shrunk per set) are "-" for a failing set
    section = md.split("\n## Courses\n", 1)[1]
    variants = list(P.VARIANTS)
    checked = 0
    for line in section.splitlines():
        cells = [x.strip() for x in line.strip("|").split("|")]
        if len(cells) != 2 + 3 * len(variants) or cells[0] not in electives["courses"]:
            continue
        checked += 1
        for i, v in enumerate(variants):
            if cells[0] in failing[v]:
                assert cells[3 + 3 * i] == cells[4 + 3 * i] == "-", (cells[0], v)
    assert checked == len(electives["courses"]), checked
    # report: shown courses only in the shown lists
    shown_part = md.split("### Shown courses by major", 1)[1].split("\n## ", 1)[0]
    for code in re.findall(r"^\| ([A-Z]{2,5} \d{4}[A-Z]?) \|", shown_part, re.M):
        assert display["courses"][code]["shown"], code


def test_rule_in_fixture_outputs():
    res = fixture_result()
    e = json.loads(P.electives_json(res))
    check_rule_in_outputs(e, json.loads(P.display_json(res)), P.report_text(res))
    assert e["courses"]["CSC 3001"]["variants"]["all"]["values"] is False       # both reviews from p1
    assert e["courses"]["CSC 1001"]["variants"]["all"]["values"] is True        # 2-2-1


@needs_dump
def test_rule_in_every_output_file(monkeypatch):
    """Recompute every course's verdict from the dump, independently of course_signals, and check the files."""
    monkeypatch.chdir(ROOT)
    electives = json.loads(P.OUT_JSON.read_text(encoding="utf-8"))
    display = json.loads(P.OUT_DISPLAY.read_text(encoding="utf-8"))
    check_rule_in_outputs(electives, display, P.OUT_MD.read_text(encoding="utf-8"))
    rows = json.loads(P.SEM_ROWS.read_text(encoding="utf-8"))
    graph = load_graph(P.SEM_GRAPH)
    qmap, _, weak, _ = P.corrected_mapping(
        P.mapping_sources(rows, graph, json.loads(P.OFFICIAL.read_text(encoding="utf-8"))))
    qstatus = P.quarter_status(qmap, P.quarter_alias_groups(rows, P.quarter_crosslistings()), weak)
    canon = P.semester_canon(rows, graph)
    scope = set(electives["courses"])
    per_course = defaultdict(lambda: defaultdict(Counter))
    for r in P.reviews_of(json.loads(P.DUMP.read_text(encoding="utf-8"))):
        status, targets = P.classify(r["code"], qstatus, canon)
        if status == "counted" and targets[0] in scope:
            for v in P.VARIANTS:
                if P.in_variant(r, v):
                    per_course[targets[0]][v][r["prof"]] += 1
    for c, x in electives["courses"].items():
        for v, y in x["variants"].items():
            profs = per_course[c][v]
            ok = len(profs) >= 2 and max(profs.values()) / sum(profs.values()) <= 0.75 if profs else False
            assert y["values"] is ok, (c, v)
            if v == P.DISPLAY_SET:
                assert display["courses"][c]["shown"] is (ok and y["n_graded"] >= 5), c


# ---------------------------------------------------------------- stage 2: the planner's data file


def web_payload(text):
    return json.loads(text.split("window.POLYRATINGS = ", 1)[1].rstrip().rstrip(";"))


def test_web_js_keeps_shown_courses_and_web_keys_only():
    display = {"courses": {
        "A 1000": {"shown": True, "n_reviews": 10, "n_graded": 8, "n_a": 4, "n_rated": 10, "mean_rating": 3.1,
                   "n_professors": 3, "first_year": 2023, "last_year": 2026, "a_share_shrunk": 0.55, "a_share": 0.5,
                   "mean_rating_shrunk": 3.0, "majors": ["CS"], "groups": ["CS-g24"], "title": "T"},
        "B 1000": {"shown": False, "n_reviews": 3, "n_graded": 3, "n_rated": 3, "n_professors": 1,
                   "first_year": 2024, "last_year": 2024, "majors": ["CS"], "groups": [], "title": "U"}},
        "meta": {"grade_labels": P.GRADE_LABELS, "grade_prior": {"points": 30, "n": 9, "mean": 3.3333},
                 "period": "2022-2026"}}
    display["courses"]["A 1000"].update({"grade_counts": {"A": 4, "B": 4, "C": 0, "D": 0, "F": 0},
                                         "grade_mean": 3.5, "grade_mean_shrunk": 3.4, "grade_label": "Medium"})
    text = P.web_js(display)
    data = web_payload(text)
    assert list(data["courses"]) == ["A 1000"]
    assert set(data["courses"]["A 1000"]) == set(P.WEB_KEYS)
    assert set(data) == {"commit", "licence_url", "source", "courses", "grade_labels", "grade_prior", "period"}
    assert data["grade_prior"] == {"points": 30, "n": 9} and data["grade_labels"] == P.GRADE_LABELS
    assert text == P.web_js(display)


def test_web_data_file_matches_display(monkeypatch):
    monkeypatch.chdir(ROOT)
    display = json.loads(P.OUT_DISPLAY.read_text(encoding="utf-8"))
    text = P.OUT_WEB.read_text(encoding="utf-8")
    assert text == P.web_js(display), "rerun prereq.analysis.polyratings"
    head = "".join(line for line in text.splitlines() if line.startswith("//"))
    for part in ["https://polyratings.dev", P.SHA, "AGPL-3.0", "data/processed/polyratings/NOTICE"]:
        assert part in head, part
    data = web_payload(text)
    shown = {c for c, x in display["courses"].items() if x["shown"]}
    assert set(data["courses"]) == shown and shown                              # no course that is not shown
    for c, x in data["courses"].items():
        assert set(x) == set(P.WEB_KEYS), c                                     # and no other keys
        assert all(x[k] == display["courses"][c][k] for k in P.WEB_KEYS), c
        assert x["n_professors"] >= P.MIN_PROFESSORS and x["n_graded"] >= P.SHOW_MIN_GRADED
    assert data["licence_url"].endswith(f"/{P.SHA}/LICENSE")
    assert not BANNED.search(without_label_values(text))
    assert data["grade_labels"] == display["meta"]["grade_labels"] == P.GRADE_LABELS
    assert '<script src="polyratings_data.js"></script>' in Path("web/index.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------- stage 3: label by reported grades


def test_letter_mapping():
    assert P.GRADE_LABELS["points"] == {"A": 4, "B": 3, "C": 2, "D": 1, "F": 0}
    for g, want in [("A", "A"), ("A-", "A"), ("A+", "A"), ("B+", "B"), ("b-", "B"), (" C ", "C"), ("D", "D"),
                    ("F", "F"), ("F+", "F")]:
        assert P.letter(g) == want, g
    for g in ["CR", "NC", "W", "N/A", "", "E", "A++", "P", None, 4]:
        assert P.letter(g) is None, g


def test_non_letter_grades_are_left_out_and_counted():
    rs = [{"grade": g} for g in ["A", "A-", "B+", "C", "F", "CR", "NC", "W", "N/A", None]]
    counts, other = P.grade_counts(rs)
    assert counts == {"A": 2, "B": 1, "C": 1, "D": 0, "F": 1} and other == 5
    assert P.grade_points(counts) == (4 + 4 + 3 + 2 + 0, 5)


def test_grade_shrink_formula():
    counts = {"A": 3, "B": 1, "C": 0, "D": 0, "F": 1}                       # 15 points, 5 grades
    assert P.grade_shrunk(counts, 70, 20) == pytest.approx((15 + 10 * 3.5) / (5 + 10))
    assert P.grade_shrunk({"A": 0, "B": 0, "C": 0, "D": 0, "F": 0}, 70, 20) == 3.5   # no grades: the prior
    big = {"A": 1000, "B": 0, "C": 0, "D": 0, "F": 0}
    assert P.grade_shrunk(big, 70, 20) == pytest.approx(4.0, abs=0.01)       # many grades: near the raw mean
    assert P.GRADE_LABELS["C"] == 10


def test_cutoff_boundaries():
    up, lo = P.GRADE_LABELS["upper"], P.GRADE_LABELS["lower"]
    assert (up, lo) == (3.59, 3.30)
    assert P.grade_label(up) == "Easy"                                       # exactly X: Easy
    assert P.grade_label(math.nextafter(up, 0)) == "Medium"
    assert P.grade_label(lo) == "Medium"                                     # exactly Y: not Hard
    assert P.grade_label(math.nextafter(lo, 0)) == "Hard"
    assert P.grade_label(4.0) == "Easy" and P.grade_label(0.0) == "Hard" and P.grade_label(3.45) == "Medium"


@needs_dump
def test_labels_recomputed_from_the_dump_counts(monkeypatch):
    """display.json's labels: the prior over every letter grade of the shown courses, then the rule per course."""
    monkeypatch.chdir(ROOT)
    d = json.loads(P.OUT_DISPLAY.read_text(encoding="utf-8"))
    shown = {c: x for c, x in d["courses"].items() if x["shown"]}
    pts = sum(sum(P.GRADE_LABELS["points"][g] * k for g, k in x["grade_counts"].items()) for x in shown.values())
    n = sum(sum(x["grade_counts"].values()) for x in shown.values())
    assert d["meta"]["grade_prior"] == {"points": pts, "n": n, "mean": round(pts / n, 4)}
    for c, x in shown.items():
        s = P.grade_shrunk(x["grade_counts"], pts, n)
        assert x["grade_mean_shrunk"] == round(s, 4) and x["grade_label"] == P.grade_label(s), c
    assert not any("grade_label" in x for x in d["courses"].values() if not x["shown"])


def node_labels(values=()):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    run = subprocess.run(["node", "tests/poly_labels_check.mjs", json.dumps(list(values))], cwd=ROOT,
                         capture_output=True, text=True, check=True)
    return json.loads(run.stdout)


def test_python_and_planner_labels_agree_for_every_course():
    """The planner's polyGrade (web/index.html) on the data file gives the export's label, and the same shrunk mean
    to the last bit, for every course with data."""
    out = node_labels()
    display = json.loads((ROOT / P.OUT_DISPLAY).read_text(encoding="utf-8"))
    m = display["meta"]["grade_prior"]
    shown = {c: x for c, x in display["courses"].items() if x["shown"]}
    assert set(out["courses"]) == set(shown) and shown
    for c, x in shown.items():
        js = out["courses"][c]
        assert js["label"] == x["grade_label"], c
        assert js["shrunk"] == P.grade_shrunk(x["grade_counts"], m["points"], m["n"]), c
        assert js["n"] == sum(x["grade_counts"].values()), c


def test_planner_cutoff_boundaries():
    up, lo = P.GRADE_LABELS["upper"], P.GRADE_LABELS["lower"]
    values = [up, math.nextafter(up, 0), lo, math.nextafter(lo, 0)]
    assert node_labels(values)["labels"] == ["Easy", "Medium", "Medium", "Hard"]
    assert [P.grade_label(v) for v in values] == ["Easy", "Medium", "Medium", "Hard"]


def test_the_notice_and_licence_are_served_with_the_planner():
    """GitHub Pages serves web/ only, so the NOTICE and LICENSE go with polyratings_data.js (web/polyratings/), and
    the Electives coverage line links the NOTICE (web/index.html, electivesSection)."""
    web = ROOT / P.OUT_WEB_DIR
    assert (web / "LICENSE").read_bytes() == (ROOT / P.OUT_DIR / "LICENSE").read_bytes()
    notice = (web / "NOTICE").read_text(encoding="utf-8")
    assert notice == P.WEB_NOTICE and "polyratings_data.js" in notice and P.SHA in notice
    assert notice.split("\n", 1)[1] == P.NOTICE.split("\n", 1)[1]               # only the first line differs
    assert 'href="polyratings/NOTICE"' in (ROOT / "web/index.html").read_text(encoding="utf-8")
