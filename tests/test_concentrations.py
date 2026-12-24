"""Concentrations of CS, CPE, ME and EE (programs.json "concentrations"), read by prereq.graph.programs; EE's two
since fix c (docs/report/changes_since_report.md).

A concentration replaces the General Curriculum table ("General Curriculum in Computer Science or
Concentration", data/raw/programs/bs-cs.html:593). Only the web planner uses them; the analyses read "groups",
which keeps the General Curriculum (docs/report/limitations.md)."""
import json
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from prereq.graph import build, programs as P
from prereq.graph.requirements import codes_in

PROGRAMS = Path("data/processed/programs.json")
COUNTS = {"CS": 5, "CPE": 6, "ME": 4, "EE": 2}


@pytest.fixture(scope="module")
def data():
    return json.loads(PROGRAMS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def catalog():
    if not P.COURSES.exists():
        pytest.skip("data/interim/courses_raw.json not found")
    rows = json.loads(P.COURSES.read_text(encoding="utf-8"))
    build.ALIAS.clear()
    build.ALIAS.update(build.crosslist_aliases(rows))
    return {r["code"] for r in rows if r["code"] not in build.ALIAS}


def combined(prog, conc):
    """The planner's groups for a concentration: the General Curriculum groups replaced (web/index.html)."""
    return [g for g in prog["groups"] if g["source"] != "general curriculum"] + conc["groups"]


def test_concentrations_of_cs_cpe_me_ee_only(data):
    assert {m for m, p in data.items() if p.get("concentrations")} == set(COUNTS)
    for m, n in COUNTS.items():
        assert len(data[m]["concentrations"]) == n, m
        assert data[m]["general_curriculum"]["name"].startswith("General Curriculum in")
    assert [c["name"] for c in data["CPE"]["concentrations"]] == [
        "Computer Architecture", "Computer Hardware Engineering", "Computer Systems", "Embedded Systems",
        "Robotics and Autonomous Systems", "Security"]
    assert [c["name"] for c in data["EE"]["concentrations"]] == [
        "Electronics, Controls, and Communications", "Power"]


def test_ee_concentrations_read_their_lists_and_amounts(data):
    """bs-ee.html:583, :586. ECC: 15 units over EE Technical Electives (its own list) and Lower-Division Electives
    (the General Curriculum's options, so the id EE-g33). Power: EE 4406 or EE 4410, then 12 units over two lists."""
    ecc, power = data["EE"]["concentrations"]
    shape = lambda c: [(g["id"], g["kind"], g["units"], len(g["options"]), g["elective"]) for g in c["groups"]]
    assert shape(ecc) == [("EE-electronics-controls-and-communications-g0", "choose", None, 30, True),
                          ("EE-g33", "choose", None, 8, True)]
    assert shape(power) == [("EE-power-g0", "choose", [3, 3], 2, False), ("EE-power-g1", "choose", None, 19, True),
                            ("EE-power-g2", "choose", None, 7, True)]
    assert power["groups"][0]["options"] == [["EE 4406"], ["EE 4410"]]
    for c, units in ((ecc, [15, 15]), (power, [12, 12])):
        amounts = [g["amount"] for g in c["groups"] if g.get("amount")]
        assert amounts and all(a["units"] == units for a in amounts), c["key"]
        assert amounts[0]["groups"] == [g["id"] for g in c["groups"] if g.get("amount")], c["key"]


def test_every_course_code_in_each_concentration_table_lands_in_a_group(data, catalog):
    for m in COUNTS:
        page = data[m]["page"]
        soup = BeautifulSoup((P.PAGES / page).read_text(encoding="utf-8"), "html.parser")
        tables = P.concentration_tables(soup)
        assert [name for name, _ in tables] == [c["name"] for c in data[m]["concentrations"]], m
        for (name, table), conc in zip(tables, data[m]["concentrations"]):
            listed = {c for td in table.select("td.codecol") for c in codes_in(td.get_text(" ", strip=True), catalog)}
            grouped = {c for g in conc["groups"] for o in g["options"] for c in o}
            assert listed, (m, name)
            assert listed <= grouped, (m, name, sorted(listed - grouped))
            assert conc["source"] == f"{(P.PAGES / page).as_posix()}:{table.sourceline}"


def test_a_concentration_creates_no_duplicate_group(data):
    """CPE and ME concentrations repeat General Curriculum groups (the CPE senior project, ME 3317, ME 4417,
    ME 4460, ME 4461): such a group takes the General Curriculum group's id, so the planner's list has it once."""
    for m in COUNTS:
        prog = data[m]
        general = {g["id"]: g for g in prog["groups"] if g["source"] == "general curriculum"}
        for conc in prog["concentrations"]:
            groups = combined(prog, conc)
            ids = [g["id"] for g in groups]
            assert len(ids) == len(set(ids)), (m, conc["key"])
            keys = [(g["kind"], json.dumps(g["options"])) for g in groups if g["kind"] != "note"]
            assert len(keys) == len(set(keys)), (m, conc["key"])
            for g in conc["groups"]:
                if g["id"] in general:
                    assert (g["kind"], g["options"]) == (general[g["id"]]["kind"], general[g["id"]]["options"])
                else:
                    assert g["id"].startswith(f"{m}-{conc['key']}-g")
            planned = [g for g in groups if g["kind"] != "note" and not g["elective"]]
            seen = {}
            for g in planned:
                for c in {c for o in g["options"] for c in o}:
                    assert c not in seen, (m, conc["key"], c, seen.get(c), g["id"])
                    seen[c] = g["id"]
    ids = lambda key: [g["id"] for g in next(c for c in data["ME"]["concentrations"] if c["key"] == key)["groups"]]
    assert ids("manufacturing")[:4] == ["ME-g29", "ME-g30", "ME-g31", "ME-g32"]
    emb = next(c for c in data["CPE"]["concentrations"] if c["key"] == "embedded-systems")
    assert emb["groups"][-1]["id"] == "CPE-g27"


def test_cpe_embedded_systems_keeps_the_science_course(data):
    """bs-cpe.html, Embedded Systems: "MATH 2341" then "& Select any BIO, ... course". The second row used to
    become the label of the EE 2328 row and the science course was lost."""
    emb = next(c for c in data["CPE"]["concentrations"] if c["key"] == "embedded-systems")
    g0 = emb["groups"][0]
    assert g0["options"] == [["MATH 1151", "MATH 2343"], ["MATH 2341"]]
    assert g0["plus"] == [None, "Select any BIO, BOT, MCRO, MSCI, CHEM, MATH, ASTR, GEOL, PHYS, or STAT course"]
    ee = next(g for g in emb["groups"] if g["options"] == [["EE 2328"]])
    assert ee["label"] == "Signals and Systems" and ee["kind"] == "required"
    hw = next(c for c in data["CPE"]["concentrations"] if c["key"] == "computer-hardware-engineering")
    assert hw["groups"][2]["plus"] == [None, "Select any MATH course"]
    every = [g for p in data.values() for g in p["groups"]] + \
            [g for m in COUNTS for c in data[m]["concentrations"] for g in c["groups"]]
    assert not any(g["label"].startswith("&") for g in every)
    assert all(len(g["plus"]) == len(g["options"]) for g in every if "plus" in g)


def test_the_analyses_keep_the_general_curriculum(data):
    """Every analysis reads "groups" (simulate, crossmajor, q2s, predict...): it still holds the General
    Curriculum table and no concentration group."""
    for m in COUNTS:
        sources = {g["source"] for g in data[m]["groups"]}
        assert sources == {"core", "general curriculum"}, m
        conc_ids = {g["id"] for c in data[m]["concentrations"] for g in c["groups"]}
        assert conc_ids & {g["id"] for g in data[m]["groups"]} <= \
            {g["id"] for g in data[m]["groups"] if g["source"] == "general curriculum"}
