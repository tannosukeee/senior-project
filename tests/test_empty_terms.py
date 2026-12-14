"""The page's sparse-term diagnosis (sparseTerms in web/index.html, which the plan view's note under a sparse term
reads) agrees with the stored results of docs/analysis/empty_terms.md on every web-planner case.

data/processed/empty_terms_web.json holds the cases and the plans scripts/empty_terms.py built for them (the
e2e baseline, the flowchart plans, the 64-student grid). Here scripts/empty_terms.mjs runs the same cases again
with the current page: every plan, its terms' standing, its sparse terms with the reasons for each waiting course,
the movable courses (none) and the end must be identical."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORED = ROOT / "data/processed/empty_terms_web.json"


def test_page_diagnosis_matches_the_stored_results(tmp_path):
    stored = json.loads(STORED.read_text(encoding="utf-8"))
    cin, cout = tmp_path / "cases.json", tmp_path / "plans.json"
    cin.write_text(json.dumps(stored["cases"]))
    subprocess.run(["node", "scripts/empty_terms.mjs", "--cases", str(cin), "--out", str(cout)], check=True, cwd=ROOT)
    got = json.loads(cout.read_text())
    assert len(got) == len(stored["plans"]) == 96
    for g, s in zip(got, stored["plans"]):
        for k in ("terms", "sparse", "movable", "end", "paired", "unscheduled"):
            assert g[k] == s[k], f"{s['source']} {s['id']}: {k} differs"
    assert got == stored["plans"]
    sparse = [x for p in got for x in p["sparse"]]
    assert sparse and all(w["reasons"] for x in sparse for w in x["waiting"])
    assert not any(p["movable"] for p in got)
