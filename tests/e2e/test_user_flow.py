"""End to end in a real browser (Playwright, headless Chromium): the page renders exactly the plan the planner
builds in Node for the same state (data/processed/planner_cases_e2e.json, scripts/planner_cases_e2e.mjs).

    pip install -r requirements-e2e.txt && python -m playwright install chromium --only-shell
    PYTHONPATH=src .venv/bin/python -m pytest -m e2e

Excluded from the default run (pyproject.toml: -m "not e2e"); skipped if Playwright is not installed. The page
loads cytoscape, dagre and cytoscape-dagre (index) and GSAP (about) from public CDNs: if one of those fails to
load, the test skips with "CDN unreachable" instead of failing as an app error. Any other console error or page
error fails it. A failed test keeps a Playwright trace in /tmp/prereq-e2e-traces. Each test gets a fresh browser
context (empty localStorage); web/ is served on a free port.
"""
import functools
import http.server
import json
import os
import re
import threading
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
sync_api = pytest.importorskip("playwright.sync_api", reason="playwright not installed (requirements-e2e.txt)")

WEB = Path("web")
EXPECTED = Path("data/processed/planner_cases_e2e.json")
CDN_HOSTS = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net")
AIML = "artificial-intelligence-and-machine-learning"
TRACES = Path("/tmp/prereq-e2e-traces")     # outside the repo; kept only for failed tests


@pytest.fixture(scope="module")
def cases():
    return {c["id"]: c for c in json.loads(EXPECTED.read_text(encoding="utf-8"))["cases"]}


@pytest.fixture(scope="module")
def server():
    # E2E_BASE_URL: test a page served elsewhere, e.g. a copy of web/ under /senior-project/ as GitHub Pages serves it
    if os.environ.get("E2E_BASE_URL"):
        yield os.environ["E2E_BASE_URL"].rstrip("/")
        return
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    class Server(http.server.ThreadingHTTPServer):
        # The default listen backlog (5) overflows when Chromium opens its first load's connections at once,
        # and macOS resets the extra ones (net::ERR_CONNECTION_RESET on a local file, 2 of 20 runs).
        request_queue_size = 128
        daemon_threads = True
    httpd = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WEB)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


class Watch:
    """Console errors, page errors and failed CDN loads for one page."""

    def __init__(self, page):
        self.errors, self.cdn = [], []
        page.on("console", lambda m: m.type == "error" and self.errors.append(
            f"console: {m.text} ({(m.location or {}).get('url', '')})"))
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: self._cdn(r.url, r.failure))
        page.on("response", lambda r: r.status >= 400 and self._cdn(r.url, r.status))

    def _cdn(self, url, why):
        if any(h in url for h in CDN_HOSTS):
            self.cdn.append(f"{url} ({why})")
        elif isinstance(why, int):
            self.errors.append(f"HTTP {why}: {url}")

    def check(self, allow=()):
        """No error but those containing one of `allow`; each of `allow` must have occurred (an expected failure
        that never happened is a failure too)."""
        if self.cdn:
            pytest.skip("CDN unreachable: " + "; ".join(self.cdn))
        assert [e for e in self.errors if not any(a in e for a in allow)] == []
        for a in allow:
            assert any(a in e for e in self.errors), f"expected an error with {a!r}, got {self.errors}"


@pytest.fixture
def page(browser, request):
    """A fresh context per test, traced (screenshots, DOM snapshots, console, network). The trace is written to
    TRACES only when the test failed: open it with `python -m playwright show-trace <file>`."""
    ctx = browser.new_context()
    ctx.tracing.start(screenshots=True, snapshots=True, sources=False)
    pg = ctx.new_page()
    pg.watch = Watch(pg)
    yield pg
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:
        TRACES.mkdir(parents=True, exist_ok=True)
        out = TRACES / (re.sub(r"[^\w.-]+", "_", request.node.name) + f"-{int(time.time())}.zip")
        ctx.tracing.stop(path=str(out))
        print(f"trace kept: {out}")
    else:
        ctx.tracing.stop()
    ctx.close()


def load(page, url):
    page.goto(url, wait_until="load")
    page.watch.check()


def rendered_plan(page):
    """The plan as the page shows it: per term the label, the required courses, the suggestions, the head units."""
    page.wait_for_selector("#panel .term")
    return page.eval_on_selector_all("#panel .term", """terms => terms.map(t => {
        const lis = [...t.querySelectorAll(".term-list li")];
        const sugg = lis.filter(li => /suggested elective/.test(li.textContent));
        const req = lis.filter(li => !sugg.includes(li) && li.firstElementChild);
        return { label: t.querySelector(".term-head span").textContent.trim(),
                 courses: req.map(li => li.firstElementChild.textContent.trim()),
                 suggested: sugg.map(li => [...li.querySelectorAll(".code.off")].map(x => x.textContent.trim()).join(" & ")),
                 head: t.querySelector(".term-head .fig").textContent.trim() };
    })""")


def expected(case):
    return [{k: t[k] for k in ("label", "courses", "suggested", "head")} for t in case["terms"]]


def open_sample(page, server):
    load(page, server + "/index.html")
    page.click("button[data-act=sample]")
    page.wait_for_selector("#panel .term")
    page.watch.check()


