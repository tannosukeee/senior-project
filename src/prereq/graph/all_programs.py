"""Every San Luis Obispo bachelor's program for the web planner (planner only: no analysis reads anything here).

Run from the repo root (after extract, clauses, build and programs):
    PYTHONPATH=src python -m prereq.graph.all_programs

Reads:
  data/raw/programs-all/MANIFEST.json, <slug>.html   the 67 SLO program pages (catalog 2026-28); the 6 programs
                                                     offered only at the Solano campus are listed there as excluded
  data/raw/semester-2026-extra/*.html                46 subject pages the new programs need (MANIFEST.json in
                                                     data/raw/semester-2026); prereq.scrape.extract never reads them
  data/interim/courses_clauses.json, data/processed/programs.json, data/raw/programs/bs-*.html   (our 8 majors)
Writes (new files only):
  data/processed/graph_extra.json, web/graph_extra_data.js   the extra graph, as a patch on graph.json
  data/processed/programs_extra.json, web/programs/<code>.js the new programs, one file per program
  data/processed/program_health.json, docs/analysis/program_health.md   automated checks for all 67 programs

The extra graph. prereq.graph.build.build() on today's rows (courses_clauses.json) gives graph.json exactly; on
today's rows plus the 46 new pages it gives the "combined" graph. The patch is the difference: nodes that are new
or changed (an "external" ARCE 1121 becomes a catalog course), edges to add and edges to remove. graph.json + the
patch = the combined graph (tests/test_all_programs.py checks it). The new subjects rank after every listed
subject (build.SUBJECT_PRIORITY), so a cross-listing never renames a course our 8 majors use. graph.json,
graph_data.js and every analysis stay as they are: the analyses of our 8 majors still treat courses in the new
subjects as outside the graph (docs/report/limitations.md).

The programs. The same table reader as programs.json (prereq.graph.requirements.parse_table, mark_electives).
The main table, the "General Curriculum ..." table if there is one, and the concentrations: the tables after a
"Concentrations" heading, each under its own h3 with a "Total Units" row (an elective list such as "Approved
Electives" has none and is read as part of the program). A concentration offered only at Solano (Business
Administration, Supply Chain Management) is left out. Codes: our 8 keep theirs (CS, CPE, ...); a new program's
code is its catalog URL slug (aerospace-engineering-bs).

The health checks (automated; a pass is not a verification):
  units          parsed units of the main table (each group's lower bound, notes included) against its "Total
                 Units" row; the same for the General Curriculum table and each concentration table
  lost amounts   a "Select ... N" row followed by another "Select" row whose amount the parser did not keep
                 (docs/report/limitations.md). The parser keeps such an amount in the "amount" of the groups it
                 covers (EE's "Select from the following: 15" over three lists), and its units count here
  free text      a "Select ..." row the parser read no option for ("Select any 3000-4000 level ART courses"); the
                 parser keeps it, with its units, in "free_text"
  tracks         an amount over several lists with a rule on which lists ("Select one track from the following",
                 "Select Emphasis Area of choice", "two different subdisciplines"): the plan does not check it
  skipped rows   a course row with no code the parser can read
  missing        a course in the requirements with no catalog node, even with the extra graph
Status: "fails" if the main table is missing, its parsed units are under 75% of its total, or more than half of
its courses are missing; "needs work" if any check fails; "pass" otherwise. Our 8 majors are checked on their
saved pages (data/raw/programs) with today's graph, the way programs.json is built.
"""
import html
import json
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

from prereq.graph import build as B
from prereq.graph.requirements import codes_in, link_amounts, mark_electives, parse_table, units_range
from prereq.parse.clauses import split_clauses
from prereq.parse.normalize import normalize
from prereq.scrape.extract import extract_block

PAGES = Path("data/raw/programs-all")
EXTRA_PAGES = Path("data/raw/semester-2026-extra")
CLAUSES = Path("data/interim/courses_clauses.json")
GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")
OUR_PAGES = Path("data/raw/programs")
OUT_GRAPH = Path("data/processed/graph_extra.json")
OUT_GRAPH_JS = Path("web/graph_extra_data.js")
OUT_PROGRAMS = Path("data/processed/programs_extra.json")
OUT_PROGRAM_JS = Path("web/programs")
OUT_HEALTH = Path("data/processed/program_health.json")
OUT_DOC = Path("docs/analysis/program_health.md")
OUT_INDEX_JS = Path("web/programs_index.js")

