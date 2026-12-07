# Handoff

State at the end of the post-test fixes (branch `post-test`). Every limitation, with sources, is in
`docs/report/limitations.md`; this page only says where things are and how to rerun them.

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
node scripts/planner_cases.mjs                      # 10 fixed cases -> data/processed/planner_cases.json
node scripts/export_about_whatif.mjs                # web/about_whatif.js, the about page's what-if data
node scripts/planner_units.mjs                      # data/processed/planner_units.json
git diff --stat data/processed web/about_whatif.js
```

`tests/test_planner_cases.py` fails until the committed `planner_cases.json` matches a fresh run: read the
difference, then commit the new file. To compare with an older planner:
`git show HEAD:web/index.html > /tmp/old.html && node scripts/planner_cases.mjs --index /tmp/old.html --out /tmp/old.json`.
If a rule changes what the simulation does, rerun the full chain as well.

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

## Planned next steps

1. **Concentrations** for CS, CPE and ME. Only the general curriculum is parsed (`programs.json`; CPE-g13 is
   the note "See General Curriculum and list of Concentrations below"). The CPE Embedded Systems
   concentration (`data/raw/programs/bs-cpe.html:572`) has a parse bug to fix first.
2. **Scrape the subjects with no nodes.** Courses in these subjects appear in the 8 majors' requirement
   groups but have no catalog node, so their prerequisites are unknown. Counted on 2026-12-06 from
   `programs.json` and `graph.json`, there are 19: AERO, ART, BIO, BMED, BOT, BUS, COMS, ECON, ENGL, GRC,
   HLTH, ISLA, ITP, KINE, MCRO, MSCI, PHIL, PSY, WGQS. The earlier count was 18; check which one is new
   before scraping.
3. **Quarter to semester mapping from course descriptions:** embed each description and match by k nearest
   neighbours, alongside `src/prereq/graph/official_mapping.py`.
4. **Technical-elective auto-fill** in the planner: a toggle, off by default, that places elective courses in
   the room each term leaves.
