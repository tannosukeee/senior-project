# Handoff

State after the concentrations work (branch `concentrations`, from `main` after the post-test fixes). Every
limitation, with sources, is in `docs/report/limitations.md`; this page only says where things are and how to
rerun them.

## Rules shared by the planner and the analyses

Each rule has one definition in the analyses (`src/prereq/analysis/choice.py` unless noted) and one in the
planner (`web/index.html`). Tests in `tests/test_choice.py` and `tests/test_web_planner.py` check that the two
agree.

| Rule | Analyses | Planner |
|---|---|---|
| Option in a choose-one group: fewest extra prerequisite units, then earliest finish term (offerings and standing), then catalog order | `choose_option`, `finish_terms` | `ruleOption`, `makeFinish` |
| Sticky choice: a started option wins; else keep the earlier choice unless the rule's pick finishes at least `SWITCH_TERMS = 2` terms earlier | `sticky_option`, `SWITCH_TERMS` | `ruleOption`, `settleChoices` (stored in `me.plan.rule`) |
| A course counts for one requirement group only | `claim_options` | `usableOptions` |
| Elective groups are not planned: the `elective` flag in `programs.json` | `is_elective` | `isElective` |
| Two-course capstones in consecutive terms (our assumption) | `CAPSTONE_PAIRS` | `CAPSTONE_PAIRS`, `buildPlan` |
| A 4000-level course whose only prerequisite is consent also needs senior standing (our assumption; only planned case EE 4465) | `consent_needs_senior`, applied by `load_graph` | consent block after `byId` is built |
| Bridge course: title starts with "Bridge" and the prerequisite is only a placement (MATH 1263 only). Not usable as a prerequisite, never pulled in, not a group option, unless the student has taken it | `transition_only`, `placement_only` in `src/prereq/analysis/q2s.py`; `State.args`, `State.options` in `simulate.py` | `isBridge` (next to the consent block), `usable`, `isKnown`, `scheduleSet` |

Every analysis reads the graph through `choice.load_graph`, never with `json.load`.

## Concentrations (planner only)

- **Data.** `prereq.graph.programs` reads the concentration tables of CS (5), CPE (6) and ME (4) into
  `programs.json` `<major>.concentrations` (`key`, `name`, `source` = page:line of the table, `groups`) and
  the General Curriculum heading into `<major>.general_curriculum`. `<major>.groups` is unchanged: core +
  General Curriculum, which every analysis reads, so no analysis number changes. EE's two concentrations are
  not read (`CONCENTRATION_MAJORS` in `src/prereq/graph/programs.py`).
- **Ids.** A concentration group with the same kind and options as a General Curriculum group takes its id
  (CPE-g25, CPE-g26, CPE-g27; ME-g29 to ME-g32), so the senior project the CPE and ME concentrations repeat is
  one group, not two, and the student's choice in it carries over. Other ids are `<major>-<key>-g<k>`.
- **Export.** `prereq.web.export_programs` adds `general_curriculum` and `concentrations` (each with its own
  dominance, computed on the core + concentration groups) to `web/programs_data.js`. It now takes about
  3.5 minutes (it was 8 analyses of about 9 s; now 23) and the file grew from 180 KB to 450 KB.
- **Planner.** "Concentration" control under Major, shown for CS, CPE and ME, default "General Curriculum";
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

About 30 minutes in all. Run the steps in this order: later steps read earlier outputs. `q2s.json` comes out
with a different key order on each run but the same data; restore it with `git checkout` if nothing else
changed.

## Checks after any planner change

```
PYTHONPATH=src .venv/bin/python -m pytest -q        # includes the Node planner checks
node scripts/planner_cases.mjs                      # 12 fixed cases -> data/processed/planner_cases.json
node scripts/export_about_whatif.mjs                # web/about_whatif.js, the about page's what-if data
node scripts/planner_units.mjs                      # data/processed/planner_units.json
git diff --stat data/processed web/about_whatif.js
```

`tests/test_planner_cases.py` fails until the committed `planner_cases.json` matches a fresh run: read the
difference, then commit the new file. To compare with an older planner:
`git show HEAD:web/index.html > /tmp/old.html && node scripts/planner_cases.mjs --index /tmp/old.html --out /tmp/old.json`.
If a rule changes what the simulation does, rerun the full chain as well. After a change to the requirement
parser, first rebuild the data: `prereq.graph.programs` (1 s) then `prereq.web.export_programs` (3.5 min).
The 12 cases are the 10 General Curriculum cases plus a CS Artificial Intelligence and Machine Learning and a
CPE Embedded Systems freshman (these two record `concentration`).

## Known open issues (from `docs/report/limitations.md`)

- GE and technical electives are not scheduled; the plan holds 47.5-70.3% of the catalog's degree units.
- Terms left is a lower bound (every course offered every term, no failures).
- Catalog order is the final tie-break between options.
- SE-g13 is flagged as an elective although it asks for one course; STAT-g13 needs three courses but is
  planned as one.
- Consent of instructor is not modelled beyond the senior-standing assumption.
- `q2s.json` key order changes between runs.
- Simulation parameters (pass rates, loads) are assumptions, not fitted; every model is evaluated on
  simulated students only.
- The GNN decision rule uses AUC only.
- The planner has no AP input, so it never suggests MATH 1263 Bridge Calculus II, meant for a 4 or 5 on AP
  Calculus BC.
- Concentrations: planner only; EE's two are not read; a concentration's free course ("& Select any ...
  course") is not scheduled.
- An either/or prerequisite takes the quickest branch: the CS AI & ML plan pulls in MATH 1264 + MATH 1265
  (8 units) for MATH 2621 although MATH 2263 (3 units, after the planned MATH 1262) would do.
- ME 4465 + ME 4466 (HVAC&R Senior Design Project I and II) are not in `CAPSTONE_PAIRS`, so the HVAC&R
  concentration's capstone is not held to consecutive terms. ME 4466 needs ME 4465, so the order holds.

## Planned next steps

1. **Concentrations, what is left.** Done for CS, CPE and ME in the planner (above). Open: EE's two
   concentrations; whether the analyses should run per concentration (they keep the General Curriculum);
   ME 4465 + ME 4466 in `CAPSTONE_PAIRS`; the MATH 2621 branch choice in the CS AI & ML plan.
2. **Scrape the subjects with no nodes.** Courses in these subjects appear in the 8 majors' requirement
   groups but have no catalog node, so their prerequisites are unknown. Counted on 2026-12-06 from
   `programs.json` and `graph.json`, there are 19: AERO, ART, BIO, BMED, BOT, BUS, COMS, ECON, ENGL, GRC,
   HLTH, ISLA, ITP, KINE, MCRO, MSCI, PHIL, PSY, WGQS. The earlier count was 18; check which one is new
   before scraping.
3. **Quarter to semester mapping from course descriptions:** embed each description and match by k nearest
   neighbours, alongside `src/prereq/graph/official_mapping.py`.
4. **Technical-elective auto-fill** in the planner: a toggle, off by default, that places elective courses in
   the room each term leaves.