# What a major was checked with: the banner on the plan (docs/report/limitations.md, "Labels").
LEVELS = {1: "Checked against an example flowchart", 2: "Reviewed by hand, no example flowchart",
          3: "Automated checks passed, not verified", 4: "Needs work"}
COLLEGES = {"agriculture-food-environmental-sciences": "Agriculture, Food and Environmental Sciences",
            "architecture-environmental-design": "Architecture and Environmental Design", "business": "Business",
            "engineering": "Engineering", "interdisciplinary-programs": "Interdisciplinary Programs",
            "liberal-arts": "Liberal Arts", "science-mathematics": "Science and Mathematics"}
LIMITATIONS = "docs/report/limitations.md"     # cited by the report; the planner does not link it

# Our 8 majors: catalog URL slug -> (code, saved page). Their data stays in programs.json / programs_data.js.
OURS = {"computer-science-bs": "CS", "software-engineering-bs": "SE", "computer-engineering-bs": "CPE",
        "electrical-engineering-bs": "EE", "mechanical-engineering-bs": "ME", "mathematics-bs": "MATH",
        "statistics-bs": "STAT", "physics-bs": "PHYS"}
# Our majors with an example flowchart (data/raw/flowcharts/2026-28; docs/analysis/flowchart_check.md).
FLOWCHART = {"CS", "SE", "CPE", "EE", "ME"}
FAIL_SHARE = 0.75


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def page_text(soup):
    for s in soup(["script", "style"]):
        s.decompose()
    return re.sub(r"\s+", " ", html.unescape(soup.get_text(" ")))


# ---------------------------------------------------------------- the extra graph