def reload_after(page, action):
    with page.expect_navigation(wait_until="load"):
        action()
    page.wait_for_selector("#panel .term")
    page.watch.check()


def set_start(page, start):
    page.select_option("#planStart", start)
    page.wait_for_function(f"document.querySelector('#planStart').value === {json.dumps(start)}")


def test_sample_student_at_the_default_start_renders(page, server):
    """The sample student as it opens (CS, Spring 2027): a plan, no console or page errors."""
    open_sample(page, server)
    assert page.input_value("#planStart") == "SP 2027"
    plan = rendered_plan(page)
    assert plan and plan[0]["label"] == "Spring 2027" and all(t["head"].endswith("units") for t in plan)
    assert "undefined" not in page.inner_text("#panel") and "NaN" not in page.inner_text("#panel")
    page.watch.check()


def test_cs_aiml_flow(page, server, cases):
    """Sample student -> CS AI&ML -> Fall 2027 -> auto-fill on -> reload keeps it all -> auto-fill off.
    The expected plans replay these same refreshes (the sticky option rule makes the plan depend on the path)."""
    open_sample(page, server)
    assert page.input_value("#majorPick") == "CS"
    reload_after(page, lambda: page.select_option("#concPick", AIML))
    assert page.input_value("#concPick") == AIML
    chips = page.eval_on_selector_all("#myList .chip", "cs => cs.map(c => c.firstChild.textContent.trim())")
    assert chips == cases["cs-aiml-sample"]["courses"]

    set_start(page, "F 2027")
    assert rendered_plan(page) == expected(cases["cs-aiml-sample"])

    page.check("#planFill")
    page.wait_for_selector("#panel .term-list li:has-text('suggested elective')")
    assert rendered_plan(page) == expected(cases["cs-aiml-sample-fill"])

    page.reload(wait_until="load")
    page.wait_for_selector("#panel .term")
    page.watch.check()
    assert page.input_value("#concPick") == AIML and page.input_value("#planStart") == "F 2027"
    assert page.is_checked("#planFill")
    assert rendered_plan(page) == expected(cases["cs-aiml-sample-fill"])

    page.uncheck("#planFill")
    page.wait_for_function("!document.querySelector('#panel').textContent.includes('suggested elective')")
    assert rendered_plan(page) == expected(cases["cs-aiml-sample"])
    page.watch.check()


def new_freshman(page, server, major):
    """Sign-up wizard: a new student, freshman, no courses, in another major -> Fall 2027."""
    load(page, server + "/index.html")
    page.fill("#email", "e2e-student@calpoly.edu")          # a made-up address; the page keeps it in localStorage
    page.press("#email", "Enter")
    page.fill("#wzName", "Test")
    page.click("button[data-act=wizardNext]")
    assert page.eval_on_selector_all("#wzMajor optgroup", "gs => gs.length") == 7
    page.select_option("#wzMajor", major)
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzCatalog][value=semester]")
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzStanding][value=freshman]")
    page.click("button[data-act=wizardNext]")
    reload_after(page, lambda: page.click("button[data-act=wizardDone]"))   # a new major reloads the page
    assert page.input_value("#majorPick") == major and page.input_value("#planStart") == "SP 2027"
    assert page.inner_text("#myList").strip() == "No courses yet"
    set_start(page, "F 2027")


@pytest.mark.parametrize("major", ["SE", "CPE", "EE", "ME"])
def test_new_student_in_another_major(page, server, cases, major):
    new_freshman(page, server, major)
    assert rendered_plan(page) == expected(cases[f"{major.lower()}-freshman"])
    page.watch.check()


def test_ee_concentrations_in_the_planner(page, server):
    """EE's two concentrations (fix c): offered in the Concentration control; with Power and auto-fill on, the plan
    takes EE 4406 or EE 4410 and suggests the courses scripts/planner_cases_electives.mjs records for the same
    freshman (Fall 2027, 16 units, no summers), meeting Power's 12 units with no shortfall."""
    new_freshman(page, server, "EE")
    names = page.eval_on_selector_all("#concPick option", "os => os.map(o => o.textContent)")
    assert names == ["General Curriculum", "Electronics, Controls, and Communications", "Power"]
    reload_after(page, lambda: page.select_option("#concPick", "power"))
    assert page.input_value("#concPick") == "power"
    page.check("#planFill")
    page.wait_for_selector("#panel .term-list li:has-text('suggested elective')")
    plan = rendered_plan(page)
    required = {c for t in plan for c in t["courses"]}
    assert len(required & {"EE 4406", "EE 4410"}) == 1
    case = next(c for c in json.loads(Path("data/processed/planner_cases_electives.json").read_text(encoding="utf-8"))
                ["cases"] if c.get("concentration") == "power")
    want = sorted(x for g in case["groups"] for x in g["suggested"])
    assert sorted(x for t in plan for s in t["suggested"] for x in s.split(" & ")) == want
    assert not [r for r in case["rows"] if r["short"]] and "Still missing" not in page.inner_text("#panel")
    page.watch.check()


