# Limitations

Every claim cites its source: a file and line, a JSON field, or a line of a catalog page saved in
`data/raw/programs/` or `data/raw/semester-2026/`. Line numbers refer to the commit this file was last
changed in.

## (a) What the planner models

- **Only the degree's requirement groups are scheduled, one option per group.** The plan is the chosen
  option of every unfinished group that is not a note and not an elective list
  (`web/index.html:1060-1068`, `plannedCourses`). GE courses and the elective lists are not placed in
  terms; a term with no major courses says "No major courses this term." (`web/index.html:1421`), and
  every term with units left under the cap says "Room for N more units: GE and electives"
  (`web/index.html:1422`).
- **GE and electives are assumed to fill each term.** Standing grows by `min(cap, 15)` units per term,
  whatever the plan puts in it: `const load = Math.min(cap, UNITS_PER_LEVEL / TERMS_PER_LEVEL)`
  (`web/index.html:1292`), with `UNITS_PER_LEVEL = 30` (`:1257`) and `TERMS_PER_LEVEL = 2` (`:805`);
  the comment at `:1290-1291` gives the reason. The simulation makes the same assumption
  (`src/prereq/analysis/simulate.py:647`).
- **Terms left is a lower bound.** The minimum terms assume every course is offered every term and no
  unit limit (`web/index.html:814`, `:1104`). The plan view shows the larger of the chain bound and
  units / cap and the terms lost to offerings (`web/index.html:1384-1393`).
- **The catalog's degree totals are larger than what the planner schedules.** The catalog states
  "Total Units 120" for Computer Science (`data/raw/programs/bs-cs.html:593`), Software Engineering
  (`bs-se.html:569`), Mathematics (`bs-math.html:569`), Statistics (`bs-stat.html:569`) and Physics
  (`bs-phys.html:569`); "Total Units 124-128" for Computer Engineering (`bs-cpe.html:590`); "Total Units
  128" for Electrical Engineering (`bs-ee.html:576`); "Total Units 128-129" for Mechanical Engineering
  (`bs-me.html:580`). `prereq.graph.programs` reads these into `programs.json` (`<major>.catalog_total`,
  with the page and line), and the plan summary shows the total minus the units scheduled
  (`web/index.html:1398`). Each page also states "43 units required" for GE, part of them "specified in
  Major and/or Support" (`bs-cs.html:615`, `bs-cpe.html:615`, `bs-ee.html:589`, `bs-me.html:599`,
  `bs-math.html:572`, `bs-phys.html:572`, `bs-se.html:572`, `bs-stat.html:572`).
- **The planner schedules about half to three quarters of those units.** For a freshman with no courses
  starting Fall 2027 with a 16-unit cap and no summers, the plan holds:

  | Major | Units scheduled | Catalog total | Share |
  |---|---|---|---|
  | Computer Science | 72 | 120 | 60.0% |
  | Software Engineering | 80 | 120 | 66.7% |
  | Computer Engineering | 83 | 124-128 | 64.8-66.9% |
  | Electrical Engineering | 84 | 128 | 65.6% |
  | Mechanical Engineering | 90 | 128-129 | 69.8-70.3% |
  | Mathematics | 55 | 120 | 45.8% |
  | Statistics | 60 | 120 | 50.0% |
  | Physics | 64 | 120 | 53.3% |

  Source: `data/processed/planner_units.json` (`majors.<major>.units_scheduled`, `catalog_total`,
  `share`), written by `scripts/planner_units.mjs`, which runs the planner's own `buildPlan` from
  `web/index.html` and takes each total from `programs.json` `catalog_total`. The rest of each degree is
  GE and electives, which the plan does not place.

## (b) Rules the planner and the analyses share

