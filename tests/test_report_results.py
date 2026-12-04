import json
import math
import shutil
from pathlib import Path

import pytest

from prereq.report import results as R

PROCESSED = Path("data/processed")
NAMES = ("simulation", "predict", "explain", "gnn")


def test_formatting_matches_the_page():
    # JavaScript toFixed rounds half up on the exact binary value; Math.round rounds .5 up.
    assert R.fixed(0.0625, 3) == "0.063"
    assert R.fixed(9.6, 2) == "9.60"
    assert R.pct(0.035) == "4%"
    assert R.signed(0.0) == "+0.000"
    assert R.signed(-0.0025) == "−0.003"
    assert R.pval(0.0004) == "<0.001"
    for f in (R.f3, R.signed, R.pct, R.pval):
        assert f(float("nan")) == "n/a"
        assert f(None) == "n/a"


@pytest.mark.skipif(not all((PROCESSED / f"{n}.json").exists() for n in NAMES), reason="analysis JSON not built")
def test_report_sections_in_page_order(tmp_path):
    for n in NAMES:
        shutil.copy(PROCESSED / f"{n}.json", tmp_path / f"{n}.json")
    gnn = json.loads((tmp_path / "gnn.json").read_text())
    gnn["summary"]["D"]["mae"] = [math.nan]
    (tmp_path / "gnn.json").write_text(json.dumps(gnn))
    text = R.render(tmp_path)
    order = ["## Headline figures", "## Degree length", "**Figure 1.**", "**Table 1.**", "**Table 2.**",
             "## Next-term advice", "**Table 3.**", "**Table 4.**", "## Method"]
    positions = [text.index(s) for s in order]
    assert positions == sorted(positions)
    assert "| **GNN + tabular** | " in text and " | n/a | " in text
    names = {m: r["name"] for m, r in json.loads((tmp_path / "simulation.json").read_text())["results"].items()}
    for code in json.loads((tmp_path / "explain.json").read_text())["advice"]:
        assert f"### {names.get(code, code)}\n" in text


def test_missing_inputs_say_so(tmp_path):
    text = R.render(tmp_path)
    for what in ("simulation", "prediction", "feature importance", "advising", "GNN"):
        assert f"No {what} results yet." in text
