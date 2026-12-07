"""Quarter -> semester course mapping, for students still on the quarter catalog.

Mapping source: the "Formerly X." / "Replaced X." notes at the end of each
SEMESTER course description, e.g. CSC 4880 "Formerly CSC 480." This is the
department's own statement of equivalence, so we do not guess by title.

Run from the repo root:
    PYTHONPATH=src python -m prereq.graph.quarter

Reads:  data/interim/courses_raw.json          (semester catalog, for the notes)
        data/raw/quarter-2025/*.html           (quarter catalog, for codes and titles)
Writes: web/quarter_data.js
"""

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from prereq.parse.normalize import normalize

SEMESTER = Path("data/interim/courses_raw.json")
QUARTER_DIR = Path("data/raw/quarter-2025")
OUT_JS = Path("web/quarter_data.js")

NOTE_RE = re.compile(r"\b(Formerly|Replaced)\s+([^.]*)\.", re.I)
# "CPE/CSC 101", "MATH 141, 142, 143" (subject carried forward), "CSC 231 and CSC 232". The \b after the number
# keeps a semester code in the same note ("credit for both MATH 141 and MATH 1261") from reading as MATH 126.
REF_RE = re.compile(r"((?:[A-Z]{2,4}/)*[A-Z]{2,4})\s+(\d{3}[A-Z]?)\b|(?<=[,\s])(\d{3}[A-Z]?)\b")


def quarter_codes_in(text):
    """All quarter course codes mentioned in a Formerly/Replaced note."""
    codes, last_prefixes = [], None
    for m in REF_RE.finditer(text):
        if m.group(1):
            last_prefixes = m.group(1).split("/")
            nums = m.group(2)
        elif last_prefixes:
            nums = m.group(3)
        else:
            continue
        for p in last_prefixes:
            codes.append(f"{p} {nums}")
    return codes


def build_mapping(semester_rows):
    """quarter code -> sorted list of semester codes that list it as Formerly/Replaced."""
    mapping = {}
    for r in semester_rows:
        desc = normalize(r["description"] or "")
        for m in NOTE_RE.finditer(desc):
            for q in quarter_codes_in(m.group(2)):
                mapping.setdefault(q, set()).add(r["code"])
    return {q: sorted(v) for q, v in mapping.items()}


def read_quarter_catalog(path):
    """Quarter catalog pages use the older layout: 'CSC 202. Data Structures.' in the title."""
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    out = []
    for b in soup.select("div.courseblock"):
        title_el = b.select_one(".courseblocktitle")
        if not title_el:
            continue
        text = normalize(title_el.get_text(" ", strip=True))
        m = re.match(r"^([A-Z]{2,4} \d{3}[A-Z]?)\.\s*(.*?)\.", text)
        if m:
            out.append({"code": m.group(1), "title": m.group(2)})
    return out


def main():
    semester = json.loads(SEMESTER.read_text(encoding="utf-8"))
    mapping = build_mapping(semester)

    catalogs = {}
    for path in sorted(QUARTER_DIR.glob("*.html")):
        subject = path.stem.split("_")[0].upper()  # csc.html -> CSC
        courses = read_quarter_catalog(path)
        for c in courses:
            c["semester"] = mapping.get(c["code"], [])
        catalogs[subject] = courses
        mapped = sum(1 for c in courses if c["semester"])
        print(f"{subject}: {len(courses)} quarter courses, {mapped} with a semester equivalent")

    OUT_JS.write_text("window.QUARTER = " + json.dumps({"catalogs": catalogs, "mapping": mapping}, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"mapping entries: {len(mapping)} -> {OUT_JS}")


if __name__ == "__main__":
    main()
