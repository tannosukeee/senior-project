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
  lost amounts   a "Select ... N" row directly followed by another "Select" row: the parser starts a new group
                 at the second one and the first one's amount is lost (docs/report/limitations.md)
  free text      a "Select ..." row the parser read no option for ("Select any 3000-4000 level ART courses")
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
from prereq.graph.requirements import codes_in, mark_electives, parse_table, units_range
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


def parse_named(table, catalog, source, name):
    """parse_table, with the table's heading as the label of a group that has none (a table with no section
    header: Agricultural Systems Management, "Approved Electives")."""
    groups = parse_table(table, catalog, source)
    for g in groups:
        g["label"] = g["label"] or name
        g["section"] = g["section"] or name
    return groups


def lo(u):
    return (u or [0, 0])[0]


def row_checks(table, catalog, page):
    """Rows the parser skips or loses, each with its catalog line (page:line)."""
    skipped, lost, free = [], [], []
    trs = [tr for tr in table.select("tr") if tr.select("td") and not set(tr.get("class") or []) & {"listsum", "hidden"}]
    text_of = lambda tr: normalize(tr.select("td")[0].get_text(" ", strip=True))
    is_select = lambda tr: tr.select_one("td.codecol") is None and text_of(tr).lower().startswith("select") \
        and not text_of(tr).lower().startswith("select from the list")
    where = lambda tr: f"{page.as_posix()}:{tr.sourceline}"
    for i, tr in enumerate(trs):
        code_td = tr.select_one("td.codecol")
        text = text_of(tr)
        hours = units_range(tr.select_one("td.hourscol").get_text(" ", strip=True)) if tr.select_one("td.hourscol") else None
        if code_td is not None and text and not codes_in(code_td.get_text(" ", strip=True), catalog):
            skipped.append({"text": text, "line": where(tr)})
        if not is_select(tr):
            continue
        nxt = trs[i + 1] if i + 1 < len(trs) else None
        if nxt is not None and is_select(nxt) and hours:
            lost.append({"text": text, "units": hours, "line": where(tr)})
        elif nxt is None or "areaheader" in (nxt.get("class") or []) or (
                nxt.select_one("td.codecol") is None and not is_select(nxt) and not text_of(nxt).startswith("&")):
            free.append({"text": text, "units": hours, "line": where(tr)})
    return skipped, lost, free


def table_record(label, table, groups, catalog, nodes, page):
    total = total_of(table)
    parsed = sum(lo(g["units"]) for g in groups)
    skipped, lost, free = row_checks(table, catalog, page)
    codes = sorted({c for g in groups for o in g["options"] for c in o})
    missing = [c for c in codes if c not in nodes or nodes[c].get("kind") != "catalog"]
    return {"table": label, "line": f"{page.as_posix()}:{table.sourceline}", "total": total, "parsed_units": parsed,
            "units_ok": total is None or parsed == total[0], "courses": len(codes), "missing": missing,
            "lost_amounts": lost, "free_text": free, "skipped_rows": skipped,
            "no_options": [g["label"] for g in groups if g["kind"] in ("required", "choose") and not g["options"]]}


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
    core = parse_table(main, catalog, "core")
    gen = parse_table(gc, catalog, "general curriculum") if gc is not None else []
    extra = [g for name, t in other for g in parse_named(t, catalog, "core", name)]
    groups = core + gen + extra
    for k, g in enumerate(groups):
        g["id"] = f"{code}-g{k}"
    mark_electives(groups)
    records = [table_record("main table", main, core, catalog, nodes, page)]
    if gc is not None:
        records.append(table_record("general curriculum", gc, gen, catalog, nodes, page))
    for (name, t) in other:
        records.append(table_record(name, t, parse_named(t, catalog, "core", name), catalog, nodes, page))
    status, reasons = status_of(records, records[0])
    same = {(g["kind"], json.dumps(g["options"])): g["id"] for g in gen}
    concs, conc_health, excluded = [], [], []
    for name, t in conc:
        where = offered_at(text, name)
        if where is not None and "San Luis Obispo" not in where:
            excluded.append({"name": name, "offered_at": where, "reason": f"Offered at: {where} (catalog page); out of scope"})
            continue
        cg = mark_electives(parse_named(t, catalog, "concentration", name))
        used = set()
        for k, g in enumerate(cg):
            gid = same.get((g["kind"], json.dumps(g["options"])))
            g["id"] = gid if gid and gid not in used else f"{code}-{slug(name)}-g{k}"
            used.add(g["id"])
        rec = table_record(name, t, cg, catalog, nodes, page)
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
        else:
            B.ALIAS.clear(); B.ALIAS.update(alias)
            p, h = read_program(entry, s, all_catalog, nodes, Path(entry["file"]))
            h["ours"] = False
            h["flowchart"] = False
            if p is not None:
                p["health"] = {"status": h["status"], "reasons": h["reasons"],
                               "notes": [{"table": r["table"], **x, "kind": k} for r in h["tables"]
                                         for k in ("lost_amounts", "free_text") for x in r[k]],
                               "concentrations": {c["key"]: {"status": c["status"], "reasons": c["reasons"],
                                                             "notes": [{**x, "kind": k} for k in ("lost_amounts", "free_text") for x in c["table"][k]]}
                                                  for c in h["concentrations"]}}
                programs[s] = p
        health.append(h)
    res = {"source": str(PAGES / "MANIFEST.json"), "excluded": manifest["excluded"],
           "rule": {"fails": f"no main table, under {FAIL_SHARE:.0%} of its units read, or over half its courses with no catalog data",
                    "needs work": "any check fails", "pass": "every automated check passes; not a verification"},
           "programs": health}
    return patch, programs, res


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
