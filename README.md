# Course Planner: Cal Poly prerequisite graph

A course planner for Cal Poly San Luis Obispo bachelor's programs, built from the prerequisite graph of the
2026-28 semester catalog. The repository also holds the analyses behind it: simulated cohorts of students
taken through the planner's own rules, late-graduation prediction, and checks of the plans against the
catalog and against example flowcharts.

**Live planner:** https://tannosukeee.github.io/senior-project/ (deployed from `web/` by
`.github/workflows/pages.yml`).

## What the planner does

The planner is a static page (`web/index.html`, with an about page, `web/about.html`). It runs in the
browser, has no server, and keeps what you enter in the browser's local storage.

- **Your degree:** pick a major (and a concentration for CS, CPE, EE and ME), list the courses you have
  taken (semester codes, or quarter 2022-26 codes mapped to semester courses), and your standing.
- **A term-by-term plan** to graduation that follows the prerequisites, corequisites, class standing, the
  terms each course is offered and a unit cap per term. Optional summers.
- **What to take next:** the courses that cannot wait (zero float), what each one unlocks, and the minimum
  terms left.
- **Electives:** an "Auto-fill electives" toggle that places courses from your elective lists in the room the
  plan leaves; an Electives list with Polyratings reported-grade labels; "Electives like your courses",
  suggestions by catalog-description similarity.
- **Every San Luis Obispo bachelor's program:** 67 programs and 125 concentrations are read from the catalog
  (`docs/analysis/program_health.md`). The 8 majors with full analyses are CS, SE, CPE, EE, ME, MATH, STAT and
  PHYS. Each program shows a banner with the automated checks it fails.

## Main findings

The simulated students are not Cal Poly records. Every model is evaluated on simulated students only.

- **Degree length.** 1,000 simulated students per major. The share that finishes on time ranges from 6% in
  Electrical Engineering to 96% in Statistics (`docs/report/results.md`, from `data/processed/simulation.json`;
  details in `docs/analysis/simulation.md`).
- **The prerequisite graph does not help prediction.** Adding four structural features (remaining float,
  critical courses done, dominator depth, courses blocked downstream) to the tabular features changes AUC by
  −0.003 (`docs/analysis/predict.md`). A graph neural network reaches AUC 0.803, the same network without
  edges 0.803, and logistic regression on the hand-crafted features 0.801: "the graph does not earn its place"
  (`docs/analysis/gnn.md`, from `data/processed/gnn.json`). Permutation importance is in
  `docs/analysis/explain.md`.
- **Two tiers of fragility.** Mechanical and Electrical Engineering are in the top three under the full
  index and every leave-one-out variant; the other 6 majors lie within 0.154 of each other and swap places (`docs/analysis/crossmajor.md`).
- **The semester conversion made the CS degree longer through class standing.** The minimum time with class
  standing went from 2.33 to 3.5 years (`docs/analysis/q2s.md`).
- **The plans against example flowcharts.** Cal Poly Engineering Student Services publishes example
  flowcharts, not official plans. Of 28 charts, 26 are compared with a plan: 0 violations of prerequisites,
  corequisites, standing, offerings, the cap or bundles, and 658 of 665 chart course slots (98.9%) are on our
  plan (`docs/analysis/flowchart_check.md`).
- **Every program read.** Of the 67 programs, 21 pass the automated checks and 46 need work; of the 125
  concentrations, 92 pass and 33 need work (`docs/analysis/program_health.md`). A pass means the checks
  found nothing; it is not a verification.

Other analyses: `docs/analysis/dominance.md` (dominator courses), `docs/analysis/empty_terms.md` (sparse
terms), `docs/analysis/embed_mapping.md` (quarter to semester by description similarity),
`docs/analysis/elective_suggest.md` (the electives-like-yours evaluation), `docs/analysis/polyratings.md`
(Polyratings coverage). The generated summary is `docs/report/results.md`.

**Reports and changes.** The reports were sent from tag `report-2026-12-18`.
`docs/report/changes_since_report.md` lists every number that has changed since, with its value then, its
value now and the fix that changed it.

## How to run

Python 3.11 or later (`pyproject.toml`) and Node.js (for the planner checks, which run the page's code in
Node). Run everything from the repository root.

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Tests.**

```
.venv/bin/python -m pytest -q          # default suite, includes the Node planner checks
.venv/bin/python -m pip install -r requirements-e2e.txt
.venv/bin/python -m playwright install chromium --only-shell
.venv/bin/python -m pytest -m e2e      # browser tests, headless Chromium; web/ served on a free port
```

The browser tests skip if a CDN the page loads is unreachable. To test a copy served elsewhere, set
`E2E_BASE_URL` (for example `http://127.0.0.1:8000/senior-project`).

**The planner locally.** `python3 -m http.server -d web 8000`, then open http://127.0.0.1:8000/.

**Rebuild the data and the analyses**, in this order (later steps read earlier outputs). Each is
`PYTHONPATH=src .venv/bin/python -m <module>`:

1. From the saved catalog pages: `prereq.scrape.extract`, `prereq.parse.clauses`, `prereq.graph.build`,
   `prereq.graph.quarter`, `prereq.graph.requirements`.
2. Programs: `prereq.graph.programs`, `prereq.graph.all_programs`, `prereq.graph.elective_fill`,
   `prereq.web.export_programs`.
3. Simulation and structure: `prereq.analysis.simulate 1000`, `prereq.analysis.options_taken 1000`,
   `prereq.analysis.crossmajor`, `prereq.analysis.q2s`, `prereq.analysis.dominance`.
