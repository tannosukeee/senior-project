# Limitations

Every claim cites its source: a file and line, a JSON field, or a line of a catalog page saved in
`data/raw/programs/`. Line numbers refer to the commit this file was added in.

## (a) What the planner models

- **Only the degree's requirement groups are scheduled, one option per group.** The plan is the chosen
  option of every unfinished group that is not a note and not an elective list
  (`web/index.html:931-937`, `plannedCourses`). GE courses and the elective lists are not placed in
  terms; a term with no major courses says "No major courses this term: room for GE and electives"
  (`web/index.html:1229`).
- **GE and electives are assumed to fill each term.** Standing grows by `min(cap, 15)` units per term,
  whatever the plan puts in it: `const load = Math.min(cap, UNITS_PER_LEVEL / TERMS_PER_LEVEL)`
  (`web/index.html:1125`), with `UNITS_PER_LEVEL = 30` (`:1091`) and `TERMS_PER_LEVEL = 2` (`:796`);
  the comment at `:1123-1124` gives the reason. The simulation makes the same assumption
  (`src/prereq/analysis/simulate.py:519`).
- **Terms left is a lower bound.** The minimum terms assume every course is offered every term and no
  unit limit (`web/index.html:805`, `:975`). The plan view shows the larger of the chain bound and
  units / cap and the terms lost to offerings (`web/index.html:1201-1210`).
- **The catalog's degree totals are larger than what the planner schedules.** The catalog states
  "Total Units 120" for Computer Science (`data/raw/programs/bs-cs.html:593`), Software Engineering
  (`bs-se.html:569`), Mathematics (`bs-math.html:569`), Statistics (`bs-stat.html:569`) and Physics
  (`bs-phys.html:569`); "Total Units 124-128" for Computer Engineering (`bs-cpe.html:590`); "Total Units
  128" for Electrical Engineering (`bs-ee.html:576`); "Total Units 128-129" for Mechanical Engineering
  (`bs-me.html:580`). Each page also states "43 units required" for GE, part of them "specified in Major
  and/or Support" (`bs-cs.html:615`, `bs-cpe.html:615`, `bs-ee.html:589`, `bs-me.html:599`,
  `bs-math.html:572`, `bs-phys.html:572`, `bs-se.html:572`, `bs-stat.html:572`).
- **The planner schedules about half to three quarters of those units.** For a freshman with no courses
  starting Fall 2027 with a 16-unit cap and no summers, the plan holds:

  | Major | Units scheduled | Catalog total | Share |
  |---|---|---|---|
  | Computer Science | 78 | 120 | 65.0% |
  | Software Engineering | 81 | 120 | 67.5% |
  | Computer Engineering | 83 | 124-128 | 64.8-66.9% |
  | Electrical Engineering | 93 | 128 | 72.7% |
  | Mechanical Engineering | 90 | 128-129 | 69.8-70.3% |
  | Mathematics | 64 | 120 | 53.3% |
  | Statistics | 63 | 120 | 52.5% |
  | Physics | 68 | 120 | 56.7% |

  Source: `data/processed/planner_units.json` (`majors.<major>.units_scheduled`, `catalog_total`,
  `share`), written by `scripts/planner_units.mjs`, which runs the planner's own `buildPlan` from
  `web/index.html` and reads each total from the catalog line above. The rest of each degree is GE and
  electives, which the plan does not place.

## (b) Where the planner and the analyses differ, and rules they share

- **Catalog order is the final tie-break.** An option is chosen by fewest extra prerequisite units, then
  fewest terms, then the first listed (`web/index.html:922-928`, `src/prereq/analysis/choice.py:9-10`,
  `:64-66`).
- **"Fewest terms" ignores the season a course is offered.** Terms are counted as if every course were
  offered every term (`web/index.html:805`). In STAT-g13 "List A" every option costs 0 extra units, so
  the first listed option one term away wins: STAT 4740, which is offered in fall only
  (`data/processed/graph.json`, node STAT 4740, `term`). After the fixes 615 of 1000 simulated
  Statistics students take STAT 4740, before them 88 (`data/processed/options_taken.json` and
  `data/processed/before-fixes/options_taken.json`, `results.STAT.groups.STAT-g13.counts`), and the
  plan of a student who passes everything went from 4 to 5 semesters
  (`simulation.json`, `results.STAT.deterministic_terms`, before and after).
- **Elective lists: 9 groups differ until the web reads the flag.** The analyses read the `elective`
  flag written by `mark_electives` (`src/prereq/graph/requirements.py:39`, rule at `:54`); the web
  planner matches two labels (`web/index.html:778`) until after the Dec 7 user test
  (`src/prereq/graph/requirements.py`, `mark_electives` docstring). The web planner therefore plans 9
  groups the analyses leave out: SE-g13, EE-g31, EE-g32, EE-g33, MATH-g17, MATH-g18, MATH-g19,
  STAT-g14, PHYS-g14 (`tests/test_requirements.py:45`).