def sparse_notes(page):
    """{term label: (kind, text)} of the note under each sparse term (sparseTerms in web/index.html)."""
    return {k: tuple(v) for k, v in page.eval_on_selector_all("#panel .term", """terms => terms.filter(t => t.querySelector("[data-sparse]"))
        .map(t => [t.querySelector(".term-head span").textContent.trim(),
                   [t.querySelector("[data-sparse]").dataset.sparse, t.querySelector("[data-sparse]").textContent.trim()]])""")}


def test_sparse_terms_are_explained(page, server, cases):
    """SE freshman (7 5 4 5 4 0 1 1): the empty Spring 2030 names the course Fall 2030 waits for, CSC 4160, and why
    (offered in Fall only, held for the capstone pairing), and the room the term leaves; the one-course terms
    after it say why CSC 4161 waits. The plan itself is unchanged."""
    new_freshman(page, server, "SE")
    assert rendered_plan(page) == expected(cases["se-freshman"])
    notes = sparse_notes(page)
    assert notes == {
        "Spring 2030": ("empty", "No required course fits this term: CSC 4160 is offered in Fall only and is kept for "
                        "the term before CSC 4161 (capstone pairing). Room for 16 units of GE or electives."),
        "Fall 2030": ("single", "No other required course fits this term: CSC 4161 needs CSC 4160 first (Fall 2030) "
                      "and is offered in Spring only. Room for 12 units of GE or electives."),
        "Spring 2031": ("final-single", "Could not go in Fall 2030: CSC 4161 needs CSC 4160 first (Fall 2030) and is "
                        "offered in Spring only. Room for 12 units of GE or electives."),
    }
    assert page.locator("#panel .term .room").count() == len(cases["se-freshman"]["terms"])   # one line per term
    page.watch.check()


def test_standing_reason_and_no_note_without_sparse_terms(page, server, cases):
    """CPE freshman: the empty Spring 2030 waits for CPE 4460, which needs senior standing (reached in Fall 2030)
    and is offered in Fall only. EE freshman (6 5 4 6 6 4 3 2) has no sparse term: no such line."""
    new_freshman(page, server, "CPE")
    assert sparse_notes(page)["Spring 2030"] == ("empty", "No required course fits this term: CPE 4460 needs senior "
        "standing (from Fall 2030) and is offered in Fall only. Room for 16 units of GE or electives.")
    page.watch.check()
    page.evaluate("localStorage.clear()")                  # a second new student in the same browser context
    new_freshman(page, server, "EE")
    assert rendered_plan(page) == expected(cases["ee-freshman"])
    assert sparse_notes(page) == {}
    assert "fits this term" not in page.inner_text("#panel")
    page.watch.check()


def test_major_change_resets_the_picks(page, server, cases):
    """The sample student switches to CPE and removes every course: the plan is the new CPE freshman's
    (test_new_student_in_another_major). The option rule's stored picks (me.plan.rule) belong to the old major
    and are cleared on a major or concentration change; within one major they stay (the sticky rule)."""
    open_sample(page, server)
    reload_after(page, lambda: page.select_option("#majorPick", "CPE"))
    assert page.input_value("#majorPick") == "CPE"
    while page.locator("#myList .chip button[data-rm]").count():
        page.locator("#myList .chip button[data-rm]").first.click()
    page.select_option("#standing", "freshman")
    set_start(page, "F 2027")
    assert rendered_plan(page) == expected(cases["cpe-freshman"])
    page.watch.check()


def test_about_page(page, server):
    load(page, server + "/about.html")
    assert "Plan your next term" in page.text_content("h1")
    page.mouse.wheel(0, 4000)
    page.wait_for_timeout(500)
    page.watch.check()
    load(page, server + "/index.html")       # and the link back to the planner works


ABOUT = json.loads(re.search(r"window\.ABOUT_WHATIF = (.*);\n$", (WEB / "about_whatif.js").read_text(encoding="utf-8"), re.S).group(1))


def test_about_page_shows_the_freshman_plan(page, server):
    """The about page's student (a CS freshman from Fall 2027): one column per plan term and no Done column, every
    planned course once in its term, the planner's text in the empty term, the chain bound as "terms left at
    minimum", and the lower-bound sentence with N from the electives case (about_whatif.js withGe)."""
    W = ABOUT
    load(page, server + "/about.html")
    terms = W["terms"][:W["base"]["terms"]]
    assert page.eval_on_selector_all(".col h2", "hs => hs.map(h => h.textContent)") == terms
    cols = page.eval_on_selector_all(".col", "cs => cs.map(c => [...c.querySelectorAll('.chip')].map(b => b.dataset.code))")
    assert cols == [[c for c in W["planned"] if W["base"]["at"][c] == i] for i in range(len(terms))]
    assert sorted(sum(cols, [])) == sorted(W["planned"])
    empty = [i for i, c in enumerate(cols) if not c]
    assert empty and all(page.locator(".col").nth(i).locator(".none").inner_text() == "No major courses this term." for i in empty)
    assert "freshman" in page.inner_text("#lead") and "no courses yet" in page.inner_text("#lead")
    assert page.inner_text("#num") == page.inner_text("#left") == str(W["chainBound"])
    bound = page.inner_text("#bound")
    m = re.fullmatch(r"Required courses only, so (\d+) is a lower bound: with GE and electives, at least (\d+) terms "
                     r"\((\d+) units of GE do not fit in these (\d+)\)\.", bound)
    assert m and int(m.group(1)) == W["chainBound"] and int(m.group(2)) == W["withGe"]["terms"] == 8
    assert page.locator("p.scope").inner_text() == "Every San Luis Obispo bachelor's program; 8 with full analyses."
    page.click(".chip[data-code='CSC 1001']")
    assert re.fullmatch(r"CSC 1001 unlocks \w+ downstream courses?", page.text_content("#readout"))
    text = page.inner_text("body")
    assert "undefined" not in text and "NaN" not in text
    page.watch.check()


