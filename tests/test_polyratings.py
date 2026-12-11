"""Polyratings per-course aggregates (prereq.analysis.polyratings).

Fixture tests always run. Tests that read the dump (data/raw/polyratings/professor-dump.json, gitignored; get it with
scripts/fetch_polyratings.py) skip when it is absent."""
import json
import re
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
    assert ex["merged"]["CSC 2000"] == {"CSC 201": {"reviews": 2, "source": "formerly"},
                                        "CSC 202": {"reviews": 1, "source": "formerly"}}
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
    assert n == {"all": 5, "excl_copied": 3, "excl_copied_or_fractional": 2}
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
    v = res["courses"]["CSC 5000"]["variants"]["all"]                       # one review, grade N/A, rating 0
    pri = res["meta"]["priors"]["all"]
    assert v["n_graded"] == 0 and v["a_share"] is None and v["a_share_shrunk"] == pri["a_share"]
    assert v["grades"]["other"] == 1 and v["n_rated"] == 1
    assert v["mean_rating_shrunk"] == pytest.approx(P.shrink(0, 1, pri["student_rating"]), abs=1e-4)
    # prior: pooled over every counted in-scope review (9: 8 letter grades, 5 of them A)
    assert pri["a_share"] == pytest.approx(5 / 8, abs=1e-4)
    ratings = [4, 2, 3.5, 3.5, 1.5, 1, 3, 3, 0]
    assert pri["student_rating"] == pytest.approx(sum(ratings) / len(ratings), abs=1e-4)
    w = res["courses"]["CSC 1001"]["variants"]["all"]
    assert w["a_share_shrunk"] == pytest.approx(P.shrink(3, 5, 5 / 8), abs=1e-4)


# ---------------------------------------------------------------- determinism and privacy

ALLOWED_COURSE_KEYS = {"title", "majors", "variants"}
ALLOWED_SIGNAL_KEYS = {"n_reviews", "n_professors", "first_year", "last_year", "median_year", "grades", "n_graded",
                       "a_share", "a_share_shrunk", "n_rated", "mean_rating", "mean_rating_shrunk"}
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


def check_private(res, text, professors):
    for c in res["courses"].values():
        assert set(c) == ALLOWED_COURSE_KEYS
        for v in c["variants"].values():
            assert set(v) == ALLOWED_SIGNAL_KEYS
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
    first = P.build()
    j1, j2 = P.dump_json(first), P.dump_json(P.build())
    assert j1 == j2
    assert (ROOT / P.OUT_JSON).read_text(encoding="utf-8") == j1, "rerun prereq.analysis.polyratings"
    md = P.report_text(first)
    assert (ROOT / P.OUT_MD).read_text(encoding="utf-8") == md
    professors = json.loads((ROOT / P.DUMP).read_text(encoding="utf-8"))
    check_private(json.loads(j1), j1 + md, professors)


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


def test_no_difficulty_wording():
    """Rule: no number is called difficulty. The word may only appear in the sentence that says so."""
    for path in [P.OUT_MD, P.OUT_DIR / "NOTICE"]:
        for line in (ROOT / path).read_text(encoding="utf-8").splitlines():
            if "difficult" in line.lower():
                assert "Neither is a measure of difficulty" in line, line
    res_text = (ROOT / P.OUT_JSON).read_text(encoding="utf-8").lower()
    assert "difficult" not in res_text
