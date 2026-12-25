# Handoff

State of `main` after the fixes made since the reports (tag `report-2026-12-18`; fixes 0, a, b, c and d, below)
and the GitHub Pages deployment. Every limitation, with sources, is in `docs/report/limitations.md`; this page
only says where things are and how to rerun them.

## Fixes since the report

`docs/report/changes_since_report.md` describes each fix and lists every number that differs from the tag:

- **Fix 0:** `options_taken.json` regenerated with the current simulator hash; `tests/test_simulate.py` checks it.
- **Fix a:** a "Select from the following: N" amount is kept on the groups it covers (`tests/test_amounts.py`).
- **Fix b:** STAT-g13 (List A) needs three courses (`count: 3`), planned as one set (`choice.sticky_set` in
  Python, `ruleSet` and `settleChoices` in the planner).
- **Fix c:** EE's two concentrations are read, with their footnote rules (EE-r6 to EE-r11).
- **Fix d:** units on a section header row are kept as the amount of the section's groups (Biochemistry,
  Chemistry).

## Deployment

`.github/workflows/pages.yml` deploys `web/` (and nothing else) to GitHub Pages on every push to `main` and on
manual dispatch: https://tannosukeee.github.io/senior-project/. Settings > Pages > Source must be "GitHub
Actions". The page loads only files inside `web/`, by relative path, so it works under the `/senior-project/`
subpath; `data/raw/` is not served. `prereq.analysis.polyratings` also writes `web/polyratings/LICENSE` and
`NOTICE`, linked from the Electives section. To run the browser test against a server that serves `web/` under
a subpath, set `E2E_BASE_URL` (for example `http://127.0.0.1:8000/senior-project`).

## Rules shared by the planner and the analyses

Each rule has one definition in the analyses (`src/prereq/analysis/choice.py` unless noted) and one in the
planner (`web/index.html`). Tests in `tests/test_choice.py` and `tests/test_web_planner.py` check that the two
agree.

| Rule | Analyses | Planner |
|---|---|---|
| Option in a choose-one group: fewest extra prerequisite units, then earliest finish term (offerings and standing), then catalog order | `choose_option`, `finish_terms` | `ruleOption`, `makeFinish` |
| Sticky choice: a started option wins; else keep the earlier choice unless the rule's pick finishes at least `SWITCH_TERMS = 2` terms earlier | `sticky_option`, `SWITCH_TERMS` | `ruleOption`, `settleChoices` (stored in `me.plan.rule`) |
| Stored picks reset on a major or concentration change and on removing a completed course (a pick from removed courses came from wrong input); adding a course keeps them | none: the simulation never removes courses | `resetPicks`, `removeCourse` |
| A course counts for one requirement group only | `claim_options` | `usableOptions` |
| Elective groups are not planned: the `elective` flag in `programs.json` | `is_elective` | `isElective` |
| Two-course capstones in consecutive terms (our assumption; ME 4465/4466 added for HVAC&R) | `CAPSTONE_PAIRS` | `CAPSTONE_PAIRS`, `buildPlan` |
| Either/or prerequisite: a branch on the plan or done wins (the quickest); else fewest extra units (the branch's courses and what they pull in, not on the plan or done), then earliest finish, then catalog order | `pick_branch`, `branch_units`, `pulled_courses`, `finish_terms(...).ready` | `usedCourses`, `branchUnits`, `pulledCourses`, `readyTerm` |
| A 4000-level course whose only prerequisite is consent also needs senior standing (our assumption; only planned case EE 4465) | `consent_needs_senior`, applied by `load_graph` | consent block after `byId` is built |
| Bridge course: title starts with "Bridge" and the prerequisite is only a placement (MATH 1263 only). Not usable as a prerequisite, never pulled in, not a group option, unless the student has taken it | `transition_only`, `placement_only` in `src/prereq/analysis/q2s.py`; `State.args`, `State.options` in `simulate.py` | `isBridge` (next to the consent block), `usable`, `isKnown`, `scheduleSet` |
| A course is never placed before its corequisite (`coreq` tree): a corequisite not done or attempted comes into the same term or the course waits; mutual corequisites land together | `State.with_coreqs` (simulate.py) | `withCoreqs` |
| "<Name> major" prerequisite: met only for that major; other majors drop the branch | `for_major`, `with_major` | `forMajor` |
| "Concurrent:" courses on the plan go in one term: a bundle is a connected set of "concurrent" edges (EE 4461 with EE 4463 and EE 4465); it goes only if every member is ready, offered and fits | `bundles`, `concurrent_partner`; used in `simulate_student` via `State.with_coreqs` | `bundles`, `withCoreqs` |

Every analysis reads the graph through `choice.load_graph`, never with `json.load`.

## Concentrations (planner only)

- **Data.** `prereq.graph.programs` reads the concentration tables of CS (5), CPE (6), ME (4) and EE (2) into
  `programs.json` `<major>.concentrations` (`key`, `name`, `source` = page:line of the table, `groups`) and
  the General Curriculum heading into `<major>.general_curriculum`. `<major>.groups` is unchanged: core +
  General Curriculum, which every analysis reads, so no analysis number changes. EE's two (Electronics,
  Controls, and Communications; Power) are read since fix c (`CONCENTRATION_MAJORS` in
  `src/prereq/graph/programs.py`), with their footnote rules EE-r6 to EE-r11 in `elective_fill.json`.