- **Fixed: the option rule counts offerings and standing.** "Fewest terms" used to count prerequisite
  steps as if every course were offered every term. The rule now compares the term in which each option
  would finish from the student's start term: prerequisites finished a term earlier, the class standing
  reached, and a term in which the course is offered, TBD counting as fall and spring
  (`web/index.html:950-982`, `makeFinish`; `src/prereq/analysis/choice.py:120`, `finish_terms`, used by
  the simulation at `simulate.py:165-176` and the CPM of q2s and the cross-major comparison at
  `q2s.py:228-240`). The finish term ignores the unit cap (`choice.py:17-20`), so it is a lower bound.
- **Fixed: the choice is sticky.** The rule is applied again every term (the simulation) or at every
  visit (the planner), and with the season-aware finish term its answer changed with the season: in
  step A the planner advised a Statistics freshman to take STAT 4790, while 837 of 1000 simulated
  students ended in STAT 4770 and none in STAT 4790; Computer Science split 589 / 411 between CSC 4160 +
  CSC 4161 and CSC 4460 (`git show 9756fb2:data/processed/options_taken.json`,
  `results.<major>.groups.<group>.counts`). The rule is now (`choice.py:82-94`, `sticky_option`;
  `web/index.html:992-1012`, `ruleOption`):
  1. an option with a course done or in progress wins over options with none (the simulation counts a
     failed course waiting for its retake as in progress; the planner records no courses in progress, so
     only done courses count);
  2. otherwise the option chosen before is kept unless the rule's pick finishes at least one term
     earlier. The simulation keeps it in the student's state (`simulate.py:364`); the planner stores it in
     the plan settings as `me.plan.rule`, next to the student's own picks in `me.plan.choice`, each time
     the page refreshes (`web/index.html:1025-1030`, `settleChoices`; called at `:1672`);
  3. catalog order stays the last tie-break.

  All 1000 simulated Computer Science students now complete CSC 4460 and all 1000 Statistics students
  STAT 4790, the planner's advice (`data/processed/options_taken.json`, `results.CS.groups.CS-g23.counts`,
  `results.STAT.groups.STAT-g13.counts`; `planner_units.json`, `majors.<major>.choices`).
  `tests/test_web_planner.py` replans a Statistics and a Computer Science freshman term by term and checks
  that no choice changes. **Rule 2 still lets a choice alternate** when two options are offered in
  different seasons and the student does not take either as soon as it is ready: each term the option
  offered next finishes a term earlier. PHYS-g15 "Lab Elective" (PHYS 4428 fall, PHYS 3323 and PHYS 4425
  spring) changes 3 or more times for 102 of 1000 simulated Physics students, and MATH-g7 twice for 10
  of 1000 Mathematics students (counted by replaying the cohort; not written to a JSON file).
- **Catalog order is still the final tie-break.** An option is chosen by fewest extra prerequisite
  units, then the earliest finish term, then the first listed (`web/index.html:992-1012`,
  `src/prereq/analysis/choice.py:9-14`, `:76-79`). In CS-g23, CSC 4460 and CSC 4461 tie on both and
  CSC 4460 is listed first (`programs.json`, `CS-g23.options`). Their catalog data are the same
  (prerequisites, units, offerings; `graph.json`), so the sensitivity runs give the same numbers for
  both, and every forced run completed the forced option (`options_taken.json`,
  `senior_project_sensitivity.runs[].counts`).
- **A course counts toward one requirement group only.** "Courses used to satisfy any other Major or
  Support requirement are not allowed to count toward this electives requirement."
  (`data/raw/programs/bs-cs.html:597`, footnote 3 on Technical Electives; the same rule for Software
  Engineering in `bs-se.html:569`). We apply it to every group: groups are visited in catalog order, each
  claims the courses it counts (its finished options, or the option planned for it), and a later group
  can use only options with no claimed course (`web/index.html:1032-1057`, `usableOptions`, used by
  `groupDone` and `ruleOption`; `choice.py:96`, `claim_options`, used by the simulation at
  `simulate.py:226`). Planned groups share no course (`tests/test_requirements.py:61`), so the rule
  decides which courses count toward the elective lists, not which option a planned group takes; the CPM
  analyses (q2s, cross-major) therefore do not apply it. For a Statistics student STAT 3800 counts toward
  STAT-g8 and is no longer an option of the elective list STAT-g14 (`tests/test_web_planner.py`).
