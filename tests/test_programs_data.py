"""web/programs_data.js: every major the planner offers, with requirements and dominance."""
import json
from pathlib import Path

import pytest

PROGRAMS_JS = Path("web/programs_data.js")
DOMINANCE_JS = Path("web/dominance_data.js")


def load_js(path):
    text = path.read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1:].strip().rstrip(";"))


@pytest.fixture(scope="module")
def programs():
    if not PROGRAMS_JS.exists():
        pytest.skip("run: PYTHONPATH=src python -m prereq.web.export_programs")
    return load_js(PROGRAMS_JS)


def test_eight_majors(programs):
    assert set(programs) == {"CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"}
    for p in programs.values():
        assert p["groups"] and p["dominance"]["essential"]


def test_cs_matches_single_major_analysis(programs):
    # The per-major export must agree with the original CS-only dominance file.
    assert programs["CS"]["dominance"]["essential"] == load_js(DOMINANCE_JS)["essential"]


def test_catalog_total_is_read_from_the_cited_catalog_line():
    import json
    import re
    from pathlib import Path
    programs = json.loads(Path("data/processed/programs.json").read_text(encoding="utf-8"))
    for key, prog in programs.items():
        tot = prog["catalog_total"]
        path, line = tot["source"].rsplit(":", 1)
        text = Path(path).read_text(encoding="utf-8").split("\n")[int(line) - 1]
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text).replace("&#8211;", "-"))
        assert tot["text"] in plain, key
        assert tot["min"] <= tot["max"]