@pytest.mark.parametrize("width", [1440, 1024, 800])
def test_about_board_fits(browser, server, width):
    """At 1440 and 1024 px the term columns sit side by side inside the board; below 960 px each term is a row."""
    ctx = browser.new_context(viewport={"width": width, "height": 1000})
    pg = ctx.new_page()
    pg.watch = Watch(pg)
    load(pg, server + "/about.html")
    board = pg.eval_on_selector("#cols", "e => { const r = e.getBoundingClientRect(); return [r.left, r.right]; }")
    boxes = pg.eval_on_selector_all(".col", "cs => cs.map(c => { const r = c.getBoundingClientRect(); return [r.left, r.right, r.top]; })")
    assert all(board[0] - 0.5 <= l and r <= board[1] + 0.5 for l, r, _ in boxes)
    tops = {round(t) for _, _, t in boxes}
    assert (len(tops) == 1) == (width > 960)            # one row of columns, or one row per term
    pg.watch.check()
    ctx.close()


# ---------------- every San Luis Obispo program (docs/report/limitations.md, "Every San Luis Obispo program")

OURS = ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]
INDEX = json.loads(re.fullmatch(r"window\.PROGRAM_INDEX = (.*);\n", (WEB / "programs_index.js").read_text(encoding="utf-8"), re.S).group(1))


def switch_major(page, code):
    reload_after(page, lambda: page.select_option("#majorPick", code))
    assert page.input_value("#majorPick") == code


def banner(page):
    page.wait_for_selector("#panel .banner")
    return page.inner_text("#panel .banner")


def test_the_major_picker_lists_every_slo_program_by_college(page, server):
    open_sample(page, server)
    groups = page.eval_on_selector_all("#majorPick optgroup", "gs => gs.map(g => [g.label, g.querySelectorAll('option').length])")
    assert len(groups) == 7 and sum(n for _, n in groups) == 67 == len(INDEX["programs"])
    assert ["Engineering", 13] in groups and ["Science and Mathematics", 13] in groups


def test_our_majors_never_load_the_extra_graph(page, server):
    """Our 8 majors: no request for graph_extra_data.js or a program file, and the extra graph is not in the page."""
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    open_sample(page, server)
    for code in OURS:
        if page.input_value("#majorPick") != code:
            switch_major(page, code)
        assert page.evaluate("window.GRAPH_EXTRA === undefined && window.EXTRA_MAJOR === null")
        assert page.evaluate("Object.keys(window.PROGRAMS).sort().join()") == ",".join(sorted(OURS))
    assert not [u for u in seen if "graph_extra_data.js" in u or "/programs/" in u]
    page.watch.check()


@pytest.mark.parametrize("code, label, text, note", [
    # since fix a (docs/report/changes_since_report.md) the CPE and PHYS amounts are read: what is left is the
    # course set they give in words, a note with its units (CPE) or the units of the list it is part of (PHYS)
    ("CPE", "Checked against an example flowchart", "(14 units) in Technical Electives is free text",
     "Technical Electives: “Select from the following: 2 Select any 2000-5000 level course offered by the College of "
     "Engineering or Bailey College of Science and Mathematics up to 4 units Select any 3000-5000 level CPE, CSC, or "
     "EE courses”, 14 units (free text)"),
    ("PHYS", "Reviewed by hand, no example flowchart", "(part of 19 units) in Technical Electives is free text",
     "Technical Electives: “Select any 3000-4000 level ASTR, CSC, DATA, GEOL, MATH, PHYS, or STAT courses 2, 3”, "
     "part of 19 units (free text)"),
    ("aerospace-engineering-bs", "Automated checks passed, not verified", "No automated check failed.", None),
    ("civil-engineering-bs", "Needs work", "“Select from the following: Select any 4000-5000 level CE or ENVE course not required in major” (18 units)",
     "Technical Electives: “Select from the following: Select any 4000-5000 level CE or ENVE course not required in major”, 18 units (free text)"),
])
def test_each_label_level_shows_its_banner_and_notes(page, server, code, label, text, note):
    """One major per label: the label as text, the failed checks in plain words and a link to the major's catalog page
    (never to limitations.md, a report document), and each requirement the parser did not read as a note with its
    catalog line, not in a term."""
    seen = []
    page.on("request", lambda r: seen.append(r.url))
    open_sample(page, server)
    if code != "CS":
        switch_major(page, code)
    b = banner(page)
    assert b.splitlines()[0] == label and text in b
    ours = code in OURS
    url = next(p["url"] for p in INDEX["programs"] if p["code"] == code)
    link = page.locator("#panel .banner a.catalog")
    assert link.get_attribute("href") == url and link.inner_text() == (
        "Compare with the catalog page" if "No automated" in b else "Check these against the catalog page")
    assert page.locator("#panel a[href*='limitations.md']").count() == 0
    notes = page.locator("#panel .req-notes")
    if note is None:
        assert notes.count() == 0
    else:
        assert note in notes.inner_text() and re.search(r"\.html:\d+", notes.inner_text())
    terms = " ".join(page.eval_on_selector_all("#panel .term-list li", "ls => ls.map(l => l.textContent)"))
    assert "Select" not in terms
    extra = any("graph_extra_data.js" in u for u in seen)
    assert extra == (not ours)
    if not ours:      # planner only: no auto-fill, no bottleneck analysis
        assert page.locator("#planFill").count() == 0 and "Planner only" in b
        assert page.evaluate("window.DOMINANCE === null")
    page.watch.check()