- **Ids.** A concentration group with the same kind and options as a General Curriculum group takes its id
  (CPE-g25, CPE-g26, CPE-g27; ME-g29 to ME-g32), so the senior project the CPE and ME concentrations repeat is
  one group, not two, and the student's choice in it carries over. Other ids are `<major>-<key>-g<k>`.
- **Export.** `prereq.web.export_programs` adds `general_curriculum` and `concentrations` (each with its own
  dominance, computed on the core + concentration groups) to `web/programs_data.js`. With the 19 new
  subjects in the graph it takes about 13 minutes (23 analyses).
- **Planner.** "Concentration" control under Major, shown for CS, CPE, ME and EE, default "General Curriculum";
  saved as `me.concentration`, cleared when the major changes; changing it reloads the page, as the major
  does. The bootstrap script swaps the General Curriculum groups for the concentration's groups and uses
  its dominance; an unknown key falls back to the General Curriculum.
- **Free courses.** An option row followed by "& Select any ... course" keeps that text in the group's
  `plus` list (aligned with `options`); the planner shows it in the requirement's name and under the plan,
  and does not schedule it.
- **The CPE Embedded Systems parse bug (fixed).** The table (`data/raw/programs/bs-cpe.html:606`) has
  "Select from the following: 6" with the options "MATH 1151 & MATH 2343" and "MATH 2341" followed by a
  row "& Select any BIO, BOT, MCRO, MSCI, CHEM, MATH, ASTR, GEOL, PHYS, or STAT course", the second half of
  the option "MATH 2341 & a science course". That row has no course code, so `parse_table` read it as a
  plain label: it closed the choice group and became the label of the next row, the required EE 2328
  ("& Select any BIO, ..." instead of "Signals and Systems"), and the science course was lost. Computer
  Hardware Engineering has the same pattern ("MATH 2341" then "& Select any MATH course",
  `bs-cpe.html:600`); there the next row was a label, so only the MATH course was lost. Now a comment row
  starting with "&" inside an open choice group is attached to the option above it, in `plus`
  (`src/prereq/graph/requirements.py`, `parse_table`). No core or General Curriculum table has such a row,
  so `requirements.json` and `<major>.groups` do not change. Tests: `tests/test_concentrations.py`.

## Catalog data: 33 subjects (December 2026)

- **Pages.** `data/raw/semester-2026/` holds one catalog page per subject or department; `MANIFEST.json`
  records the URL, date, method and HTTP status of the 19 added in December 2026 (AERO, ART, BIO, BMED, BOT,
  BUS, COMS, ECON, ENGL, GRC, HLTH, ISLA, ITP, KINE, MCRO, MSCI, PHIL, PSY, WGQS), fetched with curl from
  `https://catalog.calpoly.edu/courses/<subject>/`, one page at a time, 1.5 s apart. These were every subject
  with a course in a requirement group of the 8 majors (concentrations included) and no catalog node. The
  earlier count of 18 is not recorded anywhere in the repo; every committed `programs.json` names these 19.
