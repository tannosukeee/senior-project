"""Degree requirements for several majors, with the same table reader as requirements.py.

For each program page we read the main requirements table, plus the "General Curriculum in ..."
table when the major has one (CS, CPE, EE, ME): together they are "groups", which every analysis reads.

A concentration replaces the General Curriculum table; it does not add to it ("General Curriculum in
Computer Science or Concentration", bs-cs.html:593). The concentration tables that follow it (CS 5, CPE 6,
ME 4; CONCENTRATION_MAJORS) are read into "concentrations", each a named alternative to the General Curriculum groups. Only the
web planner uses them; the analyses keep the General Curriculum (docs/report/limitations.md). A concentration
group with the same kind and options as a General Curriculum group (the senior project of CPE, the four
shared ME courses) takes that group's id, so it is the same group, not a second copy, and a choice the
student made in it carries over.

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
from prereq.graph.requirements import link_amounts, mark_counts, mark_electives, parse_table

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
# Majors whose concentrations are read (EE's two since fix c: Electronics, Controls, and Communications; Power).
CONCENTRATION_MAJORS = ("CS", "CPE", "ME", "EE")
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


def general_curriculum(soup):
    """The General Curriculum table and its heading, or None."""
    for t in soup.select("table.sc_courselist")[1:]:
        heading = t.find_previous(["h2", "h3", "h4"])
        if heading and heading.get_text(" ", strip=True).lower().startswith("general curriculum"):
            return t, heading
    return None


def concentration_tables(soup):
    """The tables after the General Curriculum, each under its own h3 heading, up to the GE table (an h2):
    [(name, table)]."""
    gc = general_curriculum(soup)
    if gc is None:
        return []
    out, after = [], False
    for t in soup.select("table.sc_courselist"):
        if t is gc[0]:
            after = True
            continue
        if not after:
            continue
        heading = t.find_previous(["h2", "h3", "h4"])
        if heading is None or heading.name != "h3":
            break                                   # "General Education (GE) Requirements" is an h2
        out.append((re.sub(r"\s+", " ", heading.get_text(" ", strip=True)), t))
    return out


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def units_lookup(rows):
    """code -> the course's minimum units from its catalog row ("(3 units)", "(1-4 units)" counts 1); 0 if none."""
    out = {}
    for r in rows:
        m = re.search(r"(\d+)(?:-\d+)? units?", r.get("hours") or "")
        if m:
            out[r["code"]] = int(m.group(1))
    return lambda c: out.get(c, 0)


def read_concentrations(key, page, soup, catalog, general, units=lambda c: 0):
    """Each concentration: key, name, source (page:line of its table) and its groups, with ids. A group with
    the same kind and options as a General Curriculum group takes that group's id."""
    same = {(g["kind"], json.dumps(g["options"])): g["id"] for g in general}
    out = []
    for name, table in concentration_tables(soup):
        free = []
        groups = parse_table(table, catalog, "concentration", free)
        mark_electives(groups)
        mark_counts(groups, units)
        used = set()
        for k, g in enumerate(groups):
            gid = same.get((g["kind"], json.dumps(g["options"])))
            g["id"] = gid if gid and gid not in used else f"{key}-{slug(name)}-g{k}"
            used.add(g["id"])
        link_amounts(groups, (PAGES / page).as_posix(), free)
        c = {"key": slug(name), "name": name, "source": f"{(PAGES / page).as_posix()}:{table.sourceline}",
             "groups": groups}
        if free:
            c["free_text"] = free
        out.append(c)
    return out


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
    units = units_lookup(rows)

    out, missing = {}, Counter()
    for key, (page, name) in PROGRAMS.items():
        soup = BeautifulSoup((PAGES / page).read_text(encoding="utf-8"), "html.parser")
        groups, free = [], []
        for table, source in tables_for(soup):
            n = len(free)
            groups += parse_table(table, catalog, source, free)
            for f in free[n:]:
                f["source"] = source
        for k, g in enumerate(groups):
            g["id"] = f"{key}-g{k}"
        mark_electives(groups)
        mark_counts(groups, units)
        link_amounts(groups, (PAGES / page).as_posix(), free)
        out[key] = {"name": name, "page": page, "catalog_total": catalog_total(page), "groups": groups}
        if free:
            out[key]["free_text"] = free
        conc = read_concentrations(key, page, soup, catalog, [g for g in groups if g["source"] == "general curriculum"],
                                   units) \
            if key in CONCENTRATION_MAJORS else []
        if conc:
            gc_table, gc_heading = general_curriculum(soup)
            out[key]["general_curriculum"] = {
                "name": re.sub(r"\s+", " ", gc_heading.get_text(" ", strip=True)),
                "source": f"{(PAGES / page).as_posix()}:{gc_table.sourceline}"}
            out[key]["concentrations"] = conc
        codes = {c for g in groups if g["kind"] != "note" for o in g["options"] for c in o}
        for c in codes:
            if c.split()[0] not in scraped:
                missing[c.split()[0]] += 1
        req = sum(1 for g in groups if g["kind"] == "required")
        cho = sum(1 for g in groups if g["kind"] == "choose")
        print(f"{key:5} {name:24} {len(groups):3} groups ({req} required, {cho} choose), {len(codes)} courses mentioned")
        for c in conc:
            print(f"      concentration {c['name']}: {len(c['groups'])} groups")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"-> {OUT}")
    print(f"subjects in the requirements that were not scraped (courses mentioned): {dict(missing.most_common())}")


if __name__ == "__main__":
    main()
