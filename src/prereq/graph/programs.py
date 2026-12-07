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
import re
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


def catalog_total(page):
    """The degree's total from the catalog page: the first "Total Units N" (or "N-M") row of a course
    list, with the page and line it is on. The web planner and scripts/planner_units.mjs read it here."""
    lines = (PAGES / page).read_text(encoding="utf-8").split("\n")
    for i, line in enumerate(lines):
        m = re.search(r'<tr class="listsum">(.*?)</tr>', line)
        if not m:
            continue
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1)).replace("&#8211;", "-").replace("&ndash;", "-")).strip()
        t = re.search(r"Total Units (\d+)(?:-(\d+))?", text)
        if t:
            return {"text": t.group(0), "min": int(t.group(1)), "max": int(t.group(2) or t.group(1)),
                    "source": f"{(PAGES / page).as_posix()}:{i + 1}"}
    return None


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
        out[key] = {"name": name, "page": page, "catalog_total": catalog_total(page), "groups": groups}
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