- **Pipeline.** `prereq.scrape.extract`, `prereq.parse.clauses`, `prereq.graph.build`,
  `prereq.graph.quarter`, `prereq.graph.requirements`, `prereq.graph.programs`,
  `prereq.web.export_programs`, then the full chain below. `extract` reads every `*.html` in the folder, so
  a new page needs no code change. The graph now has 2084 catalog courses (975 before) and
  `web/graph_data.js` is 1.31 MB (629 KB before).
- **Cross-listed ids.** `SUBJECT_PRIORITY` in `src/prereq/graph/build.py` now lists every scraped subject:
  the 13 old ones, then the 7 that used to be unlisted (ASTR, CHE, DAT, ENVE, GEOL, PHY, PSC, in the
  alphabetical order they had), then the 19 new ones. An unlisted subject ranks after every listed one, so a
  first build with only the 19 appended renamed PSC 4424/4425 to BIO 4424/4425. `tests/test_new_subjects.py`
  checks the order. Two former external ids are now merged into existing courses: BIO 4451 is CHEM 4451 and
  ECON 4011 is DATA 4011 (both "Crosslisted as ...").
- **Requirement lists.** Cross-listed codes now resolve to one id (BIO 2252 -> CHEM 2252, BIO 3318 ->
  CHEM 3318, BMED 4434/4435 -> ME 4434/4435), all in elective lists; `parse_table` keeps an option once when
  the catalog lists a course under both codes (CS Approved External Electives).
- **q2s duplicate mapping (fixed).** A cross-listed course is a row on each department's page, and both rows
  carry the "Formerly" note, so `build_mapping` gave e.g. CSC 469 -> [CPE 4669, CSC 4669], which q2s
  canonicalised to [CSC 4669, CSC 4669]; such a quarter course had no primary semester course. q2s now keeps
  each id once (`src/prereq/analysis/q2s.py`, `s2`). This was already the case in `main` for CSC 123, 431,
  458, 469, 569, 357, 453, 321 and MATH 253 (CPE/CSC and DATA/MATH pairs); the ART page added CSC 350/450.
  CSC 123, 431, 458 and 569 now have a primary course (176 primary mappings, 172 before; the bottleneck
  comparison in `docs/analysis/q2s.md` covers 176 aligned pairs, 171 before).
- **Unparsed prerequisites.** In the new subjects 266 courses have a prerequisite piece the parser leaves as
  OTHER (118 distinct texts, mostly "English major", "Philosophy major", "Graphic Communication major"). The
  "<Name> major" ones now follow the major rule (below); any other OTHER text still counts as met.

## Corequisites and "<Name> major" prerequisites

- **Corequisite trees.** `prereq.graph.build` parses each "Corequisite:" clause with the prerequisite parser
  into a node's `coreq` tree (135 courses); the `coreq` edges stay as before but lose the either/or (BIO 1112
  needs one of nine courses).
- **Placement rule.** A course is never placed in a term before its corequisite: a corequisite neither done
  nor attempted comes into the same term, with its own corequisites, or the course waits; if they do not fit
  together under the cap, all wait. Mutual corequisites (ME 1148 and IME 1143) therefore land together.
  Planner: `withCoreqs` in `web/index.html`, called from `schedulePlan`; corequisites not on the plan are
  added by `scheduleSet`. Simulation: `State.with_coreqs` in `src/prereq/analysis/simulate.py`, called from
  `simulate_student`; `State.plan` adds them. "Attempted" includes a failed attempt: no catalog corequisite
  asks for a grade (`tests/test_coreqs.py` checks the texts), so a failed corequisite does not block the
  course that lists it. The earliest-finish model (floats, minimum terms, the option rule) still ignores
  corequisites.
