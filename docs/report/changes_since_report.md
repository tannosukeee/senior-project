# Changes since the report

The reports were sent from tag `report-2026-12-18` (commit 0cfc48c). This file lists every number that now differs
from that tag, with its value then, its value now and the fix that changed it. A number not listed here is unchanged.

## Fixes

- **Fix 0, simulator hash.** `data/processed/options_taken.json` recorded `simulator_sha256` 451c99539775, which
  matches no committed `simulate.py`. It was regenerated with the current simulator (a20ef7dd03fc). Every count in the
  file reproduced byte for byte; only the hash changed. A test (`tests/test_simulate.py`) now fails when the stored
  hash differs from the current `simulate.py`, so the counts cannot silently go stale again.
- **Fix a, amounts kept.** A "Select from the following: N" row whose courses follow in sub-rows or sub-lists lost
  its N: the parser started a new group at the next row. The parser now keeps N in an `amount` on the groups it
  covers, with their ids (`data/processed/programs.json`, `programs_extra.json`), and keeps a "Select" row it reads
  no course for in `free_text` with its units. Group ids, kinds, units, options and elective flags are unchanged
  for every program and concentration (`tests/test_amounts.py`), so no plan and no analysis number changes:
  simulation, options taken, critical courses, cross-major, quarter to semester, prediction, flowchart check, sparse
  terms, planner cases and planner units are byte-identical. What changes is the program health labels, two group
  labels (STAT-g14 "Statistics Electives:" is now "List B", PHYS-g14 "Major Courses" is now "Technical
  Electives"), and a new "tracks" check for an amount over several lists with a rule on which lists, so that
  layouts whose rule is not modelled stay "Needs work" (`docs/report/limitations.md`, "Tracks").

- **Fix c, EE concentrations.** `programs.json` now reads EE's two concentrations, Electronics, Controls, and
  Communications and Power (`data/raw/programs/bs-ee.html:583`, `:586`), as it reads those of CS, CPE and ME, and
  `elective_fill.json` has their footnote rules (EE-r6 to EE-r11: 15 units with at least 11 from EE Technical
  Electives; 12 units with at least 8; at most 4 from Lower-Division Electives). The planner offers the two in its
  Concentration control. Every analysis reads the General Curriculum, so no analysis number changes. Planner
  configurations go from 23 to 25. The two EE concentration flowcharts are still not compared with a plan (their
  transcriptions are marked as not mapping), so the flowchart check is unchanged. Outside the report (added after
  the tag): the Polyratings electives cover 25 groups instead of 21 (the four EE concentration lists,
  `docs/analysis/polyratings.md`), and the "Electives like your courses" evaluation is unchanged (EE's two
  concentrations list only General Curriculum courses, so they add no test instance).

- **Fix b, STAT List A needs three courses.** "Statistics Electives: List A — Select from the following: 9"
  (`data/raw/programs/bs-stat.html:569`) of 3-unit courses was planned as one course. `programs.json` now gives
  STAT-g13 `count: 3` (the parser's `mark_counts`; no other group of our 8 majors qualifies), and the planner and
  every analysis plan three distinct List A courses, chosen as one set by the same rule in Python
  (`choice.sticky_set`) and JavaScript (`ruleSet`, `settleChoices`): started options first, then the option rule's
  keys; the stored set is kept unless the whole degree with the new set finishes at least a term earlier (unit cap
  included). A Statistics freshman's plan is now STAT 4740 + STAT 4750 + STAT 4790 for List A, 5 terms instead of
  4. 926 of 1000 simulated Statistics students complete that set; 74 changed it once, each after a failed course.
  Only Statistics numbers change, and pooled numbers that average over the 8 majors: every other major's own rows
  are byte-identical. The quarter-to-semester analysis and the dominance analysis (STAT essential courses: 17)
  are unchanged; the dominance check of the new 3-of-10 node against brute force finds no mismatch.

- **Fix d, units on a section header.** Biochemistry and Chemistry put the units of "Concentration or Advanced
  Elective Courses" on the section header row (17 and 13-16; `data/raw/programs-all/biochemistry-bs.html:578`,
  `chemistry-bs.html:579`), and the parser dropped them. It now keeps them as the `amount` of the section's
  groups (Advanced Electives, biochemistry-bs-g17 and chemistry-bs-g21), as fix a keeps a "Select" row's amount;
  ids, kinds, units, options and elective flags are unchanged. No other catalog page has units on a header, none
  of our 8 majors' pages included, so `programs.json` and every analysis output are byte-identical: simulation,
  options taken, cross-major, quarter to semester, dominance, prediction, explain, GNN, flowchart check, sparse
  terms, elective suggestions, Polyratings, planner cases and planner units. What changes is the two majors'
  planner files (`web/programs/biochemistry-bs.js`, `chemistry-bs.js`: the amount and the banner check),
  `programs_extra.json` and the program health. Neither major passes: each moves from "units short" to "unit
  ranges" (Chemistry also keeps its "tracks" check), so the pass and needs-work counts are unchanged. (I had
  expected both to pass; that was wrong, because the catalog's 120 is inside their unit ranges, not at the
  low end.)