def test_every_new_major_renders_a_plan(page, server):
    """Each of the 59 new majors (General Curriculum or none) loads its file and renders a plan or "Nothing left"."""
    open_sample(page, server)
    for p in INDEX["programs"]:
        if "file" not in p:
            continue
        with page.expect_navigation(wait_until="load"):
            page.select_option("#majorPick", p["code"])
        page.wait_for_selector("#panel .banner")
        assert page.evaluate("MAJOR") == p["code"], p["code"]
        panel = page.inner_text("#panel")
        assert "undefined" not in panel and "NaN" not in panel, p["code"]
    page.watch.check()


# ---------------------------------------------------------------- Polyratings in the Electives list (display only)

POLY_DATA = json.loads((WEB / "polyratings_data.js").read_text(encoding="utf-8").split("window.POLYRATINGS = ", 1)[1]
                       .rstrip().rstrip(";"))
POLY = POLY_DATA["courses"]
# Words the page never uses about a course; built from parts so no expected string here contains them. The one
# exception is the label by reported grades: "<label> by reported grades" in a .poly-label and in the filter's options.
BANNED = re.compile(r"\b(" + "|".join(["diffi" + "culty", "diffi" + "cult", "ea" + "sy", "ha" + "rd"]) + r")\b", re.I)
LABEL_TEXT = re.compile(r"(Easy|Medium|Hard) by reported grades")
TOOLTIP = ("Based on {n} reported letter grades in Polyratings reviews, 2022-2026, compared with the other courses that "
           "have enough data. Grades are self-reported by reviewers and do not measure workload.")


def open_electives(page, server):
    """The sample student (CS) with MATH 2031 added, so CSC 3665 (CSC 2001 and MATH 2031) is open; Electives open."""
    open_sample(page, server)
    page.fill("#addCourse", "MATH 2031")
    page.press("#addCourse", "Enter")
    page.wait_for_selector("#panel ul.poly-list li:has(a[data-go='CSC 3665'])", state="attached")
    page.click("#panel details.section:has(ul.poly-list) > summary")
    page.watch.check()


def poly_rows(page):
    return page.eval_on_selector_all("#panel ul.poly-list > li", """ls => ls.map(l => ({
        code: l.querySelector('a, .code').textContent.trim(),
        line: (l.querySelector('.poly-line') || {}).textContent || null,
        label: (l.querySelector('.poly-label') || {}).textContent || null,
        tip: (l.querySelector('.poly-label') || {getAttribute: () => null}).getAttribute('title'),
        nodata: (l.querySelector('.poly-nodata') || {}).textContent || null,
        hidden: l.hidden }))""")


def test_polyratings_lines_and_coverage(page, server):
    open_electives(page, server)
    rows = poly_rows(page)
    by_code = {r["code"]: r["line"] for r in rows}
    p = POLY["CSC 3665"]
    years = f"{p['first_year']}" if p["first_year"] == p["last_year"] else f"{p['first_year']}–{p['last_year']}"
    m = re.fullmatch(rf"Polyratings, {years}: {p['n_a']} of {p['n_graded']} reported grades A · rating (\d\.\d)\u00a0/\u00a04 "
                     rf"\({p['n_reviews']}\u00a0reviews, {p['n_professors']}\u00a0instructors\)", by_code["CSC 3665"])   # \u00a0: no-break spaces
    assert m and abs(float(m.group(1)) - p["mean_rating"]) <= 0.05 + 1e-9
    absent = [r["code"] for r in rows if r["code"] not in POLY]
    assert absent and "CSC 3660" in absent and by_code["CSC 3660"] is None
    assert all(by_code[c] is None for c in absent)
    assert all(by_code[c] for c in by_code if c in POLY)
    coverage = page.inner_text("#panel .poly-coverage")
    n = sum(r["code"] in POLY for r in rows)
    assert coverage.startswith(f"Polyratings data for {n} of {len(rows)} courses in this list")
    assert page.get_attribute("#panel .poly-coverage a[href='https://polyratings.dev']", "href")
    assert page.inner_text("#panel .poly-coverage a[href$='/LICENSE']") == "AGPL-3.0"
    notice = page.eval_on_selector("#panel .poly-coverage a[href='polyratings/NOTICE']", "a => a.href")
    for url in (notice, notice.replace("/NOTICE", "/LICENSE")):              # served from web/, as on Pages
        assert page.request.get(url).status == 200, url
    assert not page.is_checked("#polySort")                                 # off by default
    page.watch.check()