- **Fixed: the web planner reads the elective flag.** `isElective` is now `Boolean(g.elective)`
  (`web/index.html:787`), the flag `mark_electives` writes (`src/prereq/graph/requirements.py:39`, rule
  at `:52`) and every analysis reads; `tests/test_requirements.py:49` checks it. The 9 multi-course
  elective lists the planner used to plan (SE-g13, EE-g31, EE-g32, EE-g33, MATH-g17, MATH-g18, MATH-g19,
  STAT-g14, PHYS-g14) are left to the student, as in the analyses.
- **Two-course capstones are kept in consecutive terms: our assumption, not a catalog rule.** When the
  plan takes CSC 4160/4161, CSC 4260/4261, CPE 4460/4461, ENGR 4460/4461, ENGR 4463/4464, EE 4461/4462,
  ME 4460/4461, MATH 4461/4462 or PHYS 4461/4462, the first course waits until the latest term it is
  offered before the second, if the plan still ends as early and the second course does not move
  (`choice.py:113-115`, `CAPSTONE_PAIRS`; `web/index.html:1202-1235`, `buildPlan`; `simulate.py:286`,
  `hold_back`). The catalog suggests this but does not require it: Software Engineering "culminates in a
  year-long capstone sequence" (`data/raw/programs/bs-se.html:562`); ME 4460 is the "First semester of a
  two-semester team project" and ME 4461 the "Completion of a two-semester team design project."
  (`data/raw/semester-2026/me.html:1197`, `:1204`); CPE 4461 is the "Second of two courses taken
  sequentially" (`data/raw/semester-2026/cpe.html:798`). No catalog page says "consecutive" for a
  capstone, and the flowcharts "do not represent a required course sequence" (`bs-cs.html:620`). In
  the simulation the check assumes the student passes, so a failed first course can cost a year. The
  about page's what-if data label these moves "pair" (`scripts/export_about_whatif.mjs`, `classify`).
- **SE-g13 is borderline.** "Software Engineering Electives — Select from the following: 3-4"
  (`data/raw/programs/bs-se.html:569`) asks for one course, but the label says "elective" and it has 14
  options (`data/processed/programs.json`, `SE-g13`: `units [3, 4]`, `elective: true`), so the rule
  flags it and neither the planner nor the analyses plan it.
- **STAT-g13 needs three courses but is planned as one.** "Statistics Electives: List A — Select from
  the following: 9" (`data/raw/programs/bs-stat.html:569`); `units [9, 9]`, 10 options
  (`programs.json`, `STAT-g13`). A choice group with equal minimum and maximum units counts as done
  when one option is done (`web/index.html:740-742`), and the plan takes one option
  (`web/index.html:1064`); the analyses do the same through `sticky_option`
  (`src/prereq/analysis/choice.py:82-94`).
- **Bridge courses are excluded as prerequisites only, and only in the analyses.**
  `transition_only` marks courses titled "Bridge" (`src/prereq/analysis/q2s.py:199-203`); they cannot
  meet another course's prerequisite (`simulate.py:115`, `q2s.py:250`) and are never pulled in as one
  (`simulate.py:281`, `crossmajor.py:52`, `gnn.py:107`). They stay options of requirement groups:
  MATH-g2 "Calculus II" is "MATH 1262 ... or MATH 1263 Bridge Calculus II"
  (`data/raw/programs/bs-math.html:569`), MATH 1263 needs only "Appropriate Math Placement."
  (`graph.json`, node MATH 1263, `prereq_text`), and 921 of 1000 simulated Mathematics students
  complete both MATH 1263 and MATH 1262 (`options_taken.json`, `results.MATH.groups.MATH-g2.counts`;
  882 before the fixes). The web planner has no bridge rule: `web/index.html` contains neither "bridge"
  nor "MATH 1263".

