"""docs/report/changes-after-fixes.md: the generator runs, and every number in it comes from the JSON."""
import json
import shutil
from pathlib import Path

import pytest

from prereq.report import changes as C

BEFORE, AFTER = Path("data/processed/before-fixes"), Path("data/processed")
HAVE = all((BEFORE / f"{n}.json").exists() and (AFTER / f"{n}.json").exists() for n in C.FILES)


def test_typed_values_are_refused():
    d = C.Doc()
    with pytest.raises(TypeError):
        d.n(0.5)
    with pytest.raises(TypeError):
        d.pct(0.5)
    with pytest.raises(TypeError):
        d.t("CSC 4161")
    assert d.n(C.V(0.0465, "x"), 3, sign=True) == "+0.047"
    assert d.n(C.V(-0.0025, "x"), 4, sign=True) == "−0.0025"
    assert d.pct(C.V(0.747, "x")) == "74.7%"


def test_numeric_tokens():
    assert C.numeric_tokens("CSC 4161 took 8.54 semesters (32/40, −0.031). 75%.") == \
        {"4161", "8.54", "32", "40", "−0.031", "75%"}


@pytest.mark.skipif(not HAVE, reason="analysis JSON not built")
def test_every_number_comes_from_the_json():
    text, used = C.render()
    allowed = set().union(*(C.numeric_tokens(u) for u in used))
    stray = C.numeric_tokens(text) - allowed
    assert not stray, f"numbers not read from the JSON: {sorted(stray)}"
    for heading in ("## What was fixed and why", "## Time to degree (simulation)", "## Senior-project options taken",
                    "## Critical courses (simulation)", "## Cross-major fragility", "## Quarter to semester",
                    "## Prediction of a late finish", "## Graph neural network",
                    "## Two report sentences that were fixed text"):
        assert heading in text
    assert "**The rule uses AUC only.**" in text and "**Outside the rule" in text


@pytest.mark.skipif(not HAVE, reason="analysis JSON not built")
def test_numbers_follow_the_json(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    before.mkdir()
    after.mkdir()
    for n in C.FILES:
        shutil.copy(BEFORE / f"{n}.json", before / f"{n}.json")
        shutil.copy(AFTER / f"{n}.json", after / f"{n}.json")
    sim = json.loads((after / "simulation.json").read_text())
    sim["results"]["CS"]["mean_terms"] = 12.34
    (after / "simulation.json").write_text(json.dumps(sim))
    gnn = json.loads((after / "gnn.json").read_text())
    gnn["comparisons"]["D - F"]["mae"]["mean"] = -0.4321
    (after / "gnn.json").write_text(json.dumps(gnn))
    text, _ = C.render(before, after)
    assert "→ 12.34 |" in text
    assert "to −0.4321 semesters" in text


def test_missing_inputs_say_so(tmp_path):
    text, _ = C.render(tmp_path, tmp_path)
    assert "Missing inputs:" in text and "before-fixes/simulation.json" in text
