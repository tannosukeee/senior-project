"""Read a degree's requirement page into structured requirement groups.

Courseleaf program pages list requirements in <table class="sc_courselist">:
  - a row with class "areaheader"           -> starts a section (MAJOR COURSES, ...); its units: an amount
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


def mark_counts(groups, units):
    """Write "count" into a planned choice group whose amount needs more than one of its options: every option has
    the same units u and the group's low units are more than u, so it needs ceil(low / u) distinct options. "List A
    — Select from the following: 9" of ten 3-unit courses (data/raw/programs/bs-stat.html:569, STAT-g13) needs 3.
    units(code) -> the course's minimum units (0 if unknown). The planner (countOf in web/index.html) and the
    analyses (choice.count_of) read it; a group without it needs one option, as before."""
    for g in groups:
        g.pop("count", None)
        if g["kind"] != "choose" or g.get("elective") or not g["units"]:
            continue
        u = {sum(units(c) for c in o) for o in g["options"]}
        if len(u) == 1 and 0 < min(u) < g["units"][0]:
            n = -(-g["units"][0] // min(u))
            if n <= len(g["options"]):            # a group with too few options for its units is left as it was
                g["count"] = n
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


def link_amounts(groups, page, free=()):
    """After ids are set: each amount names the groups it covers (EE's 15 units cover three lists), and the
    catalog lines of amounts and free text become page:line."""
    seen = set()
    for g in groups:
        a = g.get("amount")
        if a is not None and id(a) not in seen:
            seen.add(id(a))
            a["groups"] = [h["id"] for h in groups if h.get("amount") is a]
            a["line"] = f"{page}:{a['line']}"
    for f in free:
        f["line"] = f"{page}:{f['line']}"
    return groups


def parse_table(table, catalog, source, free=None):
    """free (a list, optional): receives each "Select ..." amount the parser reads no course for (free text,
    "Select any 3000-4000 level AGB courses 12"), with its units, rows and line: nothing is dropped."""
    groups, section, label, current = [], None, None, None
    amount = None                 # an open "Select ... N" whose courses follow in sub-rows or sub-lists
    free = free if free is not None else []

    def close():
        nonlocal current
        if current and current["options"]:
            if "plus" in current:                 # one entry per option
                current["plus"] += [None] * (len(current["options"]) - len(current["plus"]))
            if amount is not None:
                current["amount"] = amount
                amount["_members"] += 1
            current.pop("_select", None)
            groups.append(current)
        elif current and current.get("_select") and current["units"] and amount is None:
            free.append({"label": current["label"], "section": current["section"], "units": current["units"],
                         "text": current["_select"]["text"], "rows": [], "line": current["_select"]["line"]})
        current = None

    def end_amount():
        nonlocal amount
        close()
        if amount is not None and not amount["_members"]:
            free.append({"label": amount["label"], "section": amount["section"], "units": amount["units"],
                         "text": amount["text"], "rows": amount["rows"], "line": amount["line"]})
        if amount is not None:
            for k in ("_members", "label", "section"):
                amount.pop(k)
        amount = None

    def open_amount():
        """current is a "Select ... N" row with no option yet, and a sub-row follows: its N covers what
        follows, up to the next row with units, area header or table end."""
        nonlocal amount
        amount = {"units": current["units"], "text": current["_select"]["text"], "line": current["_select"]["line"],
                  "rows": [], "label": current["label"], "section": current["section"], "_members": 0}
        current["units"] = None                   # the group stays an elective list, as before

    for tr in table.select("tr"):
        cls = tr.get("class") or []
        tds = tr.select("td")
        if not tds or "listsum" in cls or "hidden" in cls:
            continue
        code_td = tr.select_one("td.codecol")
        hours = units_range(tr.select_one("td.hourscol").get_text(" ", strip=True)) if tr.select_one("td.hourscol") else None
        text = normalize(tds[0].get_text(" ", strip=True))

        if "areaheader" in cls:
            end_amount()
            section, label = text.title(), None
            if hours is not None:
                # units on a section header ("Concentration or Advanced Elective Courses 17", Biochemistry and
                # Chemistry, data/raw/programs-all/biochemistry-bs.html:578): an amount over the groups of the
                # section, kept as a "Select ... N" amount is (fix d). Before, the header's units were dropped.
                amount = {"units": hours, "text": text, "line": f"{tr.sourceline}", "rows": [], "label": text,
                          "section": section, "_members": 0}
            continue
        sub_row = "blockindent" in str(tds[0])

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
            if current is not None and current.get("_select") and not current["options"] and amount is None \
                    and hours is None and (sub_row or not text.lower().startswith("select")):
                open_amount()                     # "Select from the following: 15", then "EE Technical Electives"
            if amount is not None and sub_row and hours is None:
                amount["rows"].append(text)       # "Select any course from List A ...", "Any ME 4000 ...": kept
                heading = not re.match(r"(select|any|a minimum)\b", text, re.I)
                if current is not None and current["options"]:
                    close()                       # a second sub-list ("Financial Management Track")
                    label = text if heading else None
                elif current is not None and heading:
                    current["label"] = text       # the first sub-list's heading names it
                elif current is None and heading:
                    label = text
                continue
            if amount is not None and hours is not None:
                end_amount()
            if text.lower().startswith("select") and not text.lower().startswith("select from the list"):
                close()
                current = {"source": source, "section": section, "label": label or section,
                           "kind": "choose", "units": hours, "options": [],
                           "_select": {"text": text, "line": f"{tr.sourceline}"}}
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

        end_amount() if amount is not None else close()
        title = normalize(tds[1].get_text(" ", strip=True)) if len(tds) > 2 else ""
        groups.append({"source": source, "section": section, "label": label or title,
                       "kind": "required", "units": hours, "options": [codes]})
        label = None
    end_amount()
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