## (c) Known bugs

- **Consent-only prerequisites count as none.** A CONSENT leaf is unusable in the planner
  (`web/index.html:827`) and the analyses (`simulate.py:111`, `q2s.py:246`, `dominance.py:76`), so a
  course whose only prerequisite is consent has none. EE 4465 "Senior Design: Individual Project I"
  has "Consent of instructor." and EE 4466 has "EE 4465." (`graph.json`, `prereq_text`). EE 4466
  finishes before EE 4464, which needs EE 4461 and EE 4463, so EE-g15 takes EE 4466 and pulls in EE 4465,
  which then counts for EE-g14: all 1000 simulated Electrical Engineering students complete EE 4465 and
  EE 4466 (`options_taken.json`, `results.EE.groups.EE-g14.counts`, `EE-g15.counts`). Of the 53
  4000-level catalog courses whose only prerequisite is consent, EE 4465 is the only one in a planned
  group.
- **`q2s.json` key order changes between runs; the content does not.** The float dictionary is built
  by iterating over a set of course codes (`src/prereq/analysis/q2s.py:329`, `:342`), and Python's
  iteration order over a set of strings depends on hash randomization
  (https://docs.python.org/3/using/cmdline.html#envvar-PYTHONHASHSEED). Comparing two runs needs a
  parsed comparison, not a byte comparison.

## (d) Simulation and model assumptions

- **The simulator's parameters are assumptions, not fitted to Cal Poly records.** The runs used a base
  pass rate of 0.9, ability spread (sd on the logit scale) 0.5, a cap of 16 units per term, no summer
  terms, 1000 students per major and seed 2026 (`data/processed/simulation.json`, `options`; defaults
  at `simulate.py:64-71`). "there is no grade data, so every course gets BASE_PASS unless
  data/raw/pass_rates.json gives its own rate" and "The rates are an assumption"
  (`simulate.py:11-14`); the repo has only `data/raw/pass_rates.example.json`.
- **Simulated students follow the tool's advice** (lowest float first), take options by the planner's
  rule and keep capstone pairs together, and never change major or take a term off; offerings follow
  the catalog's "Term Typically Offered", TBD meaning fall and spring (`simulate.py:649-658`).
- **Every model is evaluated on simulated students,** so its numbers describe the simulator, not real
  students (`docs/report/changes-after-fixes.md:5`, generated by
  `src/prereq/report/changes.py`).

## (e) Evaluation

- **The GNN decision rule: what git shows.** `gnn.py`, with `MIN_GAIN = 0.01` and the verdict,
  attribution and conclusion functions, was first committed in c3418dd, the same commit that wrote the
  first `gnn.json`, and is unchanged since. Git shows that no result was committed before the rule; it
  cannot show whether the rule was written before the first run, as the docstring says
  (`src/prereq/analysis/gnn.py:11`; `docs/report/changes-after-fixes.md:128`).
- **The rule uses AUC only.** Brier score and MAE are reported outside it
  (`docs/report/changes-after-fixes.md:128`; `gnn.json`, `decision_rule`).

## Not included: claims I could not source

1. **User testing in Chrome only, and the pickers differing in Safari and Firefox.** No file in the repo
   records the browser used in testing. What the code does show: the course pickers are `<datalist>`
   and `<select>` elements (`web/index.html:519`, `:528`, `:549-556`), and a script replaces the
   browser's datalist popup with its own list (`web/index.html:474-475`); `color-scheme: light` is set
   because native popups follow it (`web/index.html:30`). How Safari and Firefox draw them needs a test.
   This item will be added from the record of the December 7 user test.