def test_polyratings_sort_is_display_only(page, server):
    open_electives(page, server)
    original = [r["code"] for r in poly_rows(page)]
    plan = rendered_plan(page)
    state = page.evaluate("JSON.stringify(window.__viewer.me)")
    page.check("#polySort")
    on = [r["code"] for r in poly_rows(page)]
    shown = sorted((c for c in original if c in POLY), key=lambda c: (-POLY[c]["grade_mean_shrunk"], c))
    assert on == shown + [c for c in original if c not in POLY]
    assert rendered_plan(page) == plan and page.evaluate("JSON.stringify(window.__viewer.me)") == state
    page.uncheck("#polySort")
    assert [r["code"] for r in poly_rows(page)] == original                  # exactly the original order
    assert rendered_plan(page) == plan and page.evaluate("JSON.stringify(window.__viewer.me)") == state
    page.watch.check()


def test_polyratings_page_text_has_no_banned_words(page, server):
    """The words appear only as the label by reported grades: in .poly-label (exactly "<label> by reported grades")
    and in the filter's options; nowhere else in the page text, the tooltips included."""
    open_electives(page, server)
    for sort in (False, True):
        page.set_checked("#polySort", sort)
        labels = page.eval_on_selector_all("#panel .poly-label", "ls => ls.map(l => l.textContent)")
        assert labels and all(LABEL_TEXT.fullmatch(t) for t in labels), labels
        options = page.eval_on_selector_all("#polyFilter option", "os => os.map(o => o.textContent)")
        assert options == ["All courses", "Easy by reported grades", "Medium by reported grades",
                           "Hard by reported grades", "Not enough data"]
        tips = page.eval_on_selector_all("#panel [title]", "ls => ls.map(l => l.title)")
        assert not any(BANNED.search(t) for t in tips)
        text = page.evaluate("""() => { const b = document.body.cloneNode(true);
            b.querySelectorAll('.poly-label, #polyFilter').forEach(e => e.remove());
            document.body.appendChild(b); const t = b.innerText; b.remove(); return t; }""")
        assert not BANNED.search(text), BANNED.search(text)
    page.watch.check()


def test_polyratings_label_and_tooltip(page, server):
    """A course with enough data: its label and tooltip, next to the raw-count line; one without: "Not enough data"
    and no label."""
    open_electives(page, server)
    by_code = {r["code"]: r for r in poly_rows(page)}
    p = POLY["CSC 3665"]
    row = by_code["CSC 3665"]
    assert row["label"] == f"{p['grade_label']} by reported grades" and p["grade_label"] == "Medium"
    assert row["tip"] == TOOLTIP.format(n=p["n_graded"]) and row["line"] and row["nodata"] is None
    assert POLY_DATA["period"] == "2022-2026"
    no = by_code["CSC 3660"]
    assert "CSC 3660" not in POLY
    assert no["nodata"] == "Not enough data" and no["label"] is None and no["line"] is None
    assert all((r["label"] is None) == (c not in POLY) for c, r in by_code.items())
    assert all(r["label"] == f"{POLY[c]['grade_label']} by reported grades" for c, r in by_code.items() if c in POLY)
    page.watch.check()


def test_polyratings_filter_is_display_only(page, server):
    open_electives(page, server)
    rows = poly_rows(page)
    plan = rendered_plan(page)
    state = page.evaluate("JSON.stringify(window.__viewer.me)")
    want = lambda r, v: (POLY[r["code"]]["grade_label"] if r["code"] in POLY else "none") == v
    for value in ["Easy", "Medium", "Hard", "none"]:
        page.select_option("#polyFilter", value)
        now = poly_rows(page)
        assert [r["code"] for r in now if not r["hidden"]] == [r["code"] for r in rows if want(r, value)], value
    page.check("#polySort")                                                     # the filter survives a sort
    assert all(r["hidden"] != want(r, "none") for r in poly_rows(page))
    page.select_option("#polyFilter", "")
    assert not any(r["hidden"] for r in poly_rows(page))
    assert rendered_plan(page) == plan and page.evaluate("JSON.stringify(window.__viewer.me)") == state
    page.watch.check()


# ---------------------------------------------------------------- class standing from units (other units field)

UNITS_ERROR = "Enter a whole number of semester units from 0 to 200."


def stored_me(page, account):
    return page.evaluate(f"JSON.parse(localStorage.getItem('prereq-accounts')).accounts[{json.dumps(account)}].me")


def term_of(plan, code):
    return next((i for i, t in enumerate(plan) if code in t["courses"]), None)


