"""Bundle the analysis results for web/results.html.

Reads the JSON files written by simulate, predict, explain and gnn, keeps the parts the results page
shows, and writes web/results_data.js as window.RESULTS = {...}. Re-run after any of those analyses.

Run: PYTHONPATH=src python -m prereq.web.export_results
"""
import json
from pathlib import Path

PROCESSED = Path("data/processed")
OUT_JS = Path("web/results_data.js")


def read(name):
    path = PROCESSED / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def main():
    sim, pred, expl, gnn = read("simulation"), read("predict"), read("explain"), read("gnn")
    out = {}
    if sim:
        out["simulation"] = {
            "cohort": sim["options"].get("cohort"),
            "majors": {m: {k: r[k] for k in ("name", "deterministic_terms", "mean_terms", "on_time", "within_10",
                                             "distribution", "critical_courses")}
                       for m, r in sim["results"].items()}}
    if pred:
        out["predict"] = {k: pred[k] for k in ("snapshot", "late_by_major", "structure_gain", "per_major")}
    if expl:
        out["explain"] = {"snapshot": expl["snapshot"], "repeats": expl["repeats"],
                          "importance": {m: {"auc_drop": r["auc_drop"], "auc_drop_by_major": r["auc_drop_by_major"]}
                                         for m, r in expl["importance"].items()},
                          "risk_model": expl["risk_model"], "advice": expl["advice"]}
    if gnn:
        out["gnn"] = {k: gnn[k] for k in ("snapshot", "decision_rule", "models", "summary", "per_major_auc",
                                          "comparisons", "seconds", "verdict", "attribution", "conclusion")}
    missing = [n for n in ("simulation", "predict", "explain", "gnn") if n not in out]
    # NaN is not valid in JSON or JavaScript literals; the page shows null as "n/a".
    text = json.dumps(out, separators=(",", ":")).replace("NaN", "null")
    OUT_JS.write_text("window.RESULTS = " + text + ";\n", encoding="utf-8")
    print(f"-> {OUT_JS} ({OUT_JS.stat().st_size // 1024} KB)" + (f"; missing: {', '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
