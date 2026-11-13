"""Read the college's official quarter -> semester course mapping (MATH Course Mapping PDF).

The PDF is a two-column table: QUARTER COURSE | SEMESTER COURSE or MAPPING NOTES. We read it
line by line: a line that STARTS with a quarter code (3-digit number) gives one row, and its
target is the first semester code (4-digit number) on the line, unless "No semester equivalent"
or "Units applied" comes first, which means the course has no equivalent.

The same quarter course appears on several pages (major, each concentration, elective lists).
Every occurrence is kept; the final answer is the most frequent one, and disagreements inside
the PDF itself are reported. A few rows are wrapped over two lines in the PDF so the line rule
misses them; they are listed in MANUAL with the page they come from.

A second official source is the College of Engineering's "CSC Requirement Mappings: Quarter to
Semester" (a Canva page, 2 pages, watermarked UNOFFICIAL), transcribed by hand into
csc_requirement_mapping.json. Its rows are requirement-level ("CSC 308 and CSC 309 -> CSC 3100",
"MATH 141 and 142 and 143 -> MATH 1261 and 1262"); each quarter course in a row is mapped to all
the semester courses of that row, except "A or B -> C or D", which is paired position by position.
A row that lands on a category (free electives, approved external electives) means no course.

The combined official mapping uses the CSC document first (it is the one written for this degree)
and the MATH PDF for everything else. Where both cover a course, their agreement is reported.

Run from the repo root:
    PYTHONPATH=src python -m prereq.graph.official_mapping

Reads:  data/raw/official/math-course-mapping.pdf
        data/raw/official/csc_requirement_mapping.json
Writes: data/processed/official_mapping.json
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pdfplumber

PDF = Path("data/raw/official/math-course-mapping.pdf")
CSC_JSON = Path("data/raw/official/csc_requirement_mapping.json")
OUT = Path("data/processed/official_mapping.json")

NONE = "NONE"   # "No semester equivalent"
LINE_RE = re.compile(r"^((?:[A-Z]{2,4}/)*[A-Z]{2,4}) (\d{3}[A-Z]?)\b(.*)$")
TARGET_RE = re.compile(r"((?:[A-Z]{2,4}/)*[A-Z]{2,4}) ?(\d{4})\b|(no semester equivalent|units applied)", re.I)

# Rows wrapped over two lines in the PDF (checked by hand against the page).
MANUAL = [
    ("MATH 248", "MATH 2031", "page 1: 'MATH 2031 Transition to Advanced Mathematics' is printed above the quarter title"),
    ("MATH 300", "MATH 3971", "page 5: 'MATH 3971 Technology in Mathematics Education' is printed above the quarter title"),
]

# Prefer these subjects when a code is cross-listed ("CSC/CPE 101").
PREFERRED = ["CSC", "MATH", "CPE", "STAT", "DATA", "PHYS"]


def pick(prefixes, number):
    for p in PREFERRED:
        if p in prefixes:
            return f"{p} {number}"
    return f"{prefixes[0]} {number}"


def read_rows(pdf_path):
    rows = []
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for line in (page.extract_text() or "").splitlines():
                m = LINE_RE.match(line.strip())
                if not m:
                    continue
                quarter = pick(m.group(1).split("/"), m.group(2))
                t = TARGET_RE.search(m.group(3))
                if not t:
                    continue                      # a title-only line (wrapped row), see MANUAL
                target = NONE if t.group(3) else pick(t.group(1).split("/"), t.group(2))
                rows.append({"quarter": quarter, "semester": target, "page": page_no, "line": line.strip()})
    for q, s, note in MANUAL:
        rows.append({"quarter": q, "semester": s, "page": None, "line": note})
    return rows


def consolidate(rows):
    by_q = defaultdict(Counter)
    for r in rows:
        by_q[r["quarter"]][r["semester"]] += 1
    mapping, internal_conflicts = {}, {}
    for q, votes in sorted(by_q.items()):
        best, _ = votes.most_common(1)[0]
        mapping[q] = [] if best == NONE else [best]
        if len(votes) > 1:
            internal_conflicts[q] = dict(votes)
    return mapping, internal_conflicts


def expand_csc(rows):
    """Requirement-level rows -> quarter course -> sorted semester courses."""
    out = defaultdict(set)
    for r in rows:
        q, s = r["quarter"], r["semester"]
        if r["quarter_op"] == "OR" and r["semester_op"] == "OR" and len(q) == len(s):
            for a, b in zip(q, s):
                out[a].add(b)
        else:
            for a in q:
                out[a] |= set(s)
    return {q: sorted(v) for q, v in sorted(out.items())}


def main():
    rows = read_rows(PDF)
    math_map, conflicts = consolidate(rows)
    csc_rows = json.loads(CSC_JSON.read_text(encoding="utf-8"))["rows"]
    csc_map = expand_csc(csc_rows)
    combined = {**math_map, **csc_map}           # CSC document wins where both speak
    both = sorted(set(math_map) & set(csc_map))
    between = {q: {"csc": csc_map[q], "math": math_map[q]} for q in both if csc_map[q] != math_map[q]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"sources": [str(CSC_JSON), str(PDF)], "mapping": combined,
                               "csc": csc_map, "math": math_map, "both_cover": both,
                               "csc_vs_math_disagree": between,
                               "internal_conflicts": conflicts, "rows": rows}, indent=2), encoding="utf-8")
    print(f"MATH PDF: {len(rows)} rows -> {len(math_map)} quarter courses; inside-PDF conflicts {conflicts}")
    print(f"CSC document: {len(csc_rows)} rows -> {len(csc_map)} quarter courses")
    print(f"both cover {len(both)}; they disagree on {len(between)}: {between}")
    print(f"combined: {len(combined)} quarter courses -> {OUT}")


if __name__ == "__main__":
    main()