def extra_rows():
    rows = []
    for path in sorted(EXTRA_PAGES.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for b in soup.select("div.courseblock"):
            r = extract_block(b, path.name)
            r["clauses"] = split_clauses(r["req_blob"])
            rows.append(r)
    return rows


def graph_patch():
    """(patch, combined nodes by id, combined aliases)."""
    base_rows = load(CLAUSES)
    g = load(GRAPH)
    B.SCRAPED_SUBJECTS.clear(); B.SCRAPED_SUBJECTS.update({"CSC", "MATH"})     # build()'s starting value
    nodes, edges = B.build(base_rows)
    assert nodes == g["nodes"] and edges == g["edges"], "build() on courses_clauses.json no longer gives graph.json"
    new_rows = extra_rows()
    have = {r["code"] for r in base_rows}
    clash = sorted(r["code"] for r in new_rows if r["code"] in have)
    assert not clash, f"courses already in today's data: {clash[:5]}"
    cnodes, cedges = B.build(base_rows + new_rows)
    alias = dict(B.ALIAS)
    old = {n["id"]: n for n in nodes}
    changed = [n for n in cnodes if old.get(n["id"]) != n]
    gone = sorted(set(old) - {n["id"] for n in cnodes})
    assert not gone, f"nodes the combined graph drops: {gone[:5]}"
    key = lambda e: (e["source"], e["target"], e["type"])
    eo, ec = {key(e) for e in edges}, {key(e) for e in cedges}
    patch = {
        "meta": {"base": str(GRAPH), "pages": str(EXTRA_PAGES), "subjects": sorted({r["code"].split()[0] for r in new_rows}),
                 "courses": len(new_rows),
                 "new_nodes": sum(n["id"] not in old for n in changed),
                 "changed_nodes": sorted(n["id"] for n in changed if n["id"] in old),
                 "note": "Planner only. graph.json + this patch = the graph for the new majors; our 8 majors never load it."},
        "nodes": changed,
        "edges_add": [{"source": s, "target": t, "type": ty} for s, t, ty in sorted(ec - eo)],
        "edges_remove": [{"source": s, "target": t, "type": ty} for s, t, ty in sorted(eo - ec)],
    }
    return patch, {n["id"]: n for n in cnodes}, alias


def apply_patch(graph, patch):
    """graph.json + patch, as the planner does it for a new major."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    for n in patch["nodes"]:
        nodes[n["id"]] = n
    key = lambda e: (e["source"], e["target"], e["type"])
    drop = {key(e) for e in patch["edges_remove"]}
    edges = [e for e in graph["edges"] if key(e) not in drop] + patch["edges_add"]
    return list(nodes.values()), sorted(edges, key=key)


# ---------------------------------------------------------------- program pages

def structure(soup):
    """(main table, general curriculum table or None, [(concentration name, table)], [(heading, table)])."""
    tables = soup.select("table.sc_courselist")
    if not tables:
        return None, None, [], []
    is_conc_head = lambda tag: tag.name in ("h2", "h3") and re.fullmatch(r"\s*Concentrations\s*", tag.get_text()) is not None
    has_conc = soup.find(is_conc_head) is not None
    gc, conc, other = None, [], []
    for t in tables[1:]:
        h = t.find_previous(["h2", "h3", "h4"])
        name = re.sub(r"\s+", " ", h.get_text(" ", strip=True)) if h else ""
        if h is not None and h.name == "h2":
            break                                            # "General Education (GE) Requirements"
        if name.lower().startswith("general curriculum"):
            gc = t
        elif has_conc and t.select_one("tr.listsum") is not None:
            conc.append((name, t))
        else:
            other.append((name, t))
    return tables[0], gc, conc, other


def total_of(table):
    for tr in table.select("tr.listsum"):
        m = re.search(r"Total Units (\d+)(?:\s*-\s*(\d+))?", normalize(tr.get_text(" ", strip=True)))
        if m:
            return [int(m.group(1)), int(m.group(2) or m.group(1))]
    return None


def parse_named(table, catalog, source, name, free=None):
    """parse_table, with the table's heading as the label of a group that has none (a table with no section
    header: Agricultural Systems Management, "Approved Electives")."""
    groups = parse_table(table, catalog, source, free)
    for g in groups:
        g["label"] = g["label"] or name
        g["section"] = g["section"] or name
    return groups


def lo(u):
    return (u or [0, 0])[0]


# an amount over several lists with a rule on which lists ("Select one track from the following", "Select Emphasis
# Area of choice", "courses from two different subdisciplines", "focus areas"): the rule is not modelled
TRACKS = re.compile(r"\btracks?\b|\bemphasis areas?\b|\bsubdisciplines?\b|\bfocus areas?\b", re.I)
FREE_WORDS = re.compile(r"\bany\b|\bcourses from List\b", re.I)


def row_checks(table, catalog, page, read=None, read_free=None):
    """Rows the parser skips or loses, each with its catalog line (page:line). read / read_free: Counters of
    the "Select" row texts the parser kept as an amount over its groups / as free text with its units."""
    read, read_free = read or Counter(), read_free or Counter()
    skipped, lost, free = [], [], []
    trs = [tr for tr in table.select("tr") if tr.select("td") and not set(tr.get("class") or []) & {"listsum", "hidden"}]
    text_of = lambda tr: normalize(tr.select("td")[0].get_text(" ", strip=True))
    is_select = lambda tr: tr.select_one("td.codecol") is None and text_of(tr).lower().startswith("select") \
        and not text_of(tr).lower().startswith("select from the list")
    where = lambda tr: f"{page.as_posix()}:{tr.sourceline}"
    section = label = None                    # as parse_table: an areaheader, then a plain label row
    is_free = lambda j: j + 1 >= len(trs) or "areaheader" in (trs[j + 1].get("class") or []) or (
        trs[j + 1].select_one("td.codecol") is None and not is_select(trs[j + 1]) and not text_of(trs[j + 1]).startswith("&"))
    units_of = lambda tr: units_range(tr.select_one("td.hourscol").get_text(" ", strip=True)) if tr.select_one("td.hourscol") else None
    merged = set()
    for i, tr in enumerate(trs):
        if i in merged:
            continue
        code_td = tr.select_one("td.codecol")
        text = text_of(tr)
        hours = units_range(tr.select_one("td.hourscol").get_text(" ", strip=True)) if tr.select_one("td.hourscol") else None
        if "areaheader" in (tr.get("class") or []):
            section, label = text.title(), None
            continue
        if code_td is not None and text and not codes_in(code_td.get_text(" ", strip=True), catalog):
            skipped.append({"text": text, "line": where(tr)})
        if code_td is None and not is_select(tr) and hours is None and not text.startswith("&"):
            label = text
        if not is_select(tr):
            continue
        under = (label or section or "").rstrip(":") or None
        nxt = trs[i + 1] if i + 1 < len(trs) else None
        flagged = (nxt is not None and is_select(nxt) and hours) or is_free(i)
        if flagged and hours and read[text] > 0:
            read[text] -= 1                       # kept as the amount of the groups that follow: not lost
            for j in range(i + 1, len(trs)):      # its sub-rows: those that name courses in words stay free text
                t2 = trs[j]
                if "areaheader" in (t2.get("class") or []) or units_of(t2):
                    break
                if t2.select_one("td.codecol") is not None or "blockindent" not in str(t2.select("td")[0]):
                    continue
                merged.add(j)
                x = text_of(t2)
                if FREE_WORDS.search(x) and not re.search(r"any course from List [A-Z] that was not taken", x):
                    free.append({"text": x, "units": None, "of": hours, "under": under, "line": where(t2), "read": True})
            label = None
            continue
        if flagged and hours and read_free[text] > 0:
            read_free[text] -= 1                  # kept as free text with its units: still free text
            for j in range(i + 1, len(trs)):
                t2 = trs[j]
                if "areaheader" in (t2.get("class") or []) or units_of(t2) or t2.select_one("td.codecol") is not None \
                        or "blockindent" not in str(t2.select("td")[0]):
                    break
                merged.add(j)
                text = f"{text} {text_of(t2)}"
            free.append({"text": text, "units": hours, "under": under, "line": where(tr), "read": True})
            label = None
            continue
        if nxt is not None and is_select(nxt) and hours and is_free(i + 1) and units_of(nxt) is None:
            # "Select from the following: 18" then "Select any 4000-5000 level CE or ENVE course ..." and no
            # option (Civil Engineering): one free-text requirement with the first row's amount, not two checks
            merged.add(i + 1)
            free.append({"text": f"{text} {text_of(nxt)}", "units": hours, "under": under, "line": where(tr)})
        elif nxt is not None and is_select(nxt) and hours and "following" in text.lower():
            # "Select from the following: 19" whose options the parser gives to the next "Select" row
            lost.append({"text": text, "units": hours, "under": under, "line": where(tr)})
        elif is_free(i) or (nxt is not None and is_select(nxt)):
            # a "Select any ..." row that names its courses in words ("Select any 3000-4000 level AGB courses")
            free.append({"text": text, "units": hours, "under": under, "line": where(tr)})
        label = None
    return skipped, lost, free


def table_record(label, table, groups, catalog, nodes, page, free_read=()):
    total = total_of(table)
    amounts = list({id(g["amount"]): g["amount"] for g in groups if g.get("amount")}.values())
    extra = amounts + [f for f in free_read if f["units"]]
    parsed = sum(lo(g["units"]) for g in groups) + sum(lo(a["units"]) for a in extra)
    parsed_max = sum((g["units"] or [0, 0])[1] for g in groups) + sum(a["units"][1] for a in extra if a["units"])
    unmatched = Counter(f["text"] for f in free_read)
    skipped, lost, free = row_checks(table, catalog, page, Counter(a["text"] for a in amounts), unmatched)
    for f in free_read:                           # free text the row checks did not flag: still not planned
        if unmatched[f["text"]] > 0 and not any(x["text"].startswith(f["text"]) for x in free):
            unmatched[f["text"]] -= 1
            free.append({"text": f["text"], "units": f["units"], "under": f["label"], "line": f["line"], "read": True})
    codes = sorted({c for g in groups for o in g["options"] for c in o})
    missing = [c for c in codes if c not in nodes or nodes[c].get("kind") != "catalog"]
    rec = {"table": label, "line": f"{page.as_posix()}:{table.sourceline}", "total": total, "parsed_units": parsed,
           "parsed_units_max": parsed_max, "units_ok": total is None or parsed == total[0], "courses": len(codes),
           "missing": missing, "lost_amounts": lost, "free_text": free, "skipped_rows": skipped,
           "no_options": [g["label"] for g in groups if g["kind"] in ("required", "choose") and not g["options"]],
           "tracks": [{"text": a["text"], "units": a["units"], "line": a["line"], "groups": len(a["groups"])}
                      for a in amounts if TRACKS.search(a["text"]) and len(a["groups"]) > 1]}
    rec["checks"] = plain_checks(rec)
    return rec


def units_text(u):
    return "" if not u else f"{u[0]}" if u[0] == u[1] else f"{u[0]}-{u[1]}"


def where_text(table):
    return {"main table": "the degree requirements", "general curriculum": "the General Curriculum"}.get(
        table, f"\u201c{table}\u201d")


# limitations.md entries that explain each kind of check (linked from the planner's banner for our 8 majors)
DOC_ANCHOR = {"lost_amount": "lost-amounts", "free_text": "free-text-lists", "unit_ranges": "unit-ranges",
              "units_short": "program-checks", "missing": "program-checks", "skipped_rows": "program-checks",
              "no_options": "program-checks", "tracks": "tracks"}


def plain_checks(r):
    """The failed checks of one table, in plain words: [{kind, text, line}] (the planner's banner)."""
    out, where = [], where_text(r["table"])
    for x in r["lost_amounts"]:
        out.append({"kind": "lost_amount", "line": x["line"],
                    "text": f"{units_text(x['units'])} units of {x['under'] or where} not read "
                            f"(catalog line \u201c{x['text']}\u201d)"})
    for x in r["free_text"]:
        out.append({"kind": "free_text", "line": x["line"],
                    "text": f"\u201c{x['text']}\u201d" + (f" ({units_text(x['units'])} units)" if x["units"] else
                                                            f" (part of {units_text(x['of'])} units)" if x.get("of") else "")
                            + f" in {x['under'] or where} is free text, not read as courses"})
    if r["total"] is not None and not r["units_ok"]:
        known = sum(x["units"][0] for x in r["lost_amounts"]) + sum((x["units"] or [0])[0] for x in r["free_text"]
                                                                    if not x.get("read"))
        short = r["total"][0] - r["parsed_units"] - known
        if short and r["parsed_units"] + known <= r["total"][0] <= r["parsed_units_max"] + known:
            out.append({"kind": "unit_ranges", "line": r["line"],
                        "text": f"Units in {where} are given as ranges that add up to "
                                f"{r['parsed_units'] + known}-{r['parsed_units_max'] + known}; the catalog total is "
                                f"{r['total'][0]} (the plan counts the low end of each range)"})
        elif short > 0:
            out.append({"kind": "units_short", "line": r["line"],
                        "text": f"{short} of the {r['total'][0]} units in {where} are in no requirement read"})
        elif short < 0:
            out.append({"kind": "units_short", "line": r["line"],
                        "text": f"{-short} units more than the {r['total'][0]} in {where} read"})
    if r["missing"]:
        out.append({"kind": "missing", "line": r["line"],
                    "text": f"{len(r['missing'])} course(s) in {where} have no catalog data: {', '.join(r['missing'][:6])}"})
    if r["skipped_rows"]:
        out.append({"kind": "skipped_rows", "line": r["skipped_rows"][0]["line"],
                    "text": f"{len(r['skipped_rows'])} course row(s) in {where} have no readable course code: "
                            + "; ".join(f"\u201c{x['text']}\u201d" for x in r["skipped_rows"][:3])})
    if r["no_options"]:
        out.append({"kind": "no_options", "line": r["line"],
                    "text": f"{len(r['no_options'])} requirement(s) in {where} list no course: {'; '.join(r['no_options'][:3])}"})
    for x in r["tracks"]:
        out.append({"kind": "tracks", "line": x["line"],
                    "text": f"\u201c{x['text']}\u201d ({units_text(x['units'])} units) in {where} sets a rule on "
                            f"which of its {x['groups']} lists to take from; the plan does not check that rule"})
    return out


def status_of(records, main):
    reasons, severe = [], []
    for r in records:
        if r["total"] is None and r is main:
            severe.append("no Total Units row in the main table")
        elif not r["units_ok"]:
            msg = f"{r['table']}: {r['parsed_units']} of {r['total'][0]} units read"
            (severe if r is main and r["parsed_units"] < FAIL_SHARE * r["total"][0] else reasons).append(msg)
        if r["missing"]:
            msg = f"{r['table']}: {len(r['missing'])} course(s) with no catalog data: {', '.join(r['missing'][:6])}"
            (severe if r is main and len(r["missing"]) > r["courses"] / 2 else reasons).append(msg)
        if r["lost_amounts"]:
            reasons.append(f"{r['table']}: {len(r['lost_amounts'])} amount(s) lost: "
                           + "; ".join(f"\"{x['text']}\" ({x['units'][0]})" for x in r["lost_amounts"][:3]))
        if r["free_text"]:
            reasons.append(f"{r['table']}: {len(r['free_text'])} free-text row(s) not read as options: "
                           + "; ".join(f"\"{x['text']}\"" for x in r["free_text"][:3]))
        if r["skipped_rows"]:
            reasons.append(f"{r['table']}: {len(r['skipped_rows'])} course row(s) with no readable code")
        if r["no_options"]:
            reasons.append(f"{r['table']}: {len(r['no_options'])} group(s) with no options")
        if r["tracks"]:
            reasons.append(f"{r['table']}: rule over {r['tracks'][0]['groups']} lists (\"{r['tracks'][0]['text']}\") "
                           f"not checked")
    return ("fails" if severe else "needs work" if reasons else "pass"), severe + reasons


def offered_at(text, name):
    m = re.search(re.escape(name) + r" Offered at: (.*?(?:Campus|College)(?:(?:,| and) [^.]*?(?:Campus|College))*)", text)
    return m.group(1) if m else None


def read_program(entry, code, catalog, nodes, page):
    """(program record for the planner, health record)."""
    soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
    main, gc, conc, other = structure(soup)
    text = page_text(BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser"))
    base = {"code": code, "name": entry["name"], "degree": entry["degree"], "college": entry["college"], "url": entry["url"],
            "page": page.as_posix(), "offered_at": entry.get("offered_at")}
    if main is None:
        return None, {**base, "status": "fails", "reasons": ["no requirements table"], "tables": [], "concentrations": []}
    fc, fg = [], []
    core = parse_table(main, catalog, "core", fc)
    gen = parse_table(gc, catalog, "general curriculum", fg) if gc is not None else []
    fo = [[] for _ in other]                     # free text of each extra table
    by_table = [parse_named(t, catalog, "core", name, fo[i]) for i, (name, t) in enumerate(other)]
    extra = [g for gs in by_table for g in gs]
    groups = core + gen + extra
    for k, g in enumerate(groups):
        g["id"] = f"{code}-g{k}"
    mark_electives(groups)
    link_amounts(groups, page.as_posix(), fc + fg + [f for v in fo for f in v])
    records = [table_record("main table", main, core, catalog, nodes, page, fc)]
    if gc is not None:
        records.append(table_record("general curriculum", gc, gen, catalog, nodes, page, fg))
    for i, (name, t) in enumerate(other):
        records.append(table_record(name, t, by_table[i], catalog, nodes, page, fo[i]))
    status, reasons = status_of(records, records[0])
    same = {(g["kind"], json.dumps(g["options"])): g["id"] for g in gen}
    concs, conc_health, excluded = [], [], []
    for name, t in conc:
        where = offered_at(text, name)
        if where is not None and "San Luis Obispo" not in where:
            excluded.append({"name": name, "offered_at": where, "reason": f"Offered at: {where} (catalog page); out of scope"})
            continue
        fx = []
        cg = mark_electives(parse_named(t, catalog, "concentration", name, fx))
        used = set()
        for k, g in enumerate(cg):
            gid = same.get((g["kind"], json.dumps(g["options"])))
            g["id"] = gid if gid and gid not in used else f"{code}-{slug(name)}-g{k}"
            used.add(g["id"])
        link_amounts(cg, page.as_posix(), fx)
        rec = table_record(name, t, cg, catalog, nodes, page, fx)
        cs, cr = status_of([rec], None)
        concs.append({"key": slug(name), "name": name, "source": f"{page.as_posix()}:{t.sourceline}", "groups": cg})
        conc_health.append({"key": slug(name), "name": name, "status": cs, "reasons": cr, "table": rec})
    prog = {**base, "catalog_total": {"text": f"Total Units {records[0]['total'][0]}" if records[0]["total"] else None,
                                      "min": records[0]["total"][0] if records[0]["total"] else None,
                                      "max": records[0]["total"][1] if records[0]["total"] else None,
                                      "source": records[0]["line"]},
            "groups": groups, "dominance": None}
    if gc is not None:
        h = gc.find_previous(["h2", "h3", "h4"])
        prog["general_curriculum"] = {"name": re.sub(r"\s+", " ", h.get_text(" ", strip=True)), "source": f"{page.as_posix()}:{gc.sourceline}"}
    if concs:
        prog["concentrations"] = concs
    health = {**base, "status": status, "reasons": reasons, "tables": records, "concentrations": conc_health,
              "excluded_concentrations": excluded}
    return prog, health


# ---------------------------------------------------------------- run

def run():
    """build() keeps state in module globals (ALIAS, SCRAPED_SUBJECTS) and only adds to SCRAPED_SUBJECTS: put both
    back afterwards, so another build() in the same process (a test rebuilding graph.json) is not affected."""
    saved = (dict(B.ALIAS), set(B.SCRAPED_SUBJECTS))
    try:
        return _run()
    finally:
        B.ALIAS.clear(); B.ALIAS.update(saved[0])
        B.SCRAPED_SUBJECTS.clear(); B.SCRAPED_SUBJECTS.update(saved[1])


def table_key(name):
    """The table a check belongs to, as the planner selects them: "core", "general curriculum" or a concentration key."""
    return {"main table": "core", "general curriculum": "general curriculum"}.get(name, name)


def banner(h, ours):
    """What the planner shows above the plan: the label level, every failed check in plain words, the notes.
    checks / notes carry the table they come from ("core", "general curriculum", another table's heading);
    a concentration's are under concentrations[key] and replace the General Curriculum's when it is chosen."""
    def one(records, table=None):
        checks, notes = [], []
        for r in records:
            t = table or table_key(r["table"])
            for c in r["checks"]:
                checks.append({"table": t, **c, **({"doc": f"{LIMITATIONS}#{DOC_ANCHOR[c['kind']]}"} if ours else {})})
            for k in ("lost_amounts", "free_text"):
                for x in r[k]:
                    notes.append({"table": t, "kind": k, "text": x["text"], "units": x["units"], "under": x["under"],
                                  "line": x["line"], **({"of": x["of"]} if x.get("of") else {})})
        return checks, notes
    checks, notes = one(h["tables"])
    level = (1 if h["flowchart"] else 2) if ours else (3 if h["status"] == "pass" else 4)
    out = {"level": level, "label": LEVELS[level], "checks": checks, "notes": notes, "concentrations": {}}
    for c in h["concentrations"]:
        cc, cn = one([c["table"]], "concentration")
        out["concentrations"][c["key"]] = {"status": c["status"], "checks": cc, "notes": cn}
    return out


def short_name(name):
    return re.sub(r"\s*\((?:BS|BA|BArch|BFA|BLA)\)$", "", name)


def _run():
    patch, nodes, alias = graph_patch()
    base_rows = load(CLAUSES)
    base_alias = B.crosslist_aliases(base_rows)
    base_catalog = {r["code"] for r in base_rows if r["code"] not in base_alias}
    base_nodes = {n["id"]: n for n in load(GRAPH)["nodes"]}
    all_catalog = {c for c, n in nodes.items() if n.get("kind") == "catalog"}
    manifest = load(PAGES / "MANIFEST.json")
    ours = load(PROGRAMS)
    programs, health = {}, []
    for entry in manifest["programs"]:
        s = entry["url"].rstrip("/").split("/")[-1]
        code = OURS.get(s)
        if code:
            B.ALIAS.clear(); B.ALIAS.update(base_alias)
            _, h = read_program(entry, code, base_catalog, base_nodes, OUR_PAGES / ours[code]["page"])
            h["ours"] = True
            h["flowchart"] = code in FLOWCHART
            assert {c["key"] for c in h["concentrations"]} == {c["key"] for c in ours[code].get("concentrations", [])} \
                or code == "EE", code      # EE's concentrations are not in programs.json (limitations.md)
        else:
            B.ALIAS.clear(); B.ALIAS.update(alias)
            p, h = read_program(entry, s, all_catalog, nodes, Path(entry["file"]))
            h["ours"] = False
            h["flowchart"] = False
            if p is not None:
                p["health"] = {"status": h["status"], **banner(h, False)}
                programs[s] = p
        health.append(h)
    res = {"source": str(PAGES / "MANIFEST.json"), "excluded": manifest["excluded"],
           "rule": {"fails": f"no main table, under {FAIL_SHARE:.0%} of its units read, or over half its courses with no catalog data",
                    "needs work": "any check fails", "pass": "every automated check passes; not a verification"},
           "programs": health}
    return patch, programs, res


def program_index(res):
    """web/programs_index.js: every SLO program for the major picker (grouped by college), its label level and,
    for a new major, the file the planner loads when it is chosen (only that one). Our 8 majors' banner data is
    here, since their requirements stay in programs_data.js; a new major's is in its own file."""
    ours = load(PROGRAMS)
    health = res["programs"]
    index = {"levels": LEVELS, "colleges": COLLEGES, "programs": []}
    for h in health:
        e = {"code": h["code"], "name": ours[h["code"]]["name"] if h["ours"] else short_name(h["name"]),
             "degree": h["degree"], "college": h["college"], "url": h["url"], "level": banner(h, h["ours"])["level"]}
        if h["ours"]:
            e["health"] = banner(h, True)               # our 8 majors' data stays in programs_data.js
        else:
            e["file"] = f"programs/{h['code']}.js"
        index["programs"].append(e)
    index["programs"].sort(key=lambda e: (e["college"], e["name"], e["degree"]))
    return index


def write(patch, programs, res):
    OUT_GRAPH.write_text(json.dumps(patch, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_GRAPH_JS.write_text("window.GRAPH_EXTRA = " + json.dumps(patch, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    OUT_PROGRAMS.write_text(json.dumps(programs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_PROGRAM_JS.mkdir(parents=True, exist_ok=True)
    for old in OUT_PROGRAM_JS.glob("*.js"):
        old.unlink()
    for code, p in programs.items():
        (OUT_PROGRAM_JS / f"{code}.js").write_text(
            "window.PROGRAMS = window.PROGRAMS || {};\nwindow.PROGRAMS[" + json.dumps(code) + "] = "
            + json.dumps(p, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    OUT_HEALTH.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    OUT_INDEX_JS.write_text("window.PROGRAM_INDEX = " + json.dumps(program_index(res), ensure_ascii=False, separators=(",", ":")) + ";\n",
                            encoding="utf-8")
    OUT_DOC.write_text(report(res, patch), encoding="utf-8")


def report(res, patch):
    P = res["programs"]
    L = ["# Every San Luis Obispo bachelor's program: automated checks", "",
         f"Generated by `prereq.graph.all_programs` from `{OUT_HEALTH}`; do not edit by hand.", "",
         "These are automated checks of how our requirements parser reads each catalog page. A pass means the checks "
         "found nothing; it does not mean the program was verified. Our majors CS, SE, CPE, EE and ME were also "
         "compared with an example flowchart (`docs/analysis/flowchart_check.md`); MATH, STAT and PHYS have none.", "",
         "## Rule", ""]
    for k, v in res["rule"].items():
        L.append(f"- **{k}**: {v}.")
    L += ["", "Checks: parsed units against each table's \"Total Units\" (main table, General Curriculum, each "
          "concentration); \"Select\" amounts lost to the parse gap; free-text \"Select\" rows read as no option; "
          "course rows with no readable code; courses with no catalog data even with the extra graph.", "",
          "## Counts", ""]
    by = Counter(p["status"] for p in P)
    L.append(f"- Programs: {len(P)} (San Luis Obispo); pass {by['pass']}, needs work {by['needs work']}, fails {by['fails']}.")
    cs = Counter(c["status"] for p in P for c in p["concentrations"])
    L.append(f"- Concentrations: {sum(cs.values())}; pass {cs['pass']}, needs work {cs['needs work']}, fails {cs['fails']}.")
    L.append(f"- Excluded, Solano campus only: {len(res['excluded'])} programs, "
             f"{sum(len(p.get('excluded_concentrations', [])) for p in P)} concentration(s).")
    L.append(f"- Extra graph: {patch['meta']['courses']} courses in {len(patch['meta']['subjects'])} subjects; "
             f"{patch['meta']['new_nodes']} new nodes, {len(patch['meta']['changed_nodes'])} changed, "
             f"{len(patch['edges_add'])} edges added, {len(patch['edges_remove'])} removed.")
    L += ["", "| College | Status | Programs |", "|---|---|---|"]
    by_college = Counter((p["college"], p["status"]) for p in P)
    for (col, st), n in sorted(by_college.items()):
        L.append(f"| {col} | {st} | {n} |")
    L += ["", "## Programs", ""]
    for p in sorted(P, key=lambda p: (p["college"], p["name"])):
        tag = f" (ours: {p['code']}{', flowchart' if p['flowchart'] else ''})" if p["ours"] else ""
        L.append(f"### {p['name']}{tag}: {p['status']}")
        L.append("")
        L.append(f"[{p['url']}]({p['url']}), `{p['page']}`")
        for r in p["reasons"]:
            L.append(f"- {r}")
        for c in p["concentrations"]:
            L.append(f"- Concentration {c['name']}: {c['status']}" + (": " + "; ".join(c["reasons"]) if c["reasons"] else ""))
        for c in p.get("excluded_concentrations", []):
            L.append(f"- Concentration {c['name']}: excluded ({c['reason']})")
        L.append("")
    L += ["## Excluded (Solano campus only)", ""]
    for e in res["excluded"]:
        L.append(f"- {e['name']}: {e['reason']} ({e['url']})")
    return "\n".join(L) + "\n"


def main():
    patch, programs, res = run()
    write(patch, programs, res)
    P = res["programs"]
    print("programs:", Counter(p["status"] for p in P), "concentrations:", Counter(c["status"] for p in P for c in p["concentrations"]))
    print(f"extra graph: {len(patch['nodes'])} nodes ({patch['meta']['new_nodes']} new), +{len(patch['edges_add'])} -{len(patch['edges_remove'])} edges;"
          f" changed: {patch['meta']['changed_nodes'][:10]}")


if __name__ == "__main__":
    main()