def test_wizard_other_units_validation_and_effect(page, server):
    """The Class standing step: invalid units are refused, 45 makes a freshman plan as a sophomore with 15 units
    toward junior, is saved with the account, and moves a junior-standing course earlier."""
    load(page, server + "/index.html")
    page.fill("#email", "e2e-units@calpoly.edu")             # a made-up address
    page.press("#email", "Enter")
    page.fill("#wzName", "Units")
    page.click("button[data-act=wizardNext]")
    page.select_option("#wzMajor", "CS")
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzCatalog][value=semester]")
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzStanding][value=freshman]")
    assert page.input_value("#wzExtra") == "0"
    assert page.inner_text("#wzPlanning") == "Planning as: freshman (0 units: 0 from listed courses, 0 other)"
    assert "AP, IB, transfer or community college units, in semester units" in page.inner_text("#wzExtraHelp")
    for bad in ["abc", "-5", "12.5", "1000"]:
        page.fill("#wzExtra", bad)
        page.click("button[data-act=wizardNext]")
        assert page.text_content("#gate h1") == "Class standing", bad              # still on this step
        assert page.inner_text("#gate [role=alert]") == UNITS_ERROR, bad
    page.fill("#wzExtra", "45")
    assert page.inner_text("#wzPlanning") == "Planning as: sophomore (45 units: 0 from listed courses, 45 other)"
    page.check("input[name=wzStanding][value=junior]")                        # the floor decides
    assert page.inner_text("#wzPlanning") == ("Planning as: junior (your selected standing; listed and other units "
                                              "add up to 45)")
    page.check("input[name=wzStanding][value=freshman]")
    page.click("button[data-act=wizardNext]")
    page.click("button[data-act=wizardDone]")
    page.wait_for_selector("#panel .term")
    me = stored_me(page, "e2e-units@calpoly.edu")
    assert me["extraUnits"] == 45 and me["standing"] == "freshman"
    assert page.input_value("#extraUnits") == "45"
    assert page.inner_text("#standingNote") == "Planning as: sophomore (45 units: 0 from listed courses, 45 other)"
    set_start(page, "F 2027")
    with45 = rendered_plan(page)
    page.fill("#extraUnits", "0")
    page.press("#extraUnits", "Tab")                                         # change fires on leaving the box
    page.wait_for_function("document.querySelector('#standingNote').textContent.includes('(0 units')")
    with0 = rendered_plan(page)
    assert term_of(with45, "WGQS 3350") is not None and term_of(with0, "WGQS 3350") is not None
    assert term_of(with45, "WGQS 3350") < term_of(with0, "WGQS 3350")         # junior standing comes sooner
    page.watch.check()


def test_settings_other_units_floor_invalid_and_reload(page, server):
    """The settings row: the sample student (saved without the field) reads 0 and plans at the selected standing; 44
    makes 60 units (junior); an invalid value is refused and not saved; a reload keeps the saved value."""
    open_sample(page, server)
    assert "extraUnits" not in stored_me(page, "sample")                     # an account saved before the field
    assert page.input_value("#extraUnits") == "0"
    assert page.inner_text("#standingNote") == ("Planning as: sophomore (your selected standing; listed and other "
                                                "units add up to 16)")
    before = rendered_plan(page)
    page.fill("#extraUnits", "44")
    page.press("#extraUnits", "Tab")
    page.wait_for_function("document.querySelector('#standingNote').textContent.startsWith('Planning as: junior')")
    assert page.inner_text("#standingNote") == "Planning as: junior (60 units: 16 from listed courses, 44 other)"
    assert stored_me(page, "sample")["extraUnits"] == 44
    after = rendered_plan(page)
    assert after != before
    page.fill("#extraUnits", "-5")
    page.press("#extraUnits", "Tab")
    assert page.inner_text("#unitsMsg") == UNITS_ERROR
    assert stored_me(page, "sample")["extraUnits"] == 44 and rendered_plan(page) == after
    page.reload(wait_until="load")
    page.wait_for_selector("#panel .term")
    assert page.input_value("#extraUnits") == "44" and page.inner_text("#unitsMsg") == ""
    assert page.inner_text("#standingNote") == "Planning as: junior (60 units: 16 from listed courses, 44 other)"
    assert rendered_plan(page) == after
    page.fill("#extraUnits", "")                                             # blank is 0
    page.press("#extraUnits", "Tab")
    page.wait_for_function("document.querySelector('#extraUnits').value === '0'")
    assert stored_me(page, "sample")["extraUnits"] == 0 and rendered_plan(page) == before
    page.watch.check()


# ---------------------------------------------------------------- Electives like your courses (display only, lazy)

LIKE_NOTE = ("Based on catalog descriptions only, compared with the courses you listed beyond the major core and your "
             "concentration's required courses.")
LIKE_EMPTY = "Add courses you took beyond the major core, or choose a concentration, to see electives like yours."


def like_requests(page):
    """Requests for the similarity table, recorded from now on."""
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "elective_similarity_data.js" in r.url else None)
    return seen


def open_like(page):
    """Open the section and wait until the load has settled. The toggle event comes after the click, and until it does
    #likeBody is empty: an empty body is not settled (every settled state, rows or a message, has text)."""
    page.click("#likeSection > summary")
    page.wait_for_function("(b => b && b.textContent.trim() !== '' && !b.textContent.includes('Loading'))"
                           "(document.querySelector('#likeBody'))")


def like_rows(page):
    return page.eval_on_selector_all("#likeBody ul.like-list > li", """ls => ls.map(l => ({
        code: l.dataset.code, why: l.querySelector('.like-why').textContent,
        needs: (l.querySelector('.like-needs') || {}).textContent || null,
        label: (l.querySelector('.poly-label') || {}).textContent || null, hidden: l.hidden }))""")


