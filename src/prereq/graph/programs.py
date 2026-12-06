"""Degree requirements for several majors, with the same table reader as requirements.py.

For each program page we read the main requirements table, plus the "General Curriculum in ..."
table when the major has one (CS, CPE, EE, ME). Concentrations are skipped: every major is
analysed on its general path (see docs/analysis/crossmajor.md, limitations).

Run from the repo root (after extract, clauses and build):
    PYTHONPATH=src python -m prereq.graph.programs

Reads:  data/raw/programs/bs-*.html, data/interim/courses_raw.json
Writes: data/processed/programs.json
"""
import json
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

from prereq.graph import build
from prereq.graph.requirements import mark_electives, parse_table

PROGRAMS = {
    "CS": ("bs-cs.html", "Computer Science"),
    "SE": ("bs-se.html", "Software Engineering"),
    "CPE": ("bs-cpe.html", "Computer Engineering"),
    "EE": ("bs-ee.html", "Electrical Engineering"),
    "ME": ("bs-me.html", "Mechanical Engineering"),
    "MATH": ("bs-math.html", "Mathematics"),
    "STAT": ("bs-stat.html", "Statistics"),
    "PHYS": ("bs-phys.html", "Physics"),
}
PAGES = Path("data/raw/programs")
COURSES = Path("data/interim/courses_raw.json")
OUT = Path("data/processed/programs.json")


def tables_for(soup):
    """The main table, and the general-curriculum table if there is one."""
    tables = soup.select("table.sc_courselist")
    chosen = [(tables[0], "core")]
    for t in tables[1:]:
        heading = t.find_previous(["h2", "h3", "h4"])
        if heading and heading.get_text(" ", strip=True).lower().startswith("general curriculum"):
            chosen.append((t, "general curriculum"))
            break
    return chosen


def main():
    rows = json.loads(COURSES.read_text(encoding="utf-8"))
    build.ALIAS.clear()
    build.ALIAS.update(build.crosslist_aliases(rows))
    catalog = {r["code"] for r in rows if r["code"] not in build.ALIAS}
    scraped = {r["code"].split()[0] for r in rows}

    out, missing = {}, Counter()
    for key, (page, name) in PROGRAMS.items():
        soup = BeautifulSoup((PAGES / page).read_text(encoding="utf-8"), "html.parser")
        groups = []
        for table, source in tables_for(soup):
            groups += parse_table(table, catalog, source)
        for k, g in enumerate(groups):
            g["id"] = f"{key}-g{k}"
        mark_electives(groups)
        out[key] = {"name": name, "page": page, "groups": groups}
        codes = {c for g in groups if g["kind"] != "note" for o in g["options"] for c in o}
        for c in codes:
            if c.split()[0] not in scraped:
                missing[c.split()[0]] += 1
        req = sum(1 for g in groups if g["kind"] == "required")
        cho = sum(1 for g in groups if g["kind"] == "choose")
        print(f"{key:5} {name:24} {len(groups):3} groups ({req} required, {cho} choose), {len(codes)} courses mentioned")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {OUT}")
    print(f"subjects in the requirements that were not scraped (courses mentioned): {dict(missing.most_common())}")


if __name__ == "__main__":
    main()
