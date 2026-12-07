"""The 19 subjects scraped in December 2026 (data/raw/semester-2026/<subject>.html, MANIFEST.json): every course
in the majors' requirement groups now has a catalog node with its prerequisites."""
import json
from pathlib import Path

import pytest

from prereq.graph.build import SUBJECT_PRIORITY

NEW = ["AERO", "ART", "BIO", "BMED", "BOT", "BUS", "COMS", "ECON", "ENGL", "GRC", "HLTH", "ISLA", "ITP", "KINE",
       "MCRO", "MSCI", "PHIL", "PSY", "WGQS"]
GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")


@pytest.fixture(scope="module")
def nodes():
    return {n["id"]: n for n in json.loads(GRAPH.read_text(encoding="utf-8"))["nodes"]}


def every_group(programs):
    for p in programs.values():
        yield from p["groups"]
        for c in p.get("concentrations", []):
            yield from c["groups"]


def test_manifest_records_each_new_page():
    manifest = json.loads(Path("data/raw/semester-2026/MANIFEST.json").read_text(encoding="utf-8"))
    rows = {m["subject"]: m for m in manifest}
    for s in NEW:
        m = rows[s.lower()]
        assert m["url"] == f"https://catalog.calpoly.edu/courses/{s.lower()}/" and m["status"] == 200 and m["fetched_at"]
        assert Path(f"data/raw/semester-2026/{s.lower()}.html").exists()


def test_every_requirement_course_has_a_catalog_node(nodes):
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    codes = {c for g in every_group(programs) for o in g["options"] for c in o}
    assert codes and all(c in nodes and nodes[c]["kind"] in ("catalog", "legacy") for c in codes), \
        sorted(c for c in codes if c not in nodes or nodes[c]["kind"] not in ("catalog", "legacy"))
    planned = {c for g in every_group(programs) if g["kind"] != "note" and not g["elective"] for o in g["options"] for c in o}
    assert all(nodes[c]["kind"] == "catalog" for c in planned)


def test_every_scraped_subject_is_ranked_so_new_ones_come_last():
    """Cross-listed courses keep the id of the highest-ranked subject (build.crosslist_aliases). An unlisted
    subject ranks after every listed one, so before December 2026 PSC 4424 lost its id to BIO 4424 when BIO
    was added ahead of it; every scraped subject is now listed, and the 19 new ones come last."""
    rows = json.loads(Path("data/interim/courses_raw.json").read_text(encoding="utf-8"))
    subjects = {r["code"].split()[0] for r in rows}
    assert subjects <= set(SUBJECT_PRIORITY), sorted(subjects - set(SUBJECT_PRIORITY))
    assert SUBJECT_PRIORITY[-len(NEW):] == NEW


def test_no_group_lists_an_option_twice():
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    for g in every_group(programs):
        assert len(g["options"]) == len({tuple(o) for o in g["options"]}), g["id"]


def test_wgqs_3350_needs_junior_standing(nodes):
    """"Junior standing; completion of GE Area 1 ... GE Area 2 ... GE Area 5B" (data/raw/semester-2026/wgqs.html).
    GE areas count as met (a GE leaf), the standing does not."""
    t = nodes["WGQS 3350"]["tree"]
    assert t["op"] == "AND"
    assert {"leaf": "STANDING", "level": "junior", "text": "Junior standing"} in t["args"]
    assert {a["leaf"] for a in t["args"]} == {"STANDING", "GE"}
