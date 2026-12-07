"""data/processed/planner_cases.json is what scripts/planner_cases.mjs writes for the current planner and data.
If this fails after a planner change, look at the difference, then rerun the script and commit its output."""
import json
import shutil
import subprocess

import pytest


def test_committed_planner_cases_match_a_fresh_run(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    fresh = tmp_path / "planner_cases.json"
    subprocess.run(["node", "scripts/planner_cases.mjs", "--out", str(fresh)], capture_output=True, text=True, check=True)
    committed = json.loads(open("data/processed/planner_cases.json", encoding="utf-8").read())
    new = json.loads(fresh.read_text(encoding="utf-8"))
    assert [c["label"] for c in new["cases"]] == [c["label"] for c in committed["cases"]]
    for a, b in zip(committed["cases"], new["cases"]):
        assert a == b, a["label"]
