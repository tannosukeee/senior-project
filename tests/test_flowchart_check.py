"""The flowchart check (prereq.evaluation.flowchart_check): the hand transcriptions of the example flowcharts published
by Cal Poly College of Engineering Student Services (2026-2028 semester catalog), pinned to the values checked by
hand, and the comparison outputs.

PINS holds every term checked against the images: csc-general and csc-aiml in full (checked by the author after a
first pass by a second reader, no corrections), one term per other file, drawn with random.Random(2026) over the
files in sorted path order (checked the same way, no corrections), and ee-power in full (checked by the second
reader and confirmed by the author). Each term: the units printed under it, then each box as "type: codes (units) [GE tag]".
A change to a pinned term must come with a new check against the image.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from prereq.evaluation import flowchart_check as F

PINS = {
    '4-Year/CSC/csc-general.json Y1 F': [
        '14',
        'course: CSC/CPE 1000 (1)',
        'course: CSC/CPE 1024 (2)',
        'choice: MATH 1261 / MATH 1264 (4) [GE 2]',
        'elective: Life Science Support Elective (4) [GE 5B]',
        'ge: 1A (3)',
    ],
    '4-Year/CSC/csc-general.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'choice: MATH 1262 / MATH 1265 (4)',
        'choice: PHYS 1141 / CHEM 1120 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/CSC/csc-general.json Y2 F': [
        '13',
        'course: CSC 2001 (3)',
        'course: CSC 2001L (1)',
        'course: MATH 1151 (3)',
        'ge: 1C (3)',
        'ge: 3A (3)',
    ],
    '4-Year/CSC/csc-general.json Y2 SP': [
        '15',
        'course: CSC/CPE 2050 (3)',
        'course: CPE 2300 (3)',
        'course: MATH 2031 (3)',
        'ge: 3B (3)',
        'ge: 4A (3)',
    ],
    '4-Year/CSC/csc-general.json Y3 F': [
        '17',
        'course: CSC 3001 (4)',
        'course: CSC/CPE 3201 (3)',
        'course: CSC 3449 (4)',
        'ge: 4B (3)',
        'ge: 6 (3)',
    ],
    '4-Year/CSC/csc-general.json Y3 SP': [
        '17',
        'course: CSC 3100 (4)',
        'course: CSC 3300 (3)',
        'elective: Technical Elective (4)',
        'course: STAT 3210 (3) [GE UD /5]',
        'ge: UD 4 (3)',
    ],
    '4-Year/CSC/csc-general.json Y4 F': [
        '16',
        'course: CSC/CPE 4553 (3)',
        'elective: Technical Elective (4)',
        'choice: WGQS 3350 / WGQS 3351 (4)',
        'course: PHIL 3323 (3) [GE UD 3]',
        'elective: Approved External Elective (2)',
    ],
    '4-Year/CSC/csc-general.json Y4 SP': [
        '13',
        'course: CSC 4460 (2)',
        'elective: Technical Elective (4)',
        'elective: Technical Elective (4)',
        'elective: Approved External Elective (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y1 F': [
        '14',
        'course: CSC/CPE 1000 (1)',
        'course: CSC/CPE 1024 (2)',
        'choice: MATH 1261 / MATH 1264 (4) [GE 2]',
        'elective: Life Science Support Elective (4) [GE 5B]',
        'ge: 1A (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'choice: MATH 1262 / MATH 1265 (4)',
        'choice: PHYS 1141 / CHEM 1120 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y2 F': [
        '12-13',
        'course: CSC 2001 (3)',
        'course: CSC 2001L (1)',
        'elective: External Elective (2-3)',
        'course: MATH 1151 (3)',
        'ge: 1C (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y2 SP': [
        '15',
        'course: CSC/CPE 2050 (3)',
        'course: CPE 2300 (3)',
        'course: MATH 2031 (3)',
        'ge: 3A (3)',
        'ge: 3B (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y3 F': [
        '17',
        'course: CSC 3001 (4)',
        'course: CSC 3449 (4)',
        'course: MATH 2621 (3)',
        'course: STAT 3210 (3) [GE UD 2/5]',
        'ge: 4A (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y3 SP': [
        '17',
        'course: CSC 3100 (4)',
        'course: CSC/CPE 3201 (3)',
        'course: DATA 3301 (4)',
        'course: PHIL 3323 (3) [GE UD 3]',
        'ge: 6 (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y4 F': [
        '16-17',
        'course: CSC 3300 (3)',
        'course: CSC/CPE 4553 (3)',
        'choice: CSC 4610 / CSC 4667 / CSC 4820 / CSC 4880 (4)',
        'elective: Concentration Elective (3-4)',
        'ge: 4B (3)',
    ],
    '4-Year/CSC/csc-aiml.json Y4 SP': [
        '13',
        'senior_project_choice: CSC 4460 / CSC 4461 (2)',
        'elective: Concentration Elective (4)',
        'choice: WGQS 3350 / WGQS 3351 (4)',
        'ge: UD 4 (3)',
    ],
    '4-Year/CPE/cpe-architecture.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'course: MATH 1262 (4)',
        'course: PHYS 1141 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/CPE/cpe-embedded.json Y3 SP': [
        '16',
        'course: CPE 3160 (3)',
        'course: CPE 4464 (3)',
        'course: EE 2328 (4)',
        'choice: STAT 3310 / STAT 3210 (3) [GE UD 2/5]',
        'ge: 6 (3)',
    ],
    '4-Year/CPE/cpe-general.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'course: MATH 1262 (4)',
        'course: PHYS 1141 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/CPE/cpe-hardware.json Y2 SP': [
        '16',
        'course: CSC 2050 (3)',
        'course: EE 2211 & EE 2241 (3+1)',
        'elective: Math & Science Concentration Course (3)',
        'ge: 3B (3)',
        'ge: 4A (3)',
    ],
    '4-Year/CPE/cpe-robotics.json Y4 F': [
        '16',
        'course: CPE 4460 (3)',
        'course: ME 2212 (3)',
        'elective: Robotics Elective (3)',
        'choice: WGQS 3350 / WGQS 3351 (4)',
        'ge: 4B (3)',
    ],
    '4-Year/CPE/cpe-security.json Y4 SP': [
        '13',
        'course: CSC 4261 (3)',
        'course: CPE 4464 (3)',
        'elective: Concentration Elective (4)',
        'ge: UD 4 (3)',
    ],
    '4-Year/CPE/cpe-systems.json Y4 SP': [
        '13-14',
        'course: CPE 4461 (3)',
        'course: CPE 4669 (4)',
        'choice: CSC 4310 / CSC 4554 / CPE 4465 (3-4)',
        'ge: UD 4 (3)',
    ],
    '4-Year/CSC/csc-data.json Y2 SP': [
        '15',
        'course: CSC/CPE 2050 (3)',
        'course: CPE 2300 (3)',
        'course: MATH 2031 (3)',
        'ge: 3B (3)',
        'ge: 4A (3)',
    ],
    '4-Year/CSC/csc-game.json Y1 F': [
        '14',
        'course: CSC/CPE 1000 (1)',
        'course: CSC/CPE 1024 (2)',
        'choice: MATH 1261 / MATH 1264 (4) [GE 2]',
        'elective: Life Science Support Elective (4) [GE 5B]',
        'ge: 1A (3)',
    ],
    '4-Year/CSC/csc-graphics.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'choice: MATH 1262 / MATH 1265 (4)',
        'choice: PHYS 1141 / CHEM 1120 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/CSC/csc-security.json Y1 SP': [
        '15',
        'course: CSC 1001 (3)',
        'course: CSC 1001L (1)',
        'choice: MATH 1262 / MATH 1265 (4)',
        'choice: PHYS 1141 / CHEM 1120 (4) [GE 5A & 5C]',
        'ge: 1B (3)',
    ],
    '4-Year/EE/ee-electronics.json Y3 F': [
        '18',
        'course: EE 3306 & EE 3306L (3+1)',
        'course: EE 3302 & EE 3302L (3+1)',
        'course: EE 3335 & EE 3335L (3+1)',
        'ge: 4B (3)',
        'ge: 3A (3)',
    ],
    '4-Year/EE/ee-general.json Y1 SP': [
        '15',
        'course: CSC 1001 & CSC 1001L (3+1)',
        'course: MATH 1262 (4)',
        'course: PHYS 1143 (4)',
        'ge: 1B (3)',
    ],
    '4-Year/EE/ee-power.json Y1 F': [
        '16',
        'course: EE 1111 & EE 1111L (1+1)',
        'course: MATH 1261 (4) [GE 2]',
        'course: PHYS 1141 (4) [GE 5A & 5C]',
        'ge: 1A (3)',
        'ge: 6 (3)',
    ],
    '4-Year/EE/ee-power.json Y1 SP': [
        '15',
        'course: CSC 1001 & CSC 1001L (3+1)',
        'course: MATH 1262 (4)',
        'course: PHYS 1143 (4)',
        'ge: 1B (3)',
    ],
    '4-Year/EE/ee-power.json Y2 F': [
        '18',
        'course: EE 2211 & EE 2241 (3+1)',
        'course: CPE 2300 (3)',
        'course: CPE 2301 (1)',
        'course: BIO 2213 (3) [GE 5B]',
        'course: MATH 2341 (4)',
        'ge: 1C (3)',
    ],
    '4-Year/EE/ee-power.json Y2 SP': [
        '16',
        'course: EE 2212 (3)',
        'course: EE 2328 (4)',
        'course: MATH 2263 (3)',
        'ge: 3B (3)',
        'ge: 4A (3)',
    ],
    '4-Year/EE/ee-power.json Y3 F': [
        '18',
        'course: EE 3306 & EE 3306L (3+1)',
        'course: EE 3302 & EE 3302L (3+1)',
        'course: EE 3335 & EE 3335L (3+1)',
        'ge: 4B (3)',
        'ge: 3A (3)',
    ],
    '4-Year/EE/ee-power.json Y3 SP': [
        '18',
        'course: EE 3308 & EE 3308L (3+1)',
        'course: EE 3329 (4)',
        'course: EE 3255 & EE 3255L (3+1)',
        'ge: UD 4 (3)',
        'ge: UD 3 (3)',
    ],
    '4-Year/EE/ee-power.json Y4 F': [
        '13',
        'course: EE 4461 (1)',
        'senior_project_choice: EE 4463 / EE 4465 (1)',
        'course: EE 4459 (1)',
        'course: EE 4314 & EE 4314L (3+1)',
        'choice: EE 4406 / EE 4410 (3)',
        'course: STAT 3310 (3) [GE UD 2/5]',
    ],
    '4-Year/EE/ee-power.json Y4 SP': [
        '14',
        'course: EE 4462 (1)',
        'senior_project_choice: EE 4464 / EE 4466 (1)',
        'elective: EE Technical Elective (3)',
        'elective: EE Technical Elective (3)',
        'elective: EE Technical Elective (2-3)',
        'elective: EE Tech Elective -or- Lower-Division Elective (3-4)',
    ],
    '4-Year/ME/me-energy.json Y1 F': [
        '16',
        'course: ME 1125 (1)',
        'course: ME 1148 (2)',
        'course: IME 1143 (2)',
        'course: MATH 1261 (4) [GE 2]',
        'course: CHEM 1120 (4) [GE 5A & 5C]',
        'ge: 1A (3)',
    ],
    '4-Year/ME/me-general.json Y4 SP': [
        '17',
        'course: ME 4440 (3)',
        'course: ME 4461 (2)',
        'course: ME 4417 (3)',
        'elective: Technical Elective (3)',
        'elective: Technical Elective (3)',
        'ge: UD 3 (3)',
    ],
    '4-Year/ME/me-manufacturing.json Y3 SP': [
        '17',
        'course: ME 3341 & ME 3342 (3+1)',
        'course: ME 3329 (3)',
        'course: ME 3317 (4)',
        'choice: BIO 1111 / BIO 2213 / BIO 2215 / BIO 2217 (3) [GE 5B]',
        'ge: 4B (3)',
    ],
    '4-Year/ME/me-mechatronics.json Y2 SP': [
        '17',
        'course: ME 2212 (3)',
        'course: MATE 1220 & MATE 1215 (2+1)',
        'course: EE 2115 & EE 2115L (3+1)',
        'course: MATH 2341 (4)',
        'ge: 4A (3)',
    ],
    '4-Year/ME/me-sustainable.json Y4 F': [
        '15',
        'course: ME 4465 (2)',
        'course: ME 4457 (3)',
        'course: ME 3317 (4)',
        'course: ME 4456 (3)',
        'choice: BIO 1111 / BIO 2213 / BIO 2215 / BIO 2217 (3) [GE 5B]',
    ],
    '4-Year/SE/se-general.json Y3 F': [
        '16-18',
        'course: CSC 3001 (4)',
        'course: CSC 3100 (4)',
        'choice: CSC 3660 / CSC 3665 (2-4)',
        'ge: 3B (3)',
        'ge: 6 (3)',
    ],
    'transfer/CPE/cpe-general.json Y2 F': [
        '18',
        'course: CPE 4460 (3)',
        'course: CSC 4553 (3)',
        'elective: Technical Elective (4)',
        'elective: Technical Elective (4)',
        'choice: WGQS 3350 / WGQS 3351 (4)',
    ],
    'transfer/CSC/csc-general.json Y2 F': [
        '17',
        'course: CSC 3300 (3)',
        'course: CSC/CPE 4553 (3)',
        'elective: Technical Elective (2)',
        'elective: Technical Elective (2)',
        'elective: Technical Elective (4)',
        'choice: WGQS 3350 / WGQS 3351 (4)',
    ],
    'transfer/EE/ee-general.json Y2 SP': [
        '16',
        'course: EE 4462 (1)',
        'senior_project_choice: EE 4464 / EE 4466 (1)',
        'elective: EE Technical Elective (4)',
        'elective: EE Technical Elective (4)',
        'elective: Technical Elective (3)',
        'ge: UD 3 (3)',
    ],
    'transfer/ME/me-general2year.json Y1 F': [
        '14',
        'course: ME 2225 (1)',
        'course: ME 2248 (1)',
        'course: ME 2212 (3)',
        'course: ME 3236 (3) [GE UD 2/5]',
        'course: ME 3328 (4)',
        'course: IME 1143 (2)',
    ],
    'transfer/ME/me-general2year1sem.json Y2 F': [
        '13',
        'course: ME 3341 & ME 3342 (3+1)',
        'course: ME 3329 (3)',
        'elective: Technical Elective (3)',
        'elective: Technical Elective (3)',
    ],
    'transfer/SE/se-general.json Y1 F': [
        '18',
        'course: CSC 3000 (3)',
        'course: CSC/CPE 2050 (3)',
        'course: MATH 2031 (3)',
        'course: PSY 2201 (3) [GE 4B]',
        'course: PHIL 3323 (3) [GE UD 3]',
        'course: STAT 3210 (3) [GE UD 2/5]',
    ],
}

# The 26 sampled term indexes as printed for the check on 2026-12-07 (docs/analysis/flowchart_transcription_check.txt).
SAMPLED = {
    "4-Year/CPE/cpe-architecture.json": 1, "4-Year/CPE/cpe-embedded.json": 5, "4-Year/CPE/cpe-general.json": 1,
    "4-Year/CPE/cpe-hardware.json": 3, "4-Year/CPE/cpe-robotics.json": 6, "4-Year/CPE/cpe-security.json": 7,
    "4-Year/CPE/cpe-systems.json": 7, "4-Year/CSC/csc-data.json": 3, "4-Year/CSC/csc-game.json": 0,
    "4-Year/CSC/csc-graphics.json": 1, "4-Year/CSC/csc-security.json": 1, "4-Year/EE/ee-electronics.json": 4,
    "4-Year/EE/ee-general.json": 1, "4-Year/EE/ee-power.json": 7, "4-Year/ME/me-energy.json": 0,
    "4-Year/ME/me-general.json": 7, "4-Year/ME/me-manufacturing.json": 5, "4-Year/ME/me-mechatronics.json": 3,
    "4-Year/ME/me-sustainable.json": 6, "4-Year/SE/se-general.json": 4, "transfer/CPE/cpe-general.json": 2,
    "transfer/CSC/csc-general.json": 2, "transfer/EE/ee-general.json": 3, "transfer/ME/me-general2year.json": 0,
    "transfer/ME/me-general2year1sem.json": 2, "transfer/SE/se-general.json": 0,
}


def slot(s):
    t = s["type"]
    body = (" & ".join(s["codes"]) if t == "course" else " / ".join(" & ".join(o) for o in s["options"])
            if t in ("choice", "senior_project_choice") else s.get("area") or s.get("label"))
    u = s["units"]
    return f"{t}: {body} ({u if not isinstance(u, list) else '+'.join(map(str, u))})" + (f" [{s['ge']}]" if s.get("ge") else "")


@pytest.fixture(scope="module")
def result():
    return F.load(F.OUT)


def test_sample_is_the_one_printed_for_the_check():
    drawn = F.sampled_terms()
    assert {f: v[0] for f, v in drawn.items() if f not in F.FULL_CHECK} == SAMPLED
    assert len(F.charts()) == 28


def test_checked_terms_are_pinned():
    seen = set()
    for f, idx in F.checked_terms().items():
        d = F.load(F.CHARTS / f)
        for i in idx:
            t = d["terms"][i]
            key = f"{f} Y{t['year']} {t['season']}"
            assert [str(t["units"])] + [slot(s) for s in t["slots"]] == PINS[key], key
            seen.add(key)
    assert seen == set(PINS) and len(PINS) == 49


def test_each_chart_carries_its_own_disclaimer():
    for f, d in F.charts():
        assert d["heading"] in ("THIS IS AN UNOFFICIAL EXAMPLE", "THIS IS AN EXAMPLE"), f
        assert re.match(r"Please Note: Th(is flowchart is|ese flowcharts are) an example and not a template of your "
                        r"individualized plan\.", d["note"]), f
        assert d["source"].startswith("example flowchart published by Cal Poly College of Engineering Student Services")


@pytest.mark.parametrize("path", ["docs/analysis/flowchart_check.md", "data/raw/flowcharts/2026-28/SOURCE.md"])
def test_never_called_official(path):
    text = Path(path).read_text(encoding="utf-8")
    for m in re.finditer(r"\bofficial\b", text, re.I):
        assert text[max(0, m.start() - 4):m.start()].lower() == "not ", (path, text[m.start() - 40:m.end() + 20])
    assert "THIS IS AN UNOFFICIAL EXAMPLE" in text and "not a template of your individualized plan" in text


def test_outputs_match_a_fresh_run(result):
    fresh = F.run()
    assert json.loads(json.dumps(fresh)) == result
    assert Path(F.DOC).read_text(encoding="utf-8") == F.report(result)


def test_our_plans_are_valid_and_in_the_charts_order(result):
    mapped = [r for r in result["charts"] if r["maps"]]
    assert len(mapped) == 26
    assert [v for r in mapped for v in r["validity"]] == []
    assert [v for r in mapped for v in r["order"]] == []


def test_every_reverse_finding_has_a_reading(result):
    for r in result["charts"]:
        for f in r["reverse"]:
            for p in f["problems"]:
                assert (p["course"], p["check"]) in F.JUDGMENT, (r["file"], p)


def test_transfer_panel_picks_are_listed(result):
    for r in result["charts"]:
        if r["kind"] == "transfer":
            assert r["panel_courses"]
            for p in r["panel_picks"]:
                assert p["picked"] in p["options"]
                assert p["reason"] == "none implied: first option" or p["reason"].startswith("needed by ")
                if p["reason"] == "none implied: first option":
                    assert p["picked"] == p["options"][0]


def test_validity_checker_catches_a_broken_plan(result):
    """The independent checker is not vacuous: swap two linked courses in one plan and it reports them."""
    r = next(x for x in result["charts"] if x["file"].endswith("4-Year/CSC/csc-general.png"))
    rules = F.Rules("Computer Science")
    terms = [dict(t, season="F" if i % 2 == 0 else "SP", cap=16) for i, t in enumerate(r["plan"])]
    a = next(i for i, t in enumerate(terms) if "CSC 1001" in t["courses"])
    b = next(i for i, t in enumerate(terms) if "CSC 2001" in t["courses"])
    terms[a]["courses"] = [c if c != "CSC 1001" else "CSC 2001" for c in terms[a]["courses"]]
    terms[b]["courses"] = [c if c != "CSC 2001" else "CSC 1001" for c in terms[b]["courses"]]
    plan = {"courses": [], "standing": "freshman", "terms": terms, "unscheduled": [], "units": {}}
    kinds = {v["kind"] for v in F.validity(plan, rules)}
    assert "prerequisite" in kinds