4. Prediction: `prereq.analysis.predict`, `prereq.analysis.predict 5`, `prereq.analysis.explain`,
   `prereq.analysis.gnn`.
5. Checks and the planner's extras: `prereq.evaluation.flowchart_check`, `scripts/empty_terms.py` (run with
   the Python above), `prereq.analysis.embed_mapping`, `prereq.analysis.elective_suggest`,
   `prereq.analysis.polyratings` (after the fetch below).
6. Planner cases: `node scripts/planner_cases.mjs`, `node scripts/planner_units.mjs`,
   `node scripts/planner_cases_electives.mjs`, `node scripts/planner_cases_e2e.mjs`,
   `node scripts/export_about_whatif.mjs`.
7. Reports: `prereq.report.results`, `prereq.report.changes`.

`docs/dev/handoff.md` has the run times and what each step reads. `data/processed/q2s.json` comes out with a
different key order on each run but the same values. `prereq.analysis.embed_mapping` downloads a
sentence-transformers model on its first run.

**Polyratings.** The dump is AGPL-3.0 and is not committed. Fetch it at the pinned commit, then build the
per-course numbers:

```
.venv/bin/python scripts/fetch_polyratings.py
PYTHONPATH=src .venv/bin/python -m prereq.analysis.polyratings
```

The fetch checks each file against its git blob hash (`data/raw/polyratings/SOURCE.md`).

## Repository layout

```
src/prereq/
  scrape/       read the saved catalog pages
  parse/        prerequisite text to clause trees
  graph/        the course graph, degree requirements, every program, elective rules
  analysis/     simulation, cross-major, q2s, dominance, prediction, GNN, Polyratings, suggestions
  evaluation/   plans against the example flowcharts
  report/       generated report pages (results, changes)
  web/          export of program data for the planner
scripts/        Node runs of the planner's code, the sparse-term study, the Polyratings fetch
web/            the planner, as served (index.html, about.html, data files, programs/, polyratings/)
data/raw/       saved catalog pages, flowchart transcriptions, official mapping documents
data/interim/   parsed catalog text
data/processed/ generated data (graph, programs, simulation, models, planner cases)
docs/analysis/  one generated report per analysis
docs/report/    results, limitations, changes since the report
docs/dev/       handoff notes; docs/decisions/, docs/weekly/
tests/          pytest suite; tests/e2e/ browser tests
.github/workflows/pages.yml   deploys web/ to GitHub Pages
LICENSE       MIT License, for the code (see Licences)
```

Only `web/` is published. Nothing under `data/raw/` is served.

## Data sources and licences

- **Cal Poly catalog pages** (catalog.calpoly.edu, 2026-28 semester catalog; 2022-26 quarter catalog), saved
  in `data/raw/semester-2026/`, `data/raw/programs/`, `data/raw/programs-all/` and `data/raw/quarter-2025/`;
  `data/raw/semester-2026/MANIFEST.json` records URLs and fetch dates. The repository states no licence for
  them.
- **Example flowcharts**, Cal Poly College of Engineering Student Services, transcribed by hand
  (`data/raw/flowcharts/2026-28/SOURCE.md`). They are examples, not official plans.
- **Polyratings** (https://polyratings.dev), the data dump at
  https://github.com/Polyratings/polyratings-data, pinned commit
  `d17883428713b458a15d26a362d0f2994c12e888`, **AGPL-3.0**. Only per-course aggregates are committed, under
  the same licence: `data/processed/polyratings/` (`LICENSE`, `NOTICE`) and `web/polyratings_data.js`, served
  with `web/polyratings/NOTICE` and `LICENSE`. No professor names or ids, no review text.
- **Fonts:** Barlow Condensed and Source Sans 3, SIL Open Font License (`web/fonts/OFL*.txt`).
- **Photo** on the about page: "Frank E. Pilling Building, exterior, Cal Poly SLO (September 2018) 1.jpg" by
  Stilfehler, CC BY-SA 4.0, modified (duotone).

## Licences

- **Code:** the code in this repository is under the MIT License (`LICENSE`).
- **Polyratings data:** `data/processed/polyratings/`, `web/polyratings_data.js` and `web/polyratings/` are
  derived from the Polyratings data dump and remain under AGPL-3.0, with their own `LICENSE` and `NOTICE`
  (`data/processed/polyratings/LICENSE` and `NOTICE`; served as `web/polyratings/LICENSE` and `NOTICE`).
  Anyone who republishes the planner with that data must follow the AGPL for it.
- **Fonts:** Barlow Condensed (Copyright 2017 The Barlow Project Authors) and Source Sans 3 (© 2023 Adobe),
  SIL Open Font License 1.1 (`web/fonts/OFL-barlow-condensed.txt`, `web/fonts/OFL.txt`).
- **Photo:** `web/img/pilling-building-duotone.jpg` and `-800.jpg`, "Frank E. Pilling Building, exterior,
  Cal Poly SLO (September 2018) 1.jpg" by Stilfehler
  (https://commons.wikimedia.org/wiki/File:Frank_E._Pilling_Building,_exterior,_Cal_Poly_SLO_(September_2018)_1.jpg),
  CC BY-SA 4.0, modified (duotone); credited in `web/about.html`.
- **Cal Poly catalog pages:** `data/raw/` holds Cal Poly's catalog pages (and the flowchart transcriptions and
  mapping documents), kept for reproducibility and not covered by the MIT License. The repository records no
  licence for them.

## Limitations

Every known limitation, with its source, is in `docs/report/limitations.md`. Among them: GE is not
scheduled, simulation parameters (pass rates, loads) are assumptions rather than fitted values, and a
program that passes the automated checks has not been verified by a person.
