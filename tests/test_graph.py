import json
from pathlib import Path

import networkx as nx
import pytest

from prereq.graph.build import build, extract_codes, resolve

CLAUSES = Path("data/interim/courses_clauses.json")


# --- unit: no data file needed ----------------------------------------------


def test_crosslisted_prefers_catalog_code():
    # "CPE/CSC 202": CSC 202 is not in the catalog, but CSC is a scraped subject
    assert resolve(["CPE", "CSC"], "202", catalog={"CSC 2001"}) == "CSC 202"


def test_crosslisted_picks_existing():
    assert resolve(["DATA", "MATH"], "1264", catalog={"MATH 1264"}) == "MATH 1264"


def test_extract_codes_handles_nbsp_and_suffix():
    text = "MATH\xa0141B or CPE/ CSC\xa02050 with a grade of C- or better."
    assert extract_codes(text, catalog={"CSC 2050"}) == ["MATH 141B", "CSC 2050"]


def test_grade_is_not_a_course():
    # "C- or better" must not produce a course code
    assert extract_codes("with a grade of C- or better.", catalog=set()) == []


# --- integration: runs on the real data -------------------------------------


@pytest.fixture(scope="module")
def graph():
    if not CLAUSES.exists():
        pytest.skip("courses_clauses.json not found, run clauses.py first")
    rows = json.loads(CLAUSES.read_text(encoding="utf-8"))
    nodes, edges = build(rows)
    return {n["id"]: n for n in nodes}, edges


def test_no_prereq_cycles(graph):
    _, edges = graph
    G = nx.DiGraph((e["source"], e["target"]) for e in edges if e["type"] == "prereq")
    assert list(nx.simple_cycles(G)) == []


def test_recommended_never_becomes_edge(graph):
    # CSC 4553 recommends CSC 3001 and CPE 3160; neither may become an edge into CSC 4553
    _, edges = graph
    into = {e["source"] for e in edges if e["target"] == "CSC 4553"}
    assert "CSC 3001" not in into and "CPE 3160" not in into


def test_csc3449_direct_prereqs(graph):
    # "CPE/CSC 202 or CSC 2001; and CSC 248, MATH 248, or MATH 2031."
    _, edges = graph
    into = {e["source"] for e in edges if e["target"] == "CSC 3449" and e["type"] == "prereq"}
    assert into == {"CSC 202", "CSC 2001", "CSC 248", "MATH 248", "MATH 2031"}


def test_concurrent_is_typed_separately(graph):
    _, edges = graph
    assert {"source": "CSC 1001L", "target": "CSC 1001", "type": "concurrent"} in edges
