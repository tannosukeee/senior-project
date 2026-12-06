"""Export every major's requirements and dominance results for the web app.

Writes web/programs_data.js as window.PROGRAMS = { CODE: { name, catalog_total, groups, dominance } }.
The web app picks the student's major from this file; requirements_data.js and
dominance_data.js stay as the Computer Science fallback.

Run: PYTHONPATH=src python -m prereq.web.export_programs
"""
import json
import time
from pathlib import Path

from prereq.analysis.dominance import analyse, load_js

GRAPH_JS = Path("web/graph_data.js")
PROGRAMS_JSON = Path("data/processed/programs.json")
OUT_JS = Path("web/programs_data.js")


def main():
    graph = load_js(GRAPH_JS)
    programs = json.loads(PROGRAMS_JSON.read_text(encoding="utf-8"))
    out = {}
    for code, prog in programs.items():
        t = time.time()
        res = analyse(graph, {"degree": f"BS {prog['name']}", "groups": prog["groups"]})
        out[code] = {
            "name": prog["name"],
            "catalog_total": prog.get("catalog_total"),
            "groups": prog["groups"],
            "dominance": {
                "essential": res["essential"],
                # Only courses that block something: keeps the file small.
                "dominates": {r["course"]: r["dominates"] for r in res["rows"] if r["dominates"] > 0},
                "immediate_dominators": {c: v for c, v in res["immediate_dominators"].items() if v},
            },
        }
        mism = len(res["check"]["mismatches"])
        print(f"{code:5} {prog['name']:24} essential {len(res['essential']):3}  mismatches {mism}  {time.time() - t:.1f}s")
    OUT_JS.write_text("window.PROGRAMS = " + json.dumps(out, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"-> {OUT_JS} ({OUT_JS.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