## Numbers that differ

Program health (`data/processed/program_health.json`, `docs/analysis/program_health.md`):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| New majors that pass | 19 | 20 | a | Landscape Architecture: its "Select from the following: 9" over three lists is read |
| New majors that need work | 40 | 39 | a | the same |
| Concentrations that pass (of 125) | 84 | 92 | a | 8 concentrations whose lists are all listed: EE Electronics, Controls, and Communications; EE Power; Experience and Event Management Sport and Recreation Management, Tourism, Hospitality, and Destination Management; Industrial Technology and Packaging Industrial Technology, Packaging; Journalism News; Liberal Studies English |
| Concentrations that need work | 41 | 33 | a | the same |
| Our 8 majors with a failed check | 8 | 7 | a | EE: its 15 units over three lists are read; no check fails |
| New majors failing "free text" | 25 | 24 | a | Landscape Architecture passes (−1); Chemistry's only free-text row, "two different subdisciplines", is now a "tracks" check (−1); Dairy Science's lost amount is read and its sub-row, which names courses in words, is free text (+1) |
| New majors failing "lost amount" | 2 | 0 | a | Architecture and Dairy Science: the amount is read |
| New majors failing "tracks" | — | 3 | a | new check: Agricultural Science (emphasis area), Chemistry (two subdisciplines), Communication Studies (focus areas) |
| New majors failing "unit ranges" | 23 | 25 | d | Biochemistry (118-122 read against 120) and Chemistry (115-125): the units on their section header are read, and what is left is the low ends of unit ranges |
| New majors failing "units short" | 2 | 0 | d | the same two: 19 and 18 units were on a section header the parser dropped |
| Biochemistry units read (degree requirements) | 101 of 120 | 118 of 120 | d | "Concentration or Advanced Elective Courses 17" is read as the amount of Advanced Electives |
| Chemistry units read (degree requirements) | 102 of 120 | 115 of 120 | d | the same header, 13-16 |
| Concentrations failing "free text" | 32 | 23 | a | the 8 that pass, and Business Administration and Economics Financial Management, which move to "tracks"; CPE Computer Systems moves from "units short" to "free text" |
| Concentrations failing "lost amount" | 4 | 0 | a | Biological Sciences Ecology, Evolution, Biodiversity, and Conservation; the three Plant Sciences concentrations |
| Concentrations failing "tracks" | — | 2 | a | the two Financial Management concentrations ("Select one track from the following") |
| Concentrations failing "unit ranges" | 10 | 10 | — | unchanged |
| Concentrations failing "units short" | 1 | 0 | a | CPE Computer Systems: its 3-unit "Select any BIO, ... course" is read as free text with its units |
| MATH unit range read (degree requirements) | 114-124 | 114-126 | a | the tracks' 21-23 is now counted as an amount, its upper end included; before, only its 21 was counted |
| Architecture unit range read (degree requirements) | 149-150 | 149-151 | a | the same: "Select from the following: 2" (10-11) now counts its upper end |