- **Major rule.** `required_major`, `for_major` and `with_major` in `src/prereq/analysis/choice.py`;
  `requiredMajor` and `forMajor` in `web/index.html`, applied once at load (the page reloads when the major
  changes), next to the consent rule. An OTHER leaf whose whole text is "<Name> major(s)" is met only when
  <Name> is the student's major (`programs.json` "name"); an either/or drops a leaf for another major, an AND
  with one is unmet, and a tree with nothing left becomes graduate standing (no planned course of any major
  is in that case). The analyses apply it per major in `Curriculum`, `crossmajor.analyse_major`,
  `export_programs.dominance`, the CS dominance report and the q2s structure (both CS catalogs). The planner's
  panel still shows the catalog's tree (`shownTree`), with the major leaf marked "have" or "missing".
  Planned courses it makes stricter: PHIL 3323 (CS, SE, CPE) and MATH 3051 and MATH 3111 (options of the CS
  Privacy and Security and CPE Security concentrations), which now need junior standing. `tests/test_major_rule.py`.

## Quarter to semester mapping by description similarity (December 2026)

- **What.** `prereq.analysis.embed_mapping` matches each quarter CSC and MATH course (2022-26,
  `data/raw/quarter-2025`, read with `extract_quarter.extract_block`; `data/interim/quarter_clauses.json` is stale,
  every course twice) to semester courses by nearest neighbours under cosine similarity: title character 3-grams,
  TF-IDF, and `sentence-transformers/all-MiniLM-L6-v2` at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`.
  Candidates: the 2084 semester courses (cross-listed rows merged as in the graph), all and same subject only.
  Writes `data/processed/embed_mapping.json` and `docs/analysis/embed_mapping.md` (generated from the JSON).
  About 45 s on CPU. `tests/test_embed_mapping.py`.
- **Truth and split.** Formerly notes (166 quarter courses) are the truth; `official_mapping.json` (65) is
  scored separately. One seeded split (2026) by subject and by whether a Formerly target exists; the TF-IDF
  settings (60) and the text field are chosen on validation MRR, every reported number is on test.
- **Leakage.** `clean` drops every sentence with Formerly / Replaced / Replaces, Crosslisted as, a requisite
  clause, or a list of courses that block credit, then every course code; `LEAK` is what the test looks for.
- **Model.** `pip install -r requirements.txt` (now fully pinned: sentence-transformers 6.3.0, transformers
  5.26.0, torch 2.15.0, scikit-learn 1.9.1, ...). The first run downloads the model (87 MB) to the Hugging Face
  cache; run with `HF_HUB_OFFLINE=1` afterwards.
- **Formerly parser fix.** `REF_RE` in `src/prereq/graph/quarter.py` read a semester code in a note as a quarter
  code ("credit for both MATH 141 and MATH 1261" gave MATH 126 -> MATH 1261, 1262). 8 false entries are gone
  (IME 446, KINE 113, KINE 114, MATH 126, MATH 420, MATH 426, PHYS 112, PHYS 114); `web/quarter_data.js` and
  `q2s` were regenerated: Formerly coverage 167 -> 166 quarter courses, any source 182 -> 181; nothing else in
  `q2s.json`, the reports or the planner outputs changed.

## Suggested electives: "Auto-fill electives" (December 2026)

- **What.** A planner toggle (`me.plan.fillElectives`, off by default, next to Summers). When on,
  `fillElectives` in `web/index.html` puts courses from the student's elective lists (groups flagged
  `elective`, major and concentration) into the room each term of the required plan leaves, labelled
  "suggested elective". The required plan, its terms and the bounds do not change; the plan is never longer.
- **Data, not code.** `PYTHONPATH=src .venv/bin/python -m prereq.graph.elective_fill` (1 s, after
  `prereq.graph.programs`) writes `data/processed/elective_fill.json` and `web/elective_fill_data.js`: 56
  constraint rows (course set by groups, codes, level range, subject prefixes; min and/or max on units or
  courses; the catalog's words and file:line, checked at build time), 13 notes, and 60 excluded courses with
  the reason (approval or consent, variable topic, Credit/No Credit only). Caps come from the footnote text
  itself (`CAP_FORMS`). It reads the catalog pages directly; `programs.py` and the analyses are untouched, so
  nothing in the full chain needs a rerun.
- **Selector.** One for all rows: min rows from the narrowest course set; options in the option rule's order;
  only options with no extra prerequisite units and no unparsed corequisite; for a row with a min and no max, an option that fits in what the row still needs before one that
  passes it (least excess first);
  skip one that would break a max row or has no valid term;
  place it in the term with the most room left (ties to the earlier). Shortfalls are reported.
- **Cases.** `node scripts/planner_cases_electives.mjs` -> `data/processed/planner_cases_electives.json` (CS,
  CS AI and ML, EE, MATH, STAT; Fall 2027 freshman, cap 16; `ge` per case). `tests/test_elective_fill.py` checks them against
  graph.json and the catalog, and that both files match a fresh run.
- **Open.** Free-text lists are notes, not filled; MATH is General track only; STAT-g13 is three courses (`count: 3`, fix b);
  a suggestion's unparsed corequisite counts as not met (`coreqMet`; required courses keep "met"). See `docs/report/limitations.md`, section (a).

## Flowchart check (branch `evaluation`)

- **What.** `prereq.evaluation.flowchart_check` compares our plans with the example flowcharts published by Cal
  Poly College of Engineering Student Services (2026-2028 semester catalog). They are examples, not official
  plans: each chart says so in its heading and note, stored in its JSON and quoted in
  `data/raw/flowcharts/2026-28/SOURCE.md`. Never call them official.
- **Inputs.** 28 hand transcriptions (`data/raw/flowcharts/2026-28/**/*.json`, one per image). Checked by hand:
  csc-general and csc-aiml in full, one sampled term in each other file; the rest is unchecked.
- **Runs.** The planner in Node (`scripts/flowchart_plans.mjs`): 4-year charts as a freshman, transfer charts
  as a junior with the "potential transfer credit" panel as completed (our assumption). Writes
  `data/processed/flowchart_check.json` and `docs/analysis/flowchart_check.md` (validity, order, reverse
  check, coverage, term shift, units). `tests/test_flowchart_check.py` pins the checked terms and checks that
  both outputs match a fresh run.
- **Judgments.** The reading of each reverse-check finding is hand-written (`JUDGMENT` in the module); the
  test fails if a new finding has none.

## Rerun the full chain

From the repo root, in this order (`PYTHONPATH=src .venv/bin/python -m ...`). Times are from the last full
run on this machine.

| Step | Command | Time |
|---|---|---|
| Simulation (1000 students per major) | `prereq.analysis.simulate 1000` | 1 min |
| Options taken, senior-project sensitivity | `prereq.analysis.options_taken 1000` | 1 min |
| Cross-major comparison | `prereq.analysis.crossmajor` | 1 s |
| Quarter to semester | `prereq.analysis.q2s` | 1 s |
| Dominators | `prereq.analysis.dominance` | 10 s |
| Prediction, 1 seed | `prereq.analysis.predict` | 7-8 min |
| Prediction, 5 seeds | `prereq.analysis.predict 5` | 8-10 min |
| Explanations | `prereq.analysis.explain` | 1.5-2 min |
| GNN | `prereq.analysis.gnn` | 7-11 min |
| Results report | `prereq.report.results` | 2 s |
| Changes report | `prereq.report.changes` | 1 s |
| Quarter to semester by description (independent of the rest) | `prereq.analysis.embed_mapping` | 45 s |
| Plans against the example flowcharts (after any planner or graph change) | `prereq.evaluation.flowchart_check` | 1.5 s |

About 30 minutes in all. Run the steps in this order: later steps read earlier outputs. `q2s.json` comes out
with a different key order on each run but the same data; restore it with `git checkout` if nothing else
changed.

## Checks after any planner change

```
PYTHONPATH=src .venv/bin/python -m pytest -q        # includes the Node planner checks
node scripts/planner_cases.mjs                      # 12 fixed cases -> data/processed/planner_cases.json
node scripts/export_about_whatif.mjs                # web/about_whatif.js, the about page's what-if data
node scripts/planner_units.mjs                      # data/processed/planner_units.json
node scripts/planner_cases_electives.mjs           # 5 toggle-on cases -> data/processed/planner_cases_electives.json
node scripts/planner_cases_e2e.mjs                 # the plans the browser test expects -> data/processed/planner_cases_e2e.json
PYTHONPATH=src .venv/bin/python -m pytest -m e2e   # browser test (requirements-e2e.txt; skips if a CDN is unreachable)
git diff --stat data/processed web/about_whatif.js
```

The browser test is not in the default run (`addopts = "-m 'not e2e'"`). Setup once:
`.venv/bin/python -m pip install -r requirements-e2e.txt && .venv/bin/python -m playwright install chromium --only-shell`.
It drives the sample student to CS AI&ML from Fall 2027 (auto-fill off, on, reload, off), four new students
through the sign-up wizard (SE, CPE, EE, ME), and the about page, and compares each rendered plan with
`planner_cases_e2e.json`.

`tests/test_planner_cases.py` fails until the committed `planner_cases.json` matches a fresh run: read the
difference, then commit the new file. To compare with an older planner:
`git show HEAD:web/index.html > /tmp/old.html && node scripts/planner_cases.mjs --index /tmp/old.html --out /tmp/old.json`.
If a rule changes what the simulation does, rerun the full chain as well. After a change to the requirement
parser, first rebuild the data: `prereq.graph.programs` (1 s) then `prereq.web.export_programs` (13 min).
Any change to `web/index.html` or `src/prereq/analysis/*.py` shifts line numbers that
`docs/report/limitations.md` cites: `tests/test_doc_refs.py` fails with the stale ones (each reference must
sit next to the identifier it cites, or have its expected text in the test's `TEXT` table).
The 12 cases are the 10 General Curriculum cases plus a CS Artificial Intelligence and Machine Learning and a
CPE Embedded Systems freshman (these two record `concentration`).

## Known open issues (from `docs/report/limitations.md`)

- GE and technical electives are not scheduled; the plan holds 47.5-70.3% of the catalog's degree units.
- Terms left is a lower bound (every course offered every term, no failures).
- Catalog order is the final tie-break between options.
- SE-g13 is flagged as an elective although it asks for one course. (STAT-g13 is now planned as three
  courses, fix b.)
- Consent of instructor is not modelled beyond the senior-standing assumption.
- `q2s.json` key order changes between runs.
- Simulation parameters (pass rates, loads) are assumptions, not fitted; every model is evaluated on
  simulated students only.
- The GNN decision rule uses AUC only.
- The planner has no AP input, so it never suggests MATH 1263 Bridge Calculus II, meant for a 4 or 5 on AP
  Calculus BC.
- Concentrations: planner only (EE's two are read since fix c); a concentration's free course ("& Select any ...
  course") is not scheduled.
- GE-area prerequisites count as met; GE courses in subjects with no catalog page (HIST, SOC, ...) are not
  in the course picker.
- Floats, the minimum terms and the option rule ignore corequisites; only placement enforces them.
- OTHER prerequisite texts that are not "<Name> major(s)" still count as met ("English major or minor",
  "one of the following majors: CPE, CSC, ...").

## Planned next steps

1. **Concentrations, what is left.** Done for CS, CPE, ME and EE (fix c) in the planner (above). Open:
   whether the analyses should run per concentration (they keep the General Curriculum).
2. **Subjects with no nodes: done** (December 2026, above), and "<Name> major" prerequisites. Open: the
   quarter-2025 pages of the new subjects, so the quarter picker lists their old codes. Bundling "concurrent"
   courses in the simulation: done (`tests/test_concurrent.py`).
3. **Quarter to semester mapping from course descriptions: done** (above). Open: use the matches for the 51
   quarter courses with no Formerly target (not scored, no truth), and the generic department courses
   (Special Problems, Cooperative Education), which the text alone cannot tell apart.
4. **Technical-elective auto-fill** in the planner: a toggle, off by default, that places elective courses in
   the room each term leaves.
