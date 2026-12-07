"""Read a degree's requirement page into structured requirement groups.

Courseleaf program pages list requirements in <table class="sc_courselist">:
  - a row with class "areaheader"           -> starts a section (MAJOR COURSES, SUPPORT COURSES, ...)
  - a comment row "Select ..." (from the following, N units from, any course from List A)
                                            -> starts a choice group; its options are the
                                               following rows marked with "blockindent"
                                               (but "Select from the list in X" points elsewhere: a note)
  - any other comment row (e.g. "Technical Electives") -> a label for the next group
  - a row with class "orclass" ("or X")      -> an alternative to the row just above it
  - a row with course codes but no units     -> starts (or continues) an elective list
  - any other row with course codes          -> a single required item ("A & B" = take both)

Run from the repo root:
    PYTHONPATH=src python -m prereq.graph.requirements

Reads:  data/raw/semester-2026/bs-computer-science.html
        data/interim/courses_raw.json        (to resolve cross-listed codes and units)
Writes: data/processed/requirements.json
        web/requirements_data.js
"""
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from prereq.graph.build import resolve
from prereq.parse.normalize import normalize

PAGE = Path("data/raw/semester-2026/bs-computer-science.html")
COURSES = Path("data/interim/courses_raw.json")
OUT_JSON = Path("data/processed/requirements.json")
OUT_JS = Path("web/requirements_data.js")

CODE_RE = re.compile(r"((?:[A-Z]{2,4}/)*[A-Z]{2,4}) (\d{3,4}[A-Z]?)")
TABLES = {0: "core", 1: "general curriculum"}   # 2..6 are concentrations, 7 is GE

def mark_electives(groups):
    """Write "elective" into every group: true for an elective list, which the plan leaves to the student.

    The rule is structural, from the catalog table: a choice group ("choose") that lists no fixed units
    (the catalog gives the units in a "Select ..." row or a footnote, e.g. "Select 7 courses from List A",
    "A minimum of 8 units from the EE Technical Electives list"), or whose label says "elective" and that
    has more than five options. A senior project choice (seven options, no "elective") and a short support
    elective (five options) stay requirements.

    The analyses read this flag (prereq.analysis.choice.is_elective), and so does the web app's isElective
    (web/index.html) since the user test; tests/test_requirements.py checks it.
    """
    for g in groups:
        g["elective"] = g["kind"] == "choose" and (
            g["units"] is None or ("elective" in g["label"].lower() and len(g["options"]) > 5))
    return groups


def codes_in(text, catalog):
    return [resolve(m.group(1).split("/"), m.group(2), catalog) for m in CODE_RE.finditer(normalize(text))]


def units_range(text):
    """'4' -> (4, 4); '9-16' -> (9, 16); '' -> None."""
    m = re.match(r"(\d+)(?:\s*-\s*(\d+))?", (text or "").strip())
    if not m:
        return None
    lo = int(m.group(1))
    return [lo, int(m.group(2) or lo)]


def parse_table(table, catalog, source):
    groups, section, label, current = [], None, None, None

    def close():
        nonlocal current
        if current and current["options"]:
            if "plus" in current:                 # one entry per option
                current["plus"] += [None] * (len(current["options"]) - len(current["plus"]))
            groups.append(current)
        current = None

    for tr in table.select("tr"):
        cls = tr.get("class") or []
        tds = tr.select("td")
        if not tds or "listsum" in cls or "hidden" in cls:
            continue
        code_td = tr.select_one("td.codecol")
        hours = units_range(tr.select_one("td.hourscol").get_text(" ", strip=True)) if tr.select_one("td.hourscol") else None
        text = normalize(tds[0].get_text(" ", strip=True))

        if "areaheader" in cls:
            close()
            section, label = text.title(), None
            continue

        if code_td is None:                       # a comment row
            # "& Select any BIO, BOT, ... course" continues the option above it inside a choice group
            # ("MATH 2341 & a science course", bs-cpe.html Embedded Systems; "& Select any MATH course",
            # Computer Hardware Engineering). The extra course is free, so it has no code: it goes in "plus",
            # aligned with "options". Before this rule the row became the label of the next row (EE 2328) and
            # the extra course was lost.
            if text.startswith("&") and current is not None and current["options"]:
                plus = current.setdefault("plus", [None] * len(current["options"]))
                plus += [None] * (len(current["options"]) - len(plus))
                plus[-1] = re.sub(r"\s+\d+(?:\s*,\s*\d+)*$", "", text.lstrip("& ").strip())
                continue
            # "Select from the following", "Select 8-12 units from the following ...",
            # "Select any course from List A ...": all start a choice group.
            if text.lower().startswith("select") and not text.lower().startswith("select from the list"):
                close()
                current = {"source": source, "section": section, "label": label or section,
                           "kind": "choose", "units": hours, "options": []}
                label = None
            elif hours is None:                   # plain label, e.g. "Technical Electives"
                close()
                label = text
            else:                                 # e.g. "(See General Curriculum ...) 23"
                close()
                groups.append({"source": source, "section": section, "label": text,
                               "kind": "note", "units": hours, "options": []})
            continue

        codes = codes_in(code_td.get_text(" ", strip=True), catalog)
        if not codes:
            continue
        indented = code_td.select_one(".blockindent") is not None and code_td.select_one(".blockindent").find_next("a") is not None \
            and str(code_td).find("blockindent") < str(code_td).find("<a")

        if "orclass" in cls and groups and groups[-1]["kind"] in ("required", "choose") and current is None:
            prev = groups[-1]                     # "or X": the item above becomes a one-of choice
            prev["kind"] = "choose"
            prev["options"].append(codes)
            continue
        if current is not None and (indented or hours is None):
            # An option inside "Select from the following". A course listed under both cross-listed codes
            # (CS Approved External Electives lists BIO 2252 and CHEM 2252) resolves to one id: keep it once.
            if codes not in current["options"]:
                current["options"].append(codes)
            continue
        if hours is None:
            # A course row with no units outside a choice group is the first entry of an
            # elective list ("EE Technical Electives", "List A - General Mathematics Electives").
            close()
            current = {"source": source, "section": section, "label": label or section,
                       "kind": "choose", "units": None, "options": [codes]}
            label = None
            continue

        close()
        title = normalize(tds[1].get_text(" ", strip=True)) if len(tds) > 2 else ""
        groups.append({"source": source, "section": section, "label": label or title,
                       "kind": "required", "units": hours, "options": [codes]})
        label = None
    close()
    return groups


def main():
    rows = json.loads(COURSES.read_text(encoding="utf-8"))
    catalog = {r["code"] for r in rows}
    soup = BeautifulSoup(PAGE.read_text(encoding="utf-8"), "html.parser")
    tables = soup.select("table.sc_courselist")

    groups = []
    for i, source in TABLES.items():
        groups += parse_table(tables[i], catalog, source)
    for k, g in enumerate(groups):
        g["id"] = f"g{k}"
    mark_electives(groups)

    data = {"degree": "BS Computer Science", "catalog": "2026-28", "groups": groups}
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    OUT_JS.write_text("window.REQUIREMENTS = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")

    for g in groups:
        opts = [" & ".join(o) for o in g["options"]]
        shown = opts if len(opts) <= 4 else opts[:3] + [f"... {len(opts)} options"]
        print(f"[{g['source'][:4]}] {g['section'] or '':16} {g['kind']:8} {str(g['units']):8} {g['label'][:34]:34} {shown}")
    print(f"{len(groups)} groups -> {OUT_JSON}, {OUT_JS}")


if __name__ == "__main__":
    main()