Health check texts that changed for our 8 majors (planner banner, `web/programs_index.js`): PHYS "19 units of
Technical Electives not read" is now "“Select any 3000-4000 level ASTR, CSC, DATA, GEOL, MATH, PHYS, or STAT courses
2, 3” (part of 19 units) in Technical Electives is free text"; CPE "14 units of Technical Electives not read" and "3
of the 28 units in the General Curriculum are in no requirement read" are now the two free-text rows with their 14
and 3 units; ME and STAT lose their lost-amount check; MATH's track row is a "tracks" check.

Fix b, simulation (`data/processed/simulation.json`, `docs/analysis/simulation.md`; Statistics, 1000 students):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| Deterministic plan (everyone passes), terms | 4 | 5 | b | List A planned as three courses; STAT 4740 is offered in fall only and waits on STAT 3530 |
| Mean terms to degree | 5.53 | 5.98 | b | the same |
| On time (8 semesters or fewer) | 97.8% | 96.2% | b | the same |
| Within 10 semesters | 99.4% | 99.3% | b | the same |
| Distribution, 4 / 5 / 6 / 7 / 8 terms | 193 / 338 / 351 / 36 / 60 | 0 / 410 / 371 / 120 / 61 | b | no plan of 4 terms any more |
| Distribution, 9 / 10 / 11 / 12 / 14 terms | 5 / 11 / 1 / 4 / 1 | 14 / 17 / 3 / 3 / 1 | b | the same |
| Critical courses | CSC 1001, MATH 1264, STAT 2610, STAT 4610, STAT 4620 | adds MATH 1151, STAT 3530 | b | the List A chain (STAT 3530 before STAT 4740) is on the longest path |
| Costliest failures (top 3) | STAT 4620 +1.93, STAT 4610 +1.89, STAT 2610 +1.44 | STAT 4770 +1.89 (n=13), STAT 4740 +1.59, STAT 4620 +1.41 | b | List A courses are planned now; a failed STAT 4740 waits a year (fall only) |
| Students who changed a choice (STAT-g13) | 0 | 74 (at most once each) | b | each after a failed course (`tests/test_simulate.py`) |
| Feature AUC at semester 3: remaining float | 0.597 | 0.677 | b | see below |
| Feature AUC at semester 3: critical done fraction | 0.580 | 0.674 | b | see below |
| Feature AUC at semester 3: dominator depth | 0.518 | 0.528 | b | see below |
| Feature AUC at semester 3: blocked downstream | 0.634 | 0.626 | b | see below |
| Majors where remaining float has the highest AUC at semester 3 | 7 of 8 | 8 of 8 | b | Statistics joins |
| Majors where remaining float's AUC is higher at semester 7 than at 3 | 5 of 8 | 4 of 8 | b | Statistics leaves (0.677 at 3, 0.676 at 7) |

Feature AUCs by semester for Statistics (2 to 7) also change: remaining float 0.469, 0.597, 0.772, 0.771, 0.776,
0.650 then; 0.583, 0.677, 0.652, 0.740, 0.715, 0.676 now.

**Why remaining float's AUC rose (0.597, then 0.756 in the prototype, now 0.677).** At the tag the Statistics plan
counted one List A course: 4 terms with four terms of slack, 2.2% of students late, and a failure rarely moved the
end of the degree, so a student's float at semester 3 said little about lateness. With three List A courses the
plan is 5 terms and the List A chain (STAT 3530, then STAT 4740, fall only) is critical: a failure on it costs
float and, often, a year, so float at semester 3 separates late from on-time students better (3.8% late at
semester 3). The prototype's 0.756 came from a different rule: three copies of the group, each with its own
single-option choice, and the copies' choices changed for every student (STAT-g13-3 for all 1000), so its
schedules differ from those of the set rule. The approved fix replaces it, and the number from the approved run is
0.677. With the set switched on the option finish instead of the degree finish (a first run of fix b, rejected:
699 students changed their set, most with no failure), it was 0.735.