- **SE-g13 is borderline.** "Software Engineering Electives — Select from the following: 3-4"
  (`data/raw/programs/bs-se.html:569`) asks for one course, but the label says "elective" and it has 14
  options (`data/processed/programs.json`, `SE-g13`: `units [3, 4]`, `elective: true`), so the rule
  flags it and the analyses do not plan it.
- **STAT-g13 needs three courses but is planned as one.** "Statistics Electives: List A — Select from
  the following: 9" (`data/raw/programs/bs-stat.html:569`); `units [9, 9]`, 10 options
  (`programs.json`, `STAT-g13`). A choice group with equal minimum and maximum units counts as done
  when one option is done (`web/index.html:733-735`), and the plan takes one option
  (`web/index.html:935`); the analyses do the same through `choose_option`
  (`src/prereq/analysis/choice.py:64-66`).
- **Bridge courses are excluded as prerequisites only, and only in the analyses.**
  `transition_only` marks courses titled "Bridge" (`src/prereq/analysis/q2s.py:198-202`); they cannot
  meet another course's prerequisite (`simulate.py:113`, `q2s.py:233`) and are never pulled in as one
  (`simulate.py:211`, `crossmajor.py:52`, `gnn.py:107`). They stay options of requirement groups:
  MATH-g2 "Calculus II" is "MATH 1262 ... or MATH 1263 Bridge Calculus II"
  (`data/raw/programs/bs-math.html:569`), MATH 1263 needs only "Appropriate Math Placement."
  (`graph.json`, node MATH 1263, `prereq_text`), and 902 of 1000 simulated Mathematics students
  complete both MATH 1263 and MATH 1262 (`options_taken.json`, `results.MATH.groups.MATH-g2.counts`;
  882 before the fixes). The web planner has no bridge rule: `web/index.html` contains neither
  "bridge" nor "MATH 1263".

## (c) Known bugs found during the fixes

- **Consent-only prerequisites count as none.** A CONSENT leaf is unusable in the planner
  (`web/index.html:818`) and the analyses (`simulate.py:109`, `q2s.py:229`, `dominance.py:76`), so a
  course whose only prerequisite is consent has none. EE 4465 "Senior Design: Individual Project I"
  has "Consent of instructor." and EE 4466 has "EE 4465." (`graph.json`, `prereq_text`). The EE advice
  for a second-year student therefore says "Take EE 4466 next term" (`data/processed/explain.json`,
  `advice.EE[0].items[6].sentence` and `advice.EE[1].items[3].sentence`).
- **`q2s.json` key order changes between runs; the content does not.** The float dictionary is built
  by iterating over a set of course codes (`src/prereq/analysis/q2s.py:311`, `:324`), and Python's
  iteration order over a set of strings depends on hash randomization
  (https://docs.python.org/3/using/cmdline.html#envvar-PYTHONHASHSEED). Comparing two runs needs a
  parsed comparison, not a byte comparison.

## (d) Simulation and model assumptions

- **The simulator's parameters are assumptions, not fitted to Cal Poly records.** The runs used a base
  pass rate of 0.9, ability spread (sd on the logit scale) 0.5, a cap of 16 units per term, no summer
  terms, 1000 students per major and seed 2026 (`data/processed/simulation.json`, `options`; defaults
  at `simulate.py:63-70`). "there is no grade data, so every course gets BASE_PASS unless
  data/raw/pass_rates.json gives its own rate" and "The rates are an assumption"
  (`simulate.py:11-14`); the repo has only `data/raw/pass_rates.example.json`.
- **Simulated students follow the tool's advice** (lowest float first) and never change major or take
  a term off; offerings follow the catalog's "Term Typically Offered", TBD meaning fall and spring
  (`simulate.py:521-522`).
- **Every model is evaluated on simulated students,** so its numbers describe the simulator, not real
  students (`docs/report/changes-after-fixes.md:5`, generated by `src/prereq/report/changes.py`).

## (e) Evaluation

- **The GNN decision rule: what git shows.** `gnn.py`, with `MIN_GAIN = 0.01` and the verdict,
  attribution and conclusion functions, was first committed in c3418dd, the same commit that wrote the
  first `gnn.json`, and is unchanged since. Git shows that no result was committed before the rule; it
  cannot show whether the rule was written before the first run, as the docstring says
  (`src/prereq/analysis/gnn.py:11`; `docs/report/changes-after-fixes.md:126`).
- **The rule uses AUC only.** Brier score and MAE are reported outside it
  (`docs/report/changes-after-fixes.md:126`; `gnn.json`, `decision_rule`).

## Not included: claims I could not source

1. **User testing in Chrome only, and the pickers differing in Safari and Firefox.** No file in the repo
   records the browser used in testing, and the user test has not happened yet (December 7, per the
   `mark_electives` docstring). What the code does show: the course pickers are `<datalist>` and
   `<select>` elements (`web/index.html:518`, `:527`, `:548-555`), and a script replaces the browser's
   datalist popup with its own list (`web/index.html:473-474`); `color-scheme: light` is set because
   native popups follow it (`web/index.html:30`). How Safari and Firefox draw them needs a test. This
   item will be added from the record of the December 7 user test.
