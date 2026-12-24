"""Export every major's requirements and dominance results for the web app.

Writes web/programs_data.js as window.PROGRAMS = { CODE: { name, catalog_total, groups, dominance } }.
The web app picks the student's major from this file; requirements_data.js and
dominance_data.js stay as the Computer Science fallback.

CS, CPE, ME and EE also get general_curriculum { name, source } and concentrations [{ key, name, source, groups,
dominance }]. A concentration's groups replace the General Curriculum groups (source "general curriculum"),
in the same place, at the end of the list (with_concentration); its dominance is computed on that list.

Run: PYTHONPATH=src python -m prereq.web.export_programs
"""
import json
import time
from pathlib import Path

from prereq.analysis.choice import with_major
from prereq.analysis.dominance import analyse, load_js

GRAPH_JS = Path("web/graph_data.js")
PROGRAMS_JSON = Path("data/processed/programs.json")
OUT_JS = Path("web/programs_data.js")


def with_concentration(prog, conc):
    """The degree's groups with the General Curriculum replaced by the concentration's groups."""
    return [g for g in prog["groups"] if g["source"] != "general curriculum"] + conc["groups"]


def dominance(graph, name, groups):
    res = analyse(with_major(graph, name), {"degree": f"BS {name}", "groups": groups})   # choice.for_major
    return res, {
        "essential": res["essential"],
        # Only courses that block something: keeps the file small.
        "dominates": {r["course"]: r["dominates"] for r in res["rows"] if r["dominates"] > 0},
        "immediate_dominators": {c: v for c, v in res["immediate_dominators"].items() if v},
    }


def main():
    graph = load_js(GRAPH_JS)
    programs = json.loads(PROGRAMS_JSON.read_text(encoding="utf-8"))
    out = {}
    for code, prog in programs.items():
        t = time.time()
        res, dom = dominance(graph, prog["name"], prog["groups"])
        out[code] = {
            "name": prog["name"],
            "catalog_total": prog.get("catalog_total"),
            "groups": prog["groups"],
            "dominance": dom,
        }
        mism = len(res["check"]["mismatches"])
        print(f"{code:5} {prog['name']:24} essential {len(res['essential']):3}  mismatches {mism}  {time.time() - t:.1f}s")
        if prog.get("concentrations"):
            out[code]["general_curriculum"] = prog["general_curriculum"]
            out[code]["concentrations"] = []
            for conc in prog["concentrations"]:
                res, dom = dominance(graph, prog["name"], with_concentration(prog, conc))
                out[code]["concentrations"].append({**conc, "dominance": dom})
                print(f"      {conc['name'][:40]:40} essential {len(res['essential']):3}  mismatches {len(res['check']['mismatches'])}")
    OUT_JS.write_text("window.PROGRAMS = " + json.dumps(out, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"-> {OUT_JS} ({OUT_JS.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