def test_like_table_loads_only_when_opened_and_once(page, server):
    seen = like_requests(page)
    open_sample(page, server)
    assert seen == [] and page.evaluate("window.ELECTIVE_SIMILARITY === undefined")
    assert page.evaluate("document.querySelector('script[src*=elective_similarity]') === null")
    assert page.text_content("#likeSection > summary") == "Electives like your courses"
    assert page.text_content("#likeSection .like-note") == LIKE_NOTE
    page.fill("#addCourse", "DATA 3301")                                             # a refresh: still not loaded
    page.press("#addCourse", "Enter")
    page.wait_for_selector("#myList .chip:has-text('DATA 3301')")
    assert seen == [] and page.evaluate("window.ELECTIVE_SIMILARITY === undefined")
    open_like(page)
    assert len(seen) == 1 and page.evaluate("typeof window.ELECTIVE_SIMILARITY === 'object'")
    page.click("#likeSection > summary")                                             # close
    page.click("#likeSection > summary")                                             # open again
    page.fill("#addCourse", "MATH 2031")                                             # re-render while open
    page.press("#addCourse", "Enter")
    page.wait_for_selector("#myList .chip:has-text('MATH 2031')")
    assert page.evaluate("document.querySelector('#likeSection').open")
    assert len(seen) == 1 and page.evaluate("document.querySelectorAll('script[data-like]').length") == 1
    page.watch.check()


def test_like_shows_loading_then_rows_with_reasons(page, server):
    """Loading... while the table is on its way; then at most 5 rows, each with Similar to, none taken, planned or
    in the core; a locked course says what it needs; nothing in the plan or the saved state changes."""
    open_sample(page, server)
    page.fill("#addCourse", "DATA 3301")
    page.press("#addCourse", "Enter")
    page.wait_for_selector("#myList .chip:has-text('DATA 3301')")
    plan = rendered_plan(page)
    state = page.evaluate("JSON.stringify(window.__viewer.me)")
    release = []
    page.route("**/elective_similarity_data.js", lambda route: release.append(route))
    page.click("#likeSection > summary")
    page.wait_for_function("document.querySelector('#likeBody').textContent === 'Loading...'")
    page.wait_for_function("document.querySelector('script[data-like]') !== null")
    for _ in range(100):                                                     # the held request reaches the route
        if release:
            break
        page.wait_for_timeout(50)
    assert len(release) == 1, "the table request never reached the route"
    assert page.text_content("#likeBody") == "Loading..."
    release[0].continue_()
    page.wait_for_selector("#likeBody ul.like-list")
    rows = like_rows(page)
    assert 1 <= len(rows) <= 5
    me = json.loads(state)
    data = page.evaluate("window.ELECTIVE_SIMILARITY")
    planned = set(page.evaluate("[...window.__viewer.me.courses]"))
    for r in rows:
        assert r["why"].startswith("Similar to: ") and "DATA 3301" in r["why"]
        assert r["code"] not in me["courses"] and r["code"] not in data["core"]["CS"]
        assert r["code"] not in planned
    assert any(r["needs"] and r["needs"].startswith("needs ") for r in rows), rows      # a locked course
    assert rendered_plan(page) == plan and page.evaluate("JSON.stringify(window.__viewer.me)") == state
    page.watch.check()


def test_like_empty_profile_and_label_filter(page, server):
    """The sample student lists only core courses: the empty message. With an elective added, the Polyratings label
    filter (Electives list) leaves this section's rows alone."""
    open_sample(page, server)
    open_like(page)
    assert page.inner_text("#likeBody .like-empty") == LIKE_EMPTY
    page.fill("#addCourse", "MATH 2031")                                             # opens CSC 3665 (Electives list)
    page.press("#addCourse", "Enter")
    page.fill("#addCourse", "DATA 3301")
    page.press("#addCourse", "Enter")
    page.wait_for_selector("#likeBody ul.like-list")
    before = like_rows(page)
    page.click("#panel details.section:has(ul.poly-list) > summary")
    for value in ["Easy", "Hard", "none"]:
        page.select_option("#polyFilter", value)
        assert like_rows(page) == before, value
    page.watch.check()


def test_like_load_failure_then_retry(page, server):
    page.route("**/elective_similarity_data.js", lambda route: route.abort())
    open_sample(page, server)
    page.click("#likeSection > summary")
    page.wait_for_selector("#likeBody p.no")
    assert page.inner_text("#likeBody p.no") == ("Could not load the similarity data. Close and open this section "
                                                 "to try again.")
    page.unroute("**/elective_similarity_data.js")
    page.click("#likeSection > summary")
    page.click("#likeSection > summary")
    page.wait_for_selector("#likeBody .like-empty")
    assert page.evaluate("document.querySelectorAll('script[data-like]').length") == 1
    page.watch.check(allow=["elective_similarity_data.js"])                 # the aborted load, and nothing else


def test_like_concentration_profile(page, server):
    """CS AI & ML: the concentration's required courses (DATA 3301, MATH 2621) make the profile, with nothing listed
    beyond the core."""
    open_sample(page, server)
    reload_after(page, lambda: page.select_option("#concPick", AIML))
    open_like(page)
    rows = like_rows(page)
    assert rows and all("DATA 3301" in r["why"] or "MATH 2621" in r["why"] for r in rows)
    page.watch.check()