Fix b, options taken (`data/processed/options_taken.json`, STAT-g13): then STAT 4790 for 1000 students; now
STAT 4740 + STAT 4750 + STAT 4790 for 926, STAT 4750 + STAT 4770 + STAT 4790 for 70, STAT 4760 + STAT 4780 +
STAT 4790 for 3, STAT 4770 + STAT 4790 + STAT 5710 for 1.

Fix b, cross-major comparison (`data/processed/crossmajor.json`, `docs/analysis/crossmajor.md`, Statistics):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| Plan courses | 19 | 21 | b | List A is three courses |
| Prerequisite closure courses | 19 | 21 | b | the same |
| Critical courses | 5 | 7 | b | MATH 1151 and STAT 3530 |
| Component: critical share | 0.263 | 0.333 | b | 7 of 21 |
| Component: essential share | 0.895 | 0.810 | b | 17 essential courses of 21 (17 of 19 then) |
| Component: single points of failure | 0.053 | 0.048 | b | 1 of 21 |
| Constraint index | 0.428 | 0.423 | b | the components above; Statistics stays 7th of 8 |

Fix b, prediction at semester 3 (`data/processed/predict.json`, `docs/analysis/predict.md`):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| Late, all majors | 49.3% | 49.5% | b | Statistics |
| Late, Statistics (range "from 2% to 94%") | 2.2% | 3.8% | b | the same; range now from 4% |
| Pooled AUC: major only / tabular without major / with major | 0.903 / 0.739 / 0.937 | 0.900 / 0.737 / 0.934 | b | the same |
| Linear AUC: units only / GPA only / tabular / tabular + structure | 0.778 / 0.777 / 0.809 / 0.804 | 0.779 / 0.777 / 0.803 / 0.801 | b | means over 40 major-folds; only Statistics' 5 folds changed |
| Linear, structure's AUC change (folds better) | −0.005 (13/40) | −0.003 (14/40) | b | the same |
| Linear, structure's MAE change (folds better) | −0.003 (19/40) | −0.001 (16/40) | b | the same |
| Boosted trees AUC: units only / GPA only / tabular / tabular + structure | 0.760 / 0.714 / 0.754 / 0.753 | 0.780 / 0.724 / 0.767 / 0.766 | b | the same |
| Boosted trees, structure's AUC change (folds better) | −0.001 (13/40) | −0.001 (13/40) | — | unchanged |
| Boosted trees, structure's MAE change (folds better) | −0.000 (19/40) | +0.003 (15/40) | b | the same |
| Statistics row: late, AUC tabular, AUC + structure, MAE tabular, MAE + structure | 2%, 0.798, 0.765, 0.790, 0.774 | 4%, 0.755, 0.742, 0.778, 0.778 | b | Statistics' students |

The other figures of the two model tables (MAE, R², Brier) and the feature ablation rows change in the same way,
for the same reason; every other major's row is byte-identical (`docs/analysis/predict.md`).

Fix b, prediction at semester 5 (`data/processed/predict_s5.json`, `docs/analysis/predict_s5.md`):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| Students in the snapshot | 7807 | 8000 | b | then 193 Statistics students had graduated in 4 terms, before semester 5; now none |
| Late, all majors | 50.5% | 49.5% | b | the same |
| Late, Statistics | 2.7% | 3.8% | b | Statistics' students |
| Pooled AUC: major only / tabular without major / with major | 0.898 / 0.787 / 0.949 | 0.900 / 0.794 / 0.948 | b | the same |
| Statistics row: late, AUC tabular, AUC + structure, MAE tabular, MAE + structure | 2%, 0.660, 0.652, 0.864, 0.847 | 4%, 0.759, 0.749, 0.819, 0.828 | b | the same |

