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
        page.on("console", lambda m: m.type == "error" and self.errors.append(f"console: {m.text}"))
        page.on("pageerror", lambda e: self.errors.append(f"pageerror: {e}"))
        page.on("requestfailed", lambda r: self._cdn(r.url, r.failure))
        page.on("response", lambda r: r.status >= 400 and self._cdn(r.url, r.status))

    def _cdn(self, url, why):
        if any(h in url for h in CDN_HOSTS):
            self.cdn.append(f"{url} ({why})")
        elif isinstance(why, int):
            self.errors.append(f"HTTP {why}: {url}")

    def check(self):
        if self.cdn:
            pytest.skip("CDN unreachable: " + "; ".join(self.cdn))
        assert self.errors == []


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


@pytest.mark.parametrize("major", ["SE", "CPE", "EE", "ME"])
def test_new_student_in_another_major(page, server, cases, major):
    """Sign-up wizard: a new student, freshman, no courses, in another major -> Fall 2027."""
    case = cases[f"{major.lower()}-freshman"]
    load(page, server + "/index.html")
    page.fill("#email", "e2e-student@calpoly.edu")          # a made-up address; the page keeps it in localStorage
    page.press("#email", "Enter")
    page.fill("#wzName", "Test")
    page.click("button[data-act=wizardNext]")
    page.check(f"input[name=wzMajor][value={major}]")
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzCatalog][value=semester]")
    page.click("button[data-act=wizardNext]")
    page.check("input[name=wzStanding][value=freshman]")
    page.click("button[data-act=wizardNext]")
    reload_after(page, lambda: page.click("button[data-act=wizardDone]"))   # a new major reloads the page
    assert page.input_value("#majorPick") == major and page.input_value("#planStart") == "SP 2027"
    assert page.inner_text("#myList").strip() == "No courses yet"
    set_start(page, "F 2027")
    assert rendered_plan(page) == expected(case)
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
