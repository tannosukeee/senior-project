import json
import re
from pathlib import Path

import pytest

from prereq.parse.normalize import normalize

DATA = Path("data/interim/courses_clauses.json")
CODE = re.compile(r"\b[A-Z]{2,4}\s+\d{3,4}[A-Z]?\b")


def codes(s):
    return [re.sub(r"\s+", " ", m) for m in CODE.findall(s)]


@pytest.fixture(scope="module")
def prereqs():
    if not DATA.exists():
        pytest.skip("There is no courses_clauses.json, run clauses.py first")
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    return [(r["code"], r["clauses"]["prereq"]) for r in rows if r["clauses"]["prereq"]]


def test_no_nbsp_left(prereqs):
    bad = [c for c, s in prereqs if "\xa0" in normalize(s)]
    assert bad == []


def test_no_space_before_punct(prereqs):
    bad = [c for c, s in prereqs if re.search(r" [,;.:)]", normalize(s))]
    assert bad == []


def test_codes_preserved(prereqs):
    bad = [c for c, s in prereqs if codes(normalize(s)) != codes(s)]
    assert bad == []