Fix b, explanations and the GNN comparison (`docs/analysis/explain.md`, `docs/analysis/gnn.md`): the permutation
importances are means over the 40 major-folds and change through Statistics' 5 folds (gpa +0.0739 then, +0.0866
now; all structure +0.0081, +0.0151; remaining float +0.0049, +0.0046; `data/processed/explain.json`), and the
Statistics advice examples change with its plan (List A courses appear). GNN comparison
(`data/processed/gnn.json`), AUC: model A (boosted trees, tabular) 0.754 then, 0.767 now; B 0.753, 0.765; C 0.750,
0.763; D (GNN + tabular) 0.805, 0.803; E 0.804, 0.803; F 0.804, 0.801. D − B 0.052 then, 0.038 now (folds better
35/40, 33/40); D − C 0.055, 0.041; F − B 0.050, 0.035; D − E 0.001, 0.000; D − F 0.002, 0.003; MAE D − F −0.027,
−0.026 (39/40 both). The conclusions read the same: the GNN beats the boosted trees, not the linear model, and the
edges add nothing measurable.

Fix b, planner (`data/processed/planner_units.json`, `planner_cases.json`, `planner_cases_electives.json`;
Statistics freshman, Fall 2027, 16 units, no summers):

| Number | Then | Now | Fix | Why |
|---|---|---|---|---|
| Terms | 4 | 5 | b | List A is three courses; Fall 2029: STAT 4740, STAT 4790 |
| Courses | 19 | 21 | b | the same |
| Units scheduled | 60 | 66 | b | the same |
| Units per term | 14, 14, 16, 16 | 14, 14, 16, 16, 6 | b | the same |
| List B (STAT-g14) suggested units, short | 0, 9 | 8, 1 | b | the fifth term has room: CSC 2001, CSC 2001L, ITP 3303, STAT 4810 |
| GE that does not fit (`limitations.md`) | 36 | 34 | b | 2 more units of room in the fifth term |

Fix b, sparse terms (`docs/analysis/empty_terms.md`): web planner plans with the pattern 32 of 96 then, 31 now
(mid-degree 11 to 10; Statistics 2 to 1); interior one-course terms 32 to 31; planner causes chain + season 8 to
7. Simulation: 5942 of 8000 freshmen then, 5884 now (Statistics 218 to 160); causes failure 3750 to 3735, season
1155 to 1153, chain + season 371 to 314, cap 110 to 19; all of it in Statistics, since every other major's
simulated students and plans are byte-identical. Every other count in the file's tables changes only in its Statistics and "all" rows.

Fix b, generated report pages: `docs/report/results.md` and `docs/report/changes-after-fixes.md` are regenerated
from the outputs above (`prereq.report.results`, `prereq.report.changes`); their Statistics numbers and pooled
numbers are those of the tables above.

**Fix b compared with the prototype.** The prototype planned List A as three copies of the group; the approved fix
is one group with a set. The planner numbers are the same (5 terms, 21 courses, 66 units; the List B fill; the
sparse-term counts of the web planner): the planner's set is the courses the three copies chose. The simulation
differs: mean 5.93 (prototype), 5.98 (now); on time 97.3%, 96.2%; within 10 semesters 99.8%, 99.3%; remaining
float AUC 0.756, 0.677; changes of choice: the prototype's copies changed for 110, 63 and 1000 students (up to 4
times for one student), the set now for 74, once each. The copies chose independently and switched as single options; the set is kept unless the degree
finishes earlier. The cross-major plan was 19 courses in the prototype (its CPM chose the same course for each
copy: three copies added no course) and is 21 now; its "required groups" was 20 (the copies) and is 18. The prediction,
explanations and GNN were not rerun in the prototype; their numbers above come from this run.
