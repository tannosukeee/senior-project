# Limitations

Every claim cites its source: a file and line, a JSON field, or a line of a catalog page saved in
`data/raw/programs/` or `data/raw/semester-2026/`. Line numbers refer to the commit this file was last
changed in.

## (a) What the planner models

- **Only the degree's requirement groups are scheduled, one option per group.** The plan is the chosen
  option of every unfinished group that is not a note and not an elective list
  (`web/index.html:1300-1309`, `plannedCourses`). GE courses and the elective lists are not placed in
  terms; a term with no major courses says "No major courses this term." (`web/index.html:2078`), and
  every term with units left under the cap says "Room for N more units: GE and electives"
  (`web/index.html:2080`); with "Auto-fill electives" on and every elective minimum met, it says "GE" only
  (below). A sparse term (no required course, or one, between the plan's first and last non-empty term; a
  last term with one course) gets one muted line instead, from the page's diagnosis (`web/index.html:1498`,
  `sparseTerms`): why the next term's courses (at most two named) could not be in it, or why the last course
  could not be a term earlier, and the room left, e.g. "No required course fits this term: CPE 4460 needs
  senior standing (from Fall 2030) and is offered in Fall only. Room for 16 units of GE or electives."
  (`:2041-2050`). The room is the cap minus the units in the term, not a count of units the student still
  needs.
- **GE and electives are assumed to fill each term.** Standing grows by `min(cap, 15)` units per term,
  whatever the plan puts in it: `const load = Math.min(cap, UNITS_PER_LEVEL / TERMS_PER_LEVEL)`
  (`web/index.html:1671`), with `UNITS_PER_LEVEL = 30` (`:933`) and `TERMS_PER_LEVEL = 2` (`:928`);
  the comment at `:1669-1670` gives the reason. The simulation makes the same assumption
  (`FULL_LOAD = 15`, `src/prereq/analysis/simulate.py:65`; `:538`).
- **Class standing starts from units, then grows per term.** The planner starts a student's standing from
  units: the units of the courses listed as taken plus "Units earned outside the courses you list" (AP, IB,
  transfer, community college; semester units only, a whole number from 0 to 200, saved as `extraUnits` with
  the account), with the selected standing as a floor, capped at senior (`startStanding`, `web/index.html:952`).
  Thresholds: 30 semester units per level, sophomore from 30, junior from 60, senior from 90, from the
  Engineering Student Services page "Navigating the Semester Conversion" (row "Class Standing", Semesters
  column: "0-29 Freshman, 30-59 Sophomore, 60-89 Junior, 90+ Senior"; saved as `data/raw/official/Navigating
  the Semester Conversion - Engineering Student Services - Cal Poly, San Luis Obispo.html`), not from the
  catalog, which states no thresholds; the constant is `UNITS_PER_LEVEL` (`:933`). The line under the
  standing controls says which rule decided: "Planning as: junior (60 units: 16 from listed courses, 44
  other)" or "Planning as: sophomore (your selected standing; listed and other units add up to 16)".
  - *Assumption: planned terms count a full load.* After the start, each fall or spring term still adds
    `min(cap, 15)` units (above), whatever the plan puts in it, not the units actually planned.
  - *Floor.* A student who lists only some courses keeps the level selected: listed and other units count only
    when they reach that level (the sample student lists 16 units as a sophomore and plans as a sophomore with
    0 units toward junior). Units never make a graduate and count nothing toward graduate standing.
  - *Units are approximate.* A listed course counts its semester course's units (`planUnits`), also when it
    was entered by its quarter code, so quarter units are not converted; units of a course listed but failed or
    repeated are not known to the planner.
  - *The simulation is unchanged.* Its students start as freshmen with 0 units and gain 15 per term
    (`simulate.py:476`, `:538`), as do the stored web-planner cases, whose plans are identical with 0 other
    units. So, with no other units, a freshman is a senior from the 7th term. Senior-standing courses
    therefore set where many sparse terms fall: in
  `docs/analysis/empty_terms.md`, standing is the cause of 14 of the 43 interior sparse terms in 96
  web-planner plans (11 empty, 32 with one course; 32 plans have one), the end of 8 of those 32 plans, and
  3648 of the simulation's 10741 interior sparse terms. A student who enters their other units now reaches
  standing as early as those units allow; the analyses above still count no such units. The sparse terms do not lengthen a plan by themselves:
  each plan's last course is held by a constraint (standing, a prerequisite chain or a once-a-year offering),
  and no course of a later term could have gone in a sparse term (same file, "Planner bug or real
  constraint?").
- **Terms left is a lower bound.** The minimum terms assume every course is offered every term and no
  unit limit (`web/index.html:986`, `:1344`). The plan view shows the larger of the chain bound and
  units / cap and the terms lost to offerings (`web/index.html:1983-1993`). Term counts in the planner and
  the simulation count required courses only, so they are lower bounds: with suggested electives (Fall 2027
  freshman, 16 units, no summers), the GE that does not fit in the same terms is 8 units for CS, 12 for CS
  Artificial Intelligence and Machine Learning, 0 for Electrical Engineering, 15 for Mathematics and 34 for
  Statistics (`data/processed/planner_cases_electives.json`: `ge` minus the room left under `cap` in `terms`).
  Statistics' plan is short to begin with because STAT-g14 (List B, 9 units) is an elective list, left to the
  suggestions ("Suggested electives" below); STAT-g13 (List A, 9 units) is planned as three courses since fix b
  (before, one, and the number was 36: `docs/report/changes_since_report.md`).
- **The catalog's degree totals are larger than what the planner schedules.** The catalog states
  "Total Units 120" for Computer Science (`data/raw/programs/bs-cs.html:593`), Software Engineering
  (`bs-se.html:569`), Mathematics (`bs-math.html:569`), Statistics (`bs-stat.html:569`) and Physics
  (`bs-phys.html:569`); "Total Units 124-128" for Computer Engineering (`bs-cpe.html:590`); "Total Units
  128" for Electrical Engineering (`bs-ee.html:576`); "Total Units 128-129" for Mechanical Engineering
  (`bs-me.html:580`). `prereq.graph.programs` reads these into `programs.json` (`<major>.catalog_total`,
  with the page and line), and the plan summary shows the total minus the units scheduled
  (`web/index.html:1994-2007`). Each page also states "43 units required" for GE, part of them "specified in
  Major and/or Support" (`bs-cs.html:615`, `bs-cpe.html:615`, `bs-ee.html:589`, `bs-me.html:599`,
  `bs-math.html:572`, `bs-phys.html:572`, `bs-se.html:572`, `bs-stat.html:572`).
- **The planner schedules only part of those units.** For a freshman with no courses starting Fall 2027
  with a 16-unit cap and no summers, the plan holds:

  | Major | Units scheduled | Catalog total | Share |
  |---|---|---|---|
  | Computer Science | 72 | 120 | 60.0% |
  | Software Engineering | 80 | 120 | 66.7% |
  | Computer Engineering | 83 | 124-128 | 64.8-66.9% |
  | Electrical Engineering | 83 | 128 | 64.8% |
  | Mechanical Engineering | 90 | 128-129 | 69.8-70.3% |
  | Mathematics | 57 | 120 | 47.5% |
  | Statistics | 60 | 120 | 50.0% |
  | Physics | 64 | 120 | 53.3% |

  Source: `data/processed/planner_units.json` (`majors.<major>.units_scheduled`, `catalog_total`,
  `share`), written by `scripts/planner_units.mjs`, which runs the planner's own `buildPlan` from
  `web/index.html` and takes each total from `programs.json` `catalog_total`. The rest of each degree is
  GE and electives, which the plan does not place.
- **The planner has no AP input, so it never suggests MATH 1263.** MATH 1263 "Bridge Calculus II" is
  "Intended for students with a 4 or a 5 on the AP Calculus BC exam." and needs only "Appropriate Math
  Placement." (`data/raw/semester-2026/Mathematics Catalog 2026-2028.html:744-749`). It is an option of
  MATH-g2 "Calculus II" ("MATH 1262 ... or MATH 1263 Bridge Calculus II", `data/raw/programs/bs-math.html:569`;
  `programs.json`, `MATH-g2.options`). The planner asks for the courses taken, the catalog and the class
  standing, but not for exam scores (the setup steps in `web/index.html`, `renderWizard`), and a bridge
  course is never an option for a student who has not taken it (section (b), bridge courses), so the plan
  takes MATH 1262 even for a student with a 4 or 5 on AP Calculus BC. Such a student can add MATH 1263 as
  taken, and the planner then gives credit for it.
- **Concentrations are in the planner only; the analyses and this report keep the General Curriculum.**
  The catalog lists "General Curriculum in Computer Science or Concentration"
  (`data/raw/programs/bs-cs.html:593`; the same row for Computer Engineering, `bs-cpe.html:590`, and
  Mechanical Engineering, `bs-me.html:580`): a concentration replaces the General Curriculum table, it does
  not add to it. `prereq.graph.programs` reads the concentration tables that follow the General
  Curriculum (`src/prereq/graph/programs.py:68`, `concentration_tables`; `:102`, `read_concentrations`):
  5 for Computer Science (`bs-cs.html:600-612`), 6 for Computer Engineering (`bs-cpe.html:597-612`), 4
  for Mechanical Engineering (`bs-me.html:587-596`) and 2 for Electrical Engineering (`bs-ee.html:582-583`,
  `:585-586`), into `programs.json` `<major>.concentrations`, each with
  its table's page and line in `source`. The planner's "Concentration" control (`web/index.html:561-563`,
  filled at `:2441-2444`) defaults to "General Curriculum"; a concentration's groups replace the General
  Curriculum groups at the end of the list (`web/index.html:600-631`), and its dominance results are
  computed on that list (`src/prereq/web/export_programs.py:25`, `with_concentration`). A concentration
  group with the same options as a General Curriculum group (the CPE senior project, ME 3317, ME 4417,
  ME 4460, ME 4461, EE Electronics, Controls, and Communications' Lower-Division Electives, EE-g33) keeps that
  group's id, so it appears once and a choice made in it carries over
  (`tests/test_concentrations.py`). Every analysis reads `programs.json` `<major>.groups`, which still holds
  the core and the General Curriculum only, so no number in the analyses or the report changes: rerun from
  the new `programs.json`, `simulation.json`, `options_taken.json`, `crossmajor.json`, `dominance.json`
  and `q2s.json` (compared parsed, see (c)) are identical to the committed files, as are
  `planner_units.json`, `web/about_whatif.js` and the first 10 cases of `planner_cases.json`. The two
  Electrical Engineering concentrations are read since fix c (`src/prereq/graph/programs.py:41`,
  `CONCENTRATION_MAJORS`; `docs/report/changes_since_report.md`), with the same result: no analysis number
  changes. Their auto-fill rows come from their footnotes: 15 units for Electronics, Controls, and
  Communications with at least 11 from its EE Technical Electives, 12 for Power with at least 8, and at most 4
  from Lower-Division Electives in both (`src/prereq/graph/elective_fill.py`, rows EE-r6 to EE-r11).
- **A concentration's free course is not scheduled.** CPE Embedded Systems asks for "MATH 1151 & MATH
  2343" or "MATH 2341" with "& Select any BIO, BOT, MCRO, MSCI, CHEM, MATH, ASTR, GEOL, PHYS, or STAT
  course", and Computer Hardware Engineering for "MATH 2341" with "& Select any MATH course"
  (`data/raw/programs/bs-cpe.html:606`, `:600`). The extra course has no code; it is kept in the group's
  `plus` field (`src/prereq/graph/requirements.py:171`), shown in the requirement's name
  (`web/index.html:872`, `plusOf`) and under the plan when the plan takes that option (`:2099-2102`), but not
  placed in a term. The option rule does not count it (it counts only extra prerequisite units).
- **Fixed: an either/or prerequisite takes the cheapest branch, with the option rule's keys.** When
  no branch of an either/or prerequisite is on the plan or done, the plan now takes the branch with the
  fewest extra units (the units of the branch's own courses and the prerequisites they pull in that are
  not on the plan or done), then the earliest finish (the term from which the branch is met: offerings
  and standing), then catalog order, the keys of the option rule. A branch already on the plan or done
  still wins, the quickest of them. One definition in the analyses (`src/prereq/analysis/choice.py:364`,
  `pick_branch`; `:96`, `branch_units`; `:59`, `pulled_courses`, which `extra_units` now uses too; the
  finish key is `finish.ready` of `finish_terms`, `:322-332`), used by the simulation (`simulate.py:232`,
  `State.used`) and the CPM of q2s and the cross-major comparison (`q2s.py:346`, `CPM.used`), and one in
  the planner (`web/index.html:1024`, `usedCourses`; `:1099`, `pulledCourses`; `:1116`, `branchUnits`;
  `:1189`, `readyTerm`). Before, it was the quickest branch: for a CS Artificial Intelligence and Machine
  Learning freshman, MATH 2621 needs "One of the following: MATH 241, DATA/MATH 1265, or MATH 2263"
  (`graph.json`, node MATH 2621, `prereq_text`); none was on the plan, so the planner pulled in MATH 1264
  and MATH 1265 (8 units) although MATH 2263 (3 units, after the planned MATH 1262) would do. Now it takes
  MATH 2263: the plan has 86 units instead of 91 in the same 7 terms (`planner_cases.json`, case "CS AI &
  ML freshman, F 2027", `outside` `["MATH 2263"]`, `units`). Tests: `tests/test_choice.py` (the rule and
  `branch_units`) and `tests/test_web_planner.py` (`test_either_or_branch_rule_matches_the_simulation`:
  for a freshman in every major and concentration, the planner and the simulation take the same courses
  from every scheduled course's prerequisite tree). No analysis number changes: after a full rerun,
  `simulation.json`, `options_taken.json` (except `simulator_sha256`), `crossmajor.json`, `dominance.json`,
  `q2s.json` (compared parsed), `predict.json`, `predict_s5.json`, `explain.json` and the scores in
  `gnn.json` are as before (only the measured fit times differ); in the General Curriculum, wherever no
  branch is on the plan, the quickest branch was already the cheapest.

- **Fixed: every requirement course has catalog data (19 subjects scraped in December 2026).** Courses in
  19 subjects (AERO, ART, BIO, BMED, BOT, BUS, COMS, ECON, ENGL, GRC, HLTH, ISLA, ITP, KINE, MCRO, MSCI, PHIL,
  PSY, WGQS) were in the 8 majors' requirement groups with no catalog node: no prerequisites, no offering
  and no units, so the planner flagged them "no prereq data" and they counted as available at once. Their
  catalog pages are now in `data/raw/semester-2026/<subject>.html` (`MANIFEST.json`: URL, date, HTTP status),
  read by the same pipeline; `tests/test_new_subjects.py` checks that every course in a requirement group,
  concentrations included, is a catalog course or a retired code. The planned courses among them are BIO 1111,
  1112, 1150, 1151, 2213, 2215, 2217, BOT 1121, COMS 2217, COMS 4404, MCRO 2221, PHIL 3323, PSY 2201, PSY 3350,
  WGQS 3350 and WGQS 3351. What changed for them: WGQS 3350 and 3351 need junior standing
  (`data/raw/semester-2026/wgqs.html:790`) and WGQS 3351 is offered in spring only; COMS 4404 needs junior
  standing; MCRO 2221 needs a CHEM course; PSY 3350 needs PSY 2201; units and offerings come from the
  catalog (BIO 1112 is 1 unit, `bio.html:660-662`). The planner and the simulation give the same finish term for
  each (`tests/test_web_planner.py`, `test_new_subject_courses_finish_in_the_same_term_in_the_planner_and_the_simulation`).
  No planner choice changed and no plan changed length or units (`planner_cases.json`, `planner_units.json`);
  courses moved between terms. Mathematics, Statistics and Physics results are identical
  (`simulation.json`, `options_taken.json`, `crossmajor.json`, `planner_cases.json`); the simulation
  numbers of CS, SE, CPE, EE and ME moved by at most 0.03 terms (mean) and 0.003 (on time): the new
  prerequisites and units, and the order in which a simulated student takes courses of equal float, which
  counts the catalog courses that list a course as a prerequisite (`src/prereq/analysis/simulate.py:453-454`),
  now nonzero for BIO 1111 and BIO 2213.
- **GE-area prerequisites count as met.** "Completion of GE Area 2" and the like become a GE leaf
  (`src/prereq/parse/tree.py:93`), which the planner and the analyses treat as satisfied
  (`web/index.html:1142-1160`, `makeFinish`; `src/prereq/analysis/choice.py:322-339`, `finish_terms`), as before.
  WGQS 3350 asks for GE Areas 1, 2 and 5B as well as junior standing (`wgqs.html:790`); only the standing
  is enforced.
- **Fixed: a "<Name> major" prerequisite is met only for that major.** PHIL 3323 (CS, SE, CPE) needs "Junior
  standing or Philosophy major" (`data/raw/semester-2026/phil.html:790`); the parser leaves "Philosophy major"
  as an OTHER leaf (`src/prereq/parse/tree.py:95`), which counted as met, so the junior standing was never
  enforced. Now an OTHER leaf whose whole text is a major's name followed by "major" or "majors" is met only
  when it names the student's major (`programs.json` "name"): an either/or drops it for any other major and an
  AND with it is unmet (`for_major`, `src/prereq/analysis/choice.py:223`; `forMajor`,
  `web/index.html:684`, applied once when the page loads a major). Planned courses it makes stricter: PHIL 3323
  (required in CS, SE and CPE) and MATH 3051 and MATH 3111 ("Junior standing or Mathematics major", options
  of the CS Privacy and Security and the CPE Security concentrations, so planner only), which now need junior
  standing. Effect: Computer Science and Software Engineering move only through this rule (on time 0.788 ->
  0.778 and 0.652 -> 0.647; PHIL 3323 now waits for junior standing, Fall 2029 instead of Fall 2027 for the CS
  freshman in `planner_cases.json`). The dominator counts drop where a course is open only to other majors
  (CHEM 1120 blocks 112 catalog courses for CS instead of 138, the Materials Engineering courses no longer
  counting); the essential courses of every major and concentration are unchanged (`dominance.json`,
  `web/programs_data.js`). Twelve more planned courses name the student's
  own major and stay met (ME 1125 and ME 3236 in ME, PHYS 3320 in Physics, STAT 4366 and four 5000-level
  options in Statistics, MATH 3051, 3111 and 3301 in Mathematics); no planned course of any major is open only
  to another major (`tests/test_major_rule.py`).
- **Any other unparsed prerequisite still counts as met.** OTHER texts that are not "<Name> major(s)" ("English
  major or minor", "Entrepreneurship Minor", "one of the following majors: CPE, CSC, ...") count as met. No
  planned course depends on one: STAT 3210's list of majors (CPE, CSC, EE, ..., SE) is in an either/or with
  junior standing and names every major that plans it.
- **GE courses in subjects with no catalog page are not in the course picker.** The picker lists catalog
  courses (`web/index.html:2372`); GE courses in other subjects (HIST, SOC, ...) have no node, so they cannot
  be added as taken. GE is not scheduled in any case (above).
- **Suggested electives ("Auto-fill electives", off by default) fill only the room the required plan leaves.**
  With `me.plan.fillElectives` on, `fillElectives` (`web/index.html:1755`, `fillElectives`) adds courses from
  the student's elective lists to the plan's terms; the required courses, their terms and the bounds are those
  of the toggle-off plan (`tests/test_elective_fill.py`, five cases in
  `data/processed/planner_cases_electives.json`). What each list asks is data, not code: the constraint rows of
  `data/processed/elective_fill.json` (a course set and a min and/or max on units or courses, each with the
  catalog's words and file:line), written by `src/prereq/graph/elective_fill.py`, which reads the catalog
  pages itself. Limits:
  - A suggestion needs no extra prerequisite units (`web/index.html:1839`, `noExtra`) and goes only where it
    fits in a term of the plan (`:1830`, `termFor`); the plan is never made longer. While a row with a min and
    no max is being filled (EE's 15-unit total, EE-g31's 8, the CS 23-unit table rows), an option that fits in
    what the row still needs comes first; if none fits, the one that passes it least; ties keep the option
    rule's order. A row with a range (CS-g24 9-16, the AI and ML list's 7-8) keeps the option rule's order. A
    row with no max can still pass its min when rows filled before it already did: in the CS Artificial
    Intelligence and Machine Learning case the two lists of the table reach 8 and 3 units, so the 23-unit table
    row has 24. A minimum that cannot be
    met this way is shown as "Still missing N units" with the catalog's words (`:2092`).
  - Units are a course's minimum, as everywhere in the planner: "(1-4 units)" counts 1, toward both a list's
    amount and a term's room.
  - GE is still not placed. When the room left after the suggestions is smaller than the degree's GE note,
    the summary says "N units of GE do not fit in these terms" (`:2014`); the counts for the five cases
    are under "Terms left is a lower bound" above. In the Statistics case the plan leaves 4 units of room, so
    nothing is suggested and the summary shows "Still missing 9 units" for List B.
  - <a id="free-text-lists"></a>Lists the catalog gives as free text are not filled, only shown as a note: the Computer Engineering General
    Curriculum's Technical Electives and Math/Science Support Elective, Software Engineering's Technical
    Electives and Mathematics/Statistics/Science Electives, Physics' Technical Electives, the "Any ME 4000 or
    5000 level course" and College of Engineering parts of ME-g33 and the "up to 4 units" part of CPE Robotic
    Electives. Mathematics is filled for the General track only (7 courses from List A, labelled "assuming
    General track"); the Applied and Teaching tracks are notes, and the planner has no track choice.
  - <a id="lost-amounts"></a>A "Select from the following: N" row whose courses follow in sub-rows or
    sub-lists keeps its N in the `amount` of the groups it covers, with their ids, its row text, its sub-rows and
    its catalog line (`src/prereq/graph/requirements.py:136`, `open_amount`): ME-g33 (11-12), STAT-g14 (9),
    PHYS-g14 (19), EE-g31 to EE-g33 (15 over the three lists) and MATH-g17 to MATH-g19 (the tracks, 21-23). A
    "Select" row the parser reads no course for is kept in the major's `free_text` with its units: the CPE
    General Curriculum's Math/Science Support Elective (3) and Technical Electives (14). The group's `units`
    and `elective` flag are as before, so no plan or analysis changes: the planner reads `units` on elective
    lists too (`web/index.html:850`, `doneWith`), and `elective_fill.py` reads the same amounts from the
    catalog lines (`tests/test_amounts.py` checks that the two agree). Before this fix the parser dropped
    the amount and started a new group at the next row (`docs/report/changes_since_report.md`, fix a).
    Units on a section header row are kept the same way, as the amount of the section's groups
    (`src/prereq/graph/requirements.py:156`): "Concentration or Advanced Elective Courses" with 17 units in
    Biochemistry and 13-16 in Chemistry, on their Advanced Electives lists (fix d). No catalog page of our 8 majors
    has one, so `programs.json` is unchanged; before fix d these units were dropped and both new majors showed a
    "units short" check.
  - STAT-g13 (Statistics List A, 9 units) is a planned group of three courses (fix b, "A group that needs
    several options" below), so it is not topped up; the note next to STAT-g14 says that List A courses not used
    there also count toward List B.
  - Courses that need department approval or consent, variable topics and Credit/No Credit-only courses are
    never suggested (`src/prereq/graph/elective_fill.py:260`, `needs_consent`; `:270`, `exclusion`); each is
    listed with its reason in `elective_fill.json` (`excluded`). So the caps that name only excluded courses
    never bind: the 4-unit parts of the CS footnotes for the AI and ML, Data Engineering, Game Development and
    Graphics concentrations, the Data Engineering 6-unit cap, Software Engineering's 4-unit part, both
    Computer Engineering Hardware caps (footnote 3) and the Physics cap (CS-r10, CS-r13, CS-r14, CS-r19,
    CS-r25, SE-r3, CPE-r3, CPE-r4, PHYS-r1; `elective_fill.json` `eligible` is empty). The tests check that
    these rows have no eligible course and do not claim to verify them. The other caps can bind through the
    research and projects courses (CSC 4X92, 4X93) and the CSC 4291 seminar; none binds in the five cases.
  - The Credit/No Credit exclusion comes from a CS footnote, "Credit/No Credit grading is not allowed"
    (`data/raw/programs/bs-cs.html:597`; Software Engineering states it for its Technical Electives and
    Mathematics/Statistics/Science Electives, `bs-se.html:569`), but it is applied to every major. It is the
    only reason for 12 exclusions: CSC 4091, 4191, 4691, 4791, 4891, 4991 and DATA 4720 (CS lists; CSC 4191 also
    in SE-g13), ENGR 3302, HLTH 2281, KINE 1181 and MATH 3680 (CS External Electives lists) and EE 5563 Graduate
    Seminar (EE-g31). Outside CS, only CSC 4191 in SE-g13 and EE 5563 in EE-g31 are excluded by a rule their own
    page does not state.
  - Unparsed corequisites: for a required course a clause the parser could not read counts as met (above),
    because the course is required anyway and dropping it would leave the degree unplanned. For a suggestion
    it counts as not met (`web/index.html:1821`, `coreqMet`), because a suggestion is optional and another
    option can take its place: otherwise ME 4435, a 1-unit laboratory whose corequisite is "BMED 434/EE
    423/MATE 430" (quarter codes, unparsed) or ME 4434, would be suggested without its lecture. In the
    Electrical Engineering case CPE 5350 (3 units) takes its place; EE-g31 to EE-g33 reach exactly 15 units,
    EE-g31 exactly 8. The prerequisite keeps the planner's reading. A course whose offering is
    "TBD" counts as offered every term, as for required courses (EE 4420 and CPE 5350 in the same case).
- **Polyratings lines in the Electives list are what reviewers report and rate, not how demanding a course is.**
  Under a course in the overview's Electives list the planner shows, from Polyratings reviews posted in 2022 or
  later, how many of the reported grades are A, the mean student rating (0-4), the number of reviews and of
  instructors, and a label by reported grades (below); a control (off by default) sorts the list by the mean
  reported grade, shrunk toward the pool mean, and another filters it by label (`electivesSection` in
  `web/index.html`; data `web/polyratings_data.js` from `prereq.analysis.polyratings`). Grades are self-reported
  by the reviewers who chose to write a review; the rating is their opinion of the instructor. Neither says how
  demanding a course is, and the sort, the filter, the labels and the lines change nothing the planner or
  auto-fill picks.
  - *Labels by reported grades.* Each course with a line gets "Easy", "Medium" or "Hard" "by reported grades",
    from the mean of its reported letter grades only (A=4 to F=0; CR, NC, W and N/A left out: 420 of the shown
    courses' reviews, 412 of them N/A), shrunk with C = 10 toward the mean of all 936 letter grades of the 37
    shown courses (3,221 points, 3.441): Easy at 3.59 or above, Hard below 3.30. Result: 14 Easy, 20 Medium, 3
    Hard; shrunk means 3.130 to 3.734 (`GRADE_LABELS`, `grade_label` in `src/prereq/analysis/polyratings.py`;
    `polyGrade` in `web/index.html` computes the same label from the same constant). The labels inherit every
    limit below and add four: (1) the grades are self-reported by reviewers who chose to write a review, not
    registrar grades, and say nothing about workload; (2) reported grades rose after 2022 (the next item), so a
    label describes 2022 to 2026 and is not comparable with older reviews; (3) coverage is small, 37 of the 313
    courses in scope, and a label compares a course only with those 37; (4) the cutoffs 3.59 and 3.30 are the
    project's choice, not derived from the data: three of the 37 are Hard and the shrunk means are close together
    (the nearest to a cutoff, IME 1140 at 3.600 and CSC 3445 at 3.321, are 0.010 and 0.021 above it), so other
    reasonable cutoffs would move courses between labels. Courses with no line show "Not enough data".
  - *2022 on only.* Before 2020 a review's three ratings are its professor's average copied in, not the review's
    own (1,385 of the 1,422 professors with two or more pre-2020 reviews have one identical rating triple on
    all of them), and reported grades shift by era: for the courses with at least 10 letter grades in both
    periods that pass the privacy rule, the A-share from 2022 on minus the one before is +0.213 on average
    (22 courses, 21 rose, 1 fell; Spearman 0.387 between the periods) over every review, and +0.230 without
    copied reviews (19 courses; Spearman 0.216) (`docs/analysis/polyratings.md`, "Reported grades before and
    after 2022").
  - *Coverage.* A course has a line only with at least 5 letter-graded reviews from 2022 on and the privacy rule
    met: 37 of the 313 elective-list courses in scope (groups whose label contains "External" are out of
    scope); per major CS 9 of 136, SE 1 of 14, CPE 8 of 68, EE 8 of 75, ME 3 of 29, MATH 9 of 47, STAT 8 of
    24, PHYS 1 of 2. A course can carry a line in a CS "Approved External Electives" list when another major's
    list puts it in scope (IME 1140, IME 1143 through EE-g33). The 59 programs beyond our 8 majors (section (f)) have no lines.
  - *Privacy rule.* A course's A-share and rating are written only if, in that review set, it has at least 2
    distinct professors and the professor with the most reviews has at most 75% of its reviews; no professor's
    name, id or share leaves the script (`values_allowed` in `src/prereq/analysis/polyratings.py`). Data:
    the Polyratings dump, AGPL-3.0, at a pinned commit (`data/raw/polyratings/SOURCE.md`).
- **"Electives like your courses" compares catalog wording, nothing else.** A section of the overview lists up to 5
  electives from the major's lists whose catalog descriptions are most similar (TF-IDF; the highest cosine to any one
  profile course) to the courses
  the student listed beyond the major core plus the chosen concentration's required courses, each with "Similar
  to: X, Y" and "needs ..." when its prerequisites are not met (`likeSuggestions` in `web/index.html`;
  `prereq.analysis.elective_suggest`; `docs/analysis/elective_suggest.md`). It is display only: it writes no
  planner state and feeds neither the plan nor auto-fill, and its table (`web/elective_similarity_data.js`,
  470,858 bytes) loads only when the section is opened.
  - *What it rests on.* Cleaned catalog descriptions only (prerequisite sentences and course codes removed); no
    grades, outcomes or student preferences. The TF-IDF settings were chosen for quarter-to-semester matching
    (`embed_mapping.json`), a different task, and are not tuned here. A listed course outside the 516 courses of
    the 8 majors' groups is not compared, and a student with only core courses gets no suggestions.
  - *How well, by a proxy.* Hiding one of a concentration's own courses at a time, the rule ranks it at test
    MRR 0.584 (95% interval 0.473 to 0.696; hit@5 0.699, hit@10 0.794), against 0.098 for random order and
    0.043 for popularity among the other concentrations. Only CS, CPE and ME have concentrations with
    targets (5, 29 and 19 test instances; EE's two list only General Curriculum courses); the popularity baseline is weak by construction; and resembling a concentration's other
    courses is not the same as being a good suggestion for a student.
  - *Which rule.* The rule (highest similarity) was chosen on validation, and chosen again after the major core
    was widened to every non-elective group (required and choose-one; with only the required groups, validation
    had chosen the mean). The test difference between the highest and the mean similarity, MRR -0.048 to 0.108,
    is within noise.
  - *One course can drive a suggestion.* With the highest similarity, a single listed course is enough to put an
    elective in the list, so an off-topic listed course (a course taken for another reason) pulls suggestions
    toward it.
- **The site needs three public CDNs:** cdnjs.cloudflare.com (cytoscape, dagre), cdn.jsdelivr.net (cytoscape-dagre, GSAP on the about page); without them the graph and the about page's animation do not load (`web/index.html:589-591`, `web/about.html:240-241`), and `tests/e2e` skips with "CDN unreachable".

## (b) Rules the planner and the analyses share

- **Fixed: a course is never placed before its corequisite.** Corequisites used to be read only as `coreq`
  edges and ignored: in `planner_cases.json` 15 courses sat in a term before their corequisite (BIO 1112 three
  terms before BIO 1111 for the CS freshman, EE 3306L before EE 3306, CPE 2301 before CPE 2300, ME 1148 before
  IME 1143), and HEAD's simulation did the same in 741 of 2,223 corequisite checks in a 60-student sample
  per major. Each "Corequisite:" clause is now parsed into a `coreq` tree (`src/prereq/graph/build.py:152`). A
  corequisite neither done nor attempted comes into the same term as the course, with its own corequisites,
  or the course waits; if they do not fit together under the unit cap, all wait. Mutual corequisites
  (ME 1148 and IME 1143) therefore land in one term (`withCoreqs`, `web/index.html:1593`;
  `State.with_coreqs`, `src/prereq/analysis/simulate.py:357`). No catalog corequisite asks for a grade or a
  pass, so a failed attempt counts: the course that lists it may still be taken, in the same term or later
  (our reading of the catalog wording). `tests/test_coreqs.py` checks every planner case and every term of
  240 simulated students, and that the pair waits when only one fits (ME, 6-unit cap).
  Effect (each fix run alone, 1000 students; `simulation.json`): Electrical Engineering, Mechanical
  Engineering and Physics move only through this rule (mean terms 9.59 -> 9.57, 9.55 -> 9.54, 8.62 -> 8.61;
  one ME student no longer finishes); Computer Engineering through both (one more student does not finish,
  and 12 of 1000 students now switch the Electronics I group, CPE-g26, from EE 3306 + EE 3306L to EE 2328: they
  failed PHYS 1141 twice, which puts EE 3306 two terms behind EE 2328, and the existing switch rule fires).
  No planner case changed its term count, units, chain bound, choices or the courses outside the degree list
  (`planner_cases.json`); EE 3306L, EE 3255L, EE 3308L, EE 3335L, EE 4314L, CPE 2301, BIO 1112 and ME 3342 now
  share a term with their corequisite.
- **Fixed: "Concurrent:" courses go in one term, in the planner and the simulation alike.** The planner kept a
  course and the course its catalog entry marks "Concurrent:" together; the simulation scheduled each on its
  own, and a lab with no prerequisite of its own went in early as filler. In 200 simulated students per major
  with the old behaviour, 1,635 of 3,400 first attempts of a concurrent pair fell in different terms: every
  student's CSC 2001L (CS, CPE, Mathematics), CSC 1001L (SE, Statistics), EE 2115L (ME), EE 3302L and EE 4463
  (EE), and 18 of 200 Physics students' PHYS 3339 and PHYS 3340. One definition now: courses joined by a
  "concurrent" edge, both on the plan, form a bundle, a connected set, so EE 4461 ("Concurrent: EE 4463 or
  EE 4465") goes with both when a plan holds all three (`bundles`, `src/prereq/analysis/choice.py:256`;
  `bundles`, `web/index.html:1408`; `concurrent_partner`, `src/prereq/analysis/choice.py:251`). A bundle goes
  only if every member is ready, offered and fits; its members' corequisites come with it
  (`State.with_coreqs`, `src/prereq/analysis/simulate.py:357`); a failed course whose partner passed is retaken alone. The planner
  used to bundle pairs only, which left EE 4463 or EE 4465 out of the EE 4461 bundle; no planner case changed
  (`planner_cases.json`). `tests/test_concurrent.py` checks that the planner and the simulation form the same
  bundles for every major and concentration, and that no first attempt of a pair is split (0 of 3,400 now).
  Effect, bundling off and on with the same students (300 per major, mean terms): EE 9.48 -> 9.52 (EE 4463
  now waits 7.1 terms on average for EE 4461, EE 3302L 4.6 terms for EE 3302), Statistics 5.42 -> 5.53 (CSC
  1001L now joins CSC 1001 in the first term, so under the 16-unit cap STAT 1510 starts 1.9 terms later), and
  within ±0.04 elsewhere.
- **Fixed (December 8, 2026): the advising recommendations fill a term the way the simulation does.** The advice
  (`explain.json`, `explain.md`, "Next-term advice" in `results.md`) used its own copy of the simulator's term
  fill, written before corequisites and "Concurrent:" bundles were added to the simulation; it took each ready
  course on its own. 15 of the 17 advised scenarios were affected, in the advised load or in the two terms
  before it: the about page's CS freshman was advised CSC 2001L without CSC 2001, EE students four labs
  without their lectures (EE 3255L, EE 3302L, EE 3335L, EE 4314L), ME students EE 2115 and ME 3342 without
  their corequisites. The simulation itself never split a bundle or a corequisite (0 of 67,873 simulated
  terms, 1,000 students per major). The advice now uses the simulator's rule (`fill`,
  `src/prereq/analysis/explain.py:212`; `bundle_of`, `src/prereq/analysis/simulate.py:456`; `with_coreqs`,
  `:460`); the importance tables and risk models did not change. `test_fill_takes_what_the_simulator_takes`,
  `tests/test_explain.py:75` replays simulated students in CS, CPE, EE and ME and checks that the advice fill
  takes exactly the courses the simulator took in the same state (the old copy differed in 1,075 of 2,775 such
  terms); `test_no_advised_load_misses_a_corequisite_or_concurrent_partner`, `:101` checks every advised load
  in `explain.json` for a missing corequisite or concurrent partner. Future work: one shared term-fill function
  for both, so the copy is gone rather than tested.
- **Floats, the minimum terms and the option rule ignore corequisites.** Only placement enforces them; a course
  whose corequisite must wait can therefore have a float that is too large.
- **Fixed: the option rule counts offerings and standing.** "Fewest terms" used to count prerequisite
  steps as if every course were offered every term. The rule now compares the term in which each option
  would finish from the student's start term: prerequisites finished a term earlier, the class standing
  reached, and a term in which the course is offered, TBD counting as fall and spring
  (`web/index.html:1142-1178`, `makeFinish`; `src/prereq/analysis/choice.py:322`, `finish_terms`, used by
  the simulation at `simulate.py:172-177` and the CPM of q2s and the cross-major comparison at
  `q2s.py:256-261`). The finish term ignores the unit cap (`choice.py:22-25`), so it is a lower bound.
- **Fixed: the choice is sticky.** The rule is applied again every term (the simulation) or at every
  visit (the planner), and with the season-aware finish term its answer changed with the season: in
  step A the planner advised a Statistics freshman to take STAT 4790, while 837 of 1000 simulated
  students ended in STAT 4770 and none in STAT 4790; Computer Science split 589 / 411 between CSC 4160 +
  CSC 4161 and CSC 4460 (`git show 9756fb2:data/processed/options_taken.json`,
  `results.<major>.groups.<group>.counts`). The rule is now (`choice.py:109-124`, `sticky_option`;
  `web/index.html:1203-1215`, `ruleOption`):
  1. an option with a course done or in progress wins over options with none (the simulation counts a
     failed course waiting for its retake as in progress; the planner records no courses in progress, so
     only done courses count);
  2. otherwise the option chosen before is kept unless the rule's pick finishes at least two terms
     earlier (`SWITCH_TERMS`, `choice.py:126`, `web/index.html:1202`). With one term, two options offered
     in different seasons alternated every term until the student took one: in commit 85da0b3, PHYS-g15
     changed 3 to 7 times for 102 of 1000 simulated Physics students. The simulation keeps the choice in
     the student's state (`simulate.py:488`); the planner stores it in the plan settings as
     `me.plan.rule`, next to the student's own picks in `me.plan.choice`, each time the page refreshes
     (`web/index.html:1253-1270`, `settleChoices`; called at `:2354`);
  3. catalog order stays the last tie-break.

  All 1000 simulated Computer Science students complete CSC 4460, the planner's advice, and 926 of 1000
  Statistics students complete the planner's List A set, STAT 4740 + STAT 4750 + STAT 4790 (the others changed
  it after a failure; "A group that needs several options" below) (`data/processed/options_taken.json`,
  `results.CS.groups.CS-g23.counts`, `results.STAT.groups.STAT-g13.counts`; `planner_units.json`,
  `majors.<major>.choices`). No simulated
  student changes a choice more than once in any major (`simulation.json`,
  `results.<major>.option_switches`, which records the students who changed and the most changes for one
  student; `tests/test_choice.py:265`). Single changes remain where
  the rule allows them, after a failure: PHYS-g15 for 384 Physics students, MATH-g11 for 71 Mathematics
  students, CPE-g26 for 14 Computer Engineering students and EE-g15 for 4 Electrical Engineering students, and
  STAT-g13's set for 74 Statistics students.
  Known limitation: none of these 473 single-option changes makes the degree finish earlier. Run forward with
  everything passed from the term of the change (`simulate.py`, `State.degree_finish`, unit cap included), the
  degree finishes in the same term with the new option as with the one kept, in all 473. The two-term threshold
  compares option finish terms, which ignore the unit cap, so the gain it sees is not one the schedule has. The
  rule is left as it is for single options; a group that needs several options switches on the degree's finish
  instead (below). Counted with a script run once for this note, not by a committed analysis.
  `tests/test_web_planner.py:19` replans a Statistics and a Computer Science freshman term by term in the
  planner and checks that no choice changes.
  Picks reset on a major or concentration change and when a completed course is removed: the planner clears `me.plan.rule` and `me.plan.choice` (`web/index.html:2772`, `resetPicks`; `web/index.html:2773`, `removeCourse`; and the major and concentration controls). Adding a course keeps them (the sticky rule). Reason: a pick computed from courses the student has since removed came from input that was wrong. The simulation never removes courses, so the planner and the analyses still agree. `tests/test_web_planner.py` (`test_removing_a_course_clears_the_picks_adding_one_keeps_them`) and `tests/e2e/test_user_flow.py` (`test_major_change_resets_the_picks`) check it.
- **Catalog order is still the final tie-break.** An option is chosen by fewest extra prerequisite
  units, then the earliest finish term, then the first listed (`web/index.html:1203-1215`,
  `src/prereq/analysis/choice.py:9-11`, `:103-106`). In CS-g23, CSC 4460 and CSC 4461 tie on both and
  CSC 4460 is listed first (`programs.json`, `CS-g23.options`). Their catalog data are the same
  (prerequisites, units, offerings; `graph.json`), so the sensitivity runs give the same numbers for
  both, and every forced run completed the forced option (`options_taken.json`,
  `senior_project_sensitivity.runs[].counts`).
- **A course counts toward one requirement group only.** "Courses used to satisfy any other Major or
  Support requirement are not allowed to count toward this electives requirement."
  (`data/raw/programs/bs-cs.html:597`, footnote 3 on Technical Electives; the same rule for Software
  Engineering in `bs-se.html:569`). We apply it to every group: groups are visited in catalog order, each
  claims the courses it counts (its finished options, or the option planned for it), and a later group
  can use only options with no claimed course (`web/index.html:1190-1216`, `usableOptions`, used by
  `groupDone` and `ruleOption`; `choice.py:289`, `claim_options`, used by the simulation at
  `simulate.py:260`). Planned groups share no course (`tests/test_requirements.py:61`), so the rule
  decides which courses count toward the elective lists, not which option a planned group takes; the CPM
  analyses (q2s, cross-major) therefore do not apply it. For a Statistics student STAT 3800 counts toward
  STAT-g8 and is no longer an option of the elective list STAT-g14 (`tests/test_web_planner.py`).
- **Fixed: the web planner reads the elective flag.** `isElective` is now `Boolean(g.elective)`
  (`web/index.html:910`), the flag `mark_electives` writes (`src/prereq/graph/requirements.py:39`, rule
  at `:52`) and every analysis reads; `tests/test_requirements.py:49` checks it. The 9 multi-course
  elective lists the planner used to plan (SE-g13, EE-g31, EE-g32, EE-g33, MATH-g17, MATH-g18, MATH-g19,
  STAT-g14, PHYS-g14) are left to the student, as in the analyses.
- **Two-course capstones are kept in consecutive terms: our assumption, not a catalog rule.** When the
  plan takes CSC 4160/4161, CSC 4260/4261, CPE 4460/4461, ENGR 4460/4461, ENGR 4463/4464, EE 4461/4462,
  ME 4460/4461, ME 4465/4466 (HVAC&R concentration, planner only), MATH 4461/4462 or PHYS 4461/4462, the
  first course waits until the latest term it is offered before the second, if the plan still ends as
  early and the second course does not move (`choice.py:312-317`, `CAPSTONE_PAIRS`;
  `web/index.html:1450-1455`, `CAPSTONE_PAIRS`, and `:1459-1486`, `buildPlan`; `simulate.py:383`,
  `hold_back`; `tests/test_choice.py` checks that the two lists are the same). The catalog suggests this but does not require it: Software Engineering "culminates in a
  year-long capstone sequence" (`data/raw/programs/bs-se.html:562`); ME 4460 is the "First semester of a
  two-semester team project" and ME 4461 the "Completion of a two-semester team design project."
  (`data/raw/semester-2026/me.html:1197`, `:1204`); ME 4465 is the "First semester of a two-semester
  sequence." and ME 4466 the "Continuation of senior project." (`me.html:1225`, `:1232`); CPE 4461 is the "Second of two courses taken
  sequentially" (`data/raw/semester-2026/cpe.html:798`). No catalog page says "consecutive" for a
  capstone, and the flowcharts "do not represent a required course sequence" (`bs-cs.html:620`). In
  the simulation the check assumes the student passes, so a failed first course can cost a year. The
  about page's what-if data label these moves "pair" (`scripts/export_about_whatif.mjs`, `classify`).
- **SE-g13 is borderline.** "Software Engineering Electives — Select from the following: 3-4"
  (`data/raw/programs/bs-se.html:569`) asks for one course, but the label says "elective" and it has 14
  options (`data/processed/programs.json`, `SE-g13`: `units [3, 4]`, `elective: true`), so the rule
  flags it and neither the planner nor the analyses plan it.
- **Fixed (fix b): a group that needs several options.** "Statistics Electives: List A — Select from the
  following: 9" (`data/raw/programs/bs-stat.html:569`) of 3-unit courses needs three of its 10 options. It was
  planned as one. The parser now marks a choice group whose options all have the same units, fewer than the
  amount, with `count` = amount / option units, if it has that many options (`src/prereq/graph/requirements.py`,
  `mark_counts`); in our 8 majors only STAT-g13 qualifies (`count: 3`; `tests/test_amounts.py`). The group is done
  when `count` options are done (`web/index.html`, `doneWith`; `choice.py`, `group_done`), and the dominance
  analysis reads it as 3 of 10 (`dominance.py`, `OF`). The rule picks a set and keeps it (`choice.py`,
  `sticky_set`; `web/index.html`, `ruleSet` and `settleChoices`): started options first, then the best others by
  the option rule's keys; the stored set is kept unless the whole degree with the rule's new set finishes at
  least one term earlier, unit cap included (the simulation runs both schedules forward, `State.degree_finish`;
  the planner builds both plans). Not the option finish of the two-term threshold: with three options, the cap
  often delays one of them by two terms and the option finish then sees a set that the cap delays as well. With
  the option finish, 699 of 1000 simulated Statistics students changed their set once, 371 of them with no failure,
  and a Statistics freshman who followed the plan had the advice change in Fall 2028 with the plan ending in
  Fall 2029 either way. With the degree finish, 74 students change their set, each after a failure, and the
  planner's advice does not change (`tests/test_web_planner.py`, `test_advice_does_not_change_from_term_to_term`).
  Not marked: groups of the new majors (`programs_extra.json`) that the same rule would mark (11, among them
  Business Administration and Economics concentrations, Communication Studies, Interdisciplinary Studies,
  Philosophy, Psychology); they are planned as before.
- **Fixed: bridge courses, one rule in the planner and the analyses.** A bridge course is a catalog
  course whose title starts with "Bridge" and whose prerequisite is only a placement. That is MATH 1263
  "Bridge Calculus II": "Prerequisite: Appropriate Math Placement. ... Intended for students with a 4 or
  a 5 on the AP Calculus BC exam." (`data/raw/semester-2026/Mathematics Catalog 2026-2028.html:745`). It
  is not CE 4457 "Bridge Engineering", a civil engineering course that needs CE 3355 and CE 4356 and
  that the first version of this rule ("title contains bridge") also caught; CE 4457 is in no
  requirement group and no prerequisite tree, so no output changed when it was dropped. Definition:
  `src/prereq/analysis/q2s.py:199-220` (`placement_only`, `transition_only`) and
  `web/index.html:701-711` (`isBridge`, next to the consent rule;
  `tests/test_web_planner.py:105` checks that the two give the same set). For a student who has not
  taken one, a bridge course:
  1. cannot meet another course's prerequisite (`web/index.html:999-1001`, `usable`; `simulate.py:119`,
     `q2s.py:275`);
  2. is never pulled in as one (`web/index.html:1385-1394`, `scheduleSet`; `simulate.py:352`,
     `crossmajor.py:52`, `gnn.py:108`);
  3. is not an option of a requirement group (`web/index.html:1059`, `isKnown`; `simulate.py:264-270`,
     `q2s.py:307-310`).

  A student who has taken one gets credit for it as done: the group it belongs to is done and it meets
  the prerequisites that list it (`web/index.html:999-1001`; `simulate.py:190-196`, `State.args`). A
  transfer student may have one; simulated students start from zero, so none takes one. Tests:
  `tests/test_choice.py:277` (simulation) and `tests/test_web_planner.py:111` (planner).

  The case it matters for is MATH-g2 "Calculus II": "MATH 1262 ... or MATH 1263 Bridge Calculus II"
  (`data/raw/programs/bs-math.html:569`). MATH 1263 needs only "Appropriate Math Placement."
  (`graph.json`, node MATH 1263, `prereq_text`). Before, the analyses kept it out of prerequisites but
  still took it as the MATH-g2 option, 922 of 1000 simulated Mathematics students completed both MATH 1263 and MATH 1262 (commit 30b6c2d, `options_taken.json`, `results.MATH.groups.MATH-g2.counts`). The planner had no bridge rule, so MATH 1263
  also met MATH 2263's prerequisite there, and the two picked different PHYS-g15 "Lab Elective"
  options (PHYS 4428 in the planner, PHYS 3323 in the simulation; commit 30b6c2d). Now all 1000 take MATH 1262 only (same field),
  and the planner's Mathematics freshman plan has MATH 1262 instead (`planner_units.json`,
  `majors.MATH.choices`). For a freshman the planner and the simulation now pick the same option in
  every planned choose-one group of all 8 majors (`tests/test_web_planner.py:118`).

## (c) Known bugs

- **`q2s.json` key order changes between runs; the content does not.** The float dictionary is built
  by iterating over a set of course codes (`src/prereq/analysis/q2s.py:364-378`), and Python's
  iteration order over a set of strings depends on hash randomization
  (https://docs.python.org/3/using/cmdline.html#envvar-PYTHONHASHSEED). Comparing two runs needs a
  parsed comparison, not a byte comparison.
- **Negative float.** The forward pass takes the quickest branch of an either/or (`web/index.html:1044`,
  `stepsTree`), but the backward pass follows the branch the plan takes (`:1024`, `usedCourses`; `:1313`,
  `latestFinish`). When the two differ, a planned course can get a float below zero: for the sample student
  in Electrical Engineering, EE 2211, PHYS 1141 and PHYS 1143 get -1; for Aerospace Engineering (with the extra
  graph, where ENGR 2212's "ARCE 1121" branch is a catalog course and quicker than ENGR 2211), ENGR 2211 and
  PHYS 1141 get -1; Materials Engineering's MATE 1210 and Theatre Arts' TH 2201 get -2. The overview used to
  print "can wait undefined terms"; it now says zero float and marks the course critical (`:2307`, `reason`).
  The numbers are unchanged, and the analyses compute floats the same way.

## (d) Simulation and model assumptions

- **Consent of instructor: our assumption.** A 4000-level course whose only prerequisite is consent of
  instructor is treated as needing senior standing as well; its prerequisite tree becomes AND(the
  consent, senior standing), so the consent is still shown. One definition in the analyses
  (`src/prereq/analysis/choice.py:190`, `consent_needs_senior`, applied by `load_graph`, which every
  analysis uses to read `graph.json`) and one in the planner (`web/index.html:662-669`, applied to
  `byId`). The catalog does not say this: EE 4465 "Senior Design: Individual Project I" lists only
  "Consent of instructor." (`data/processed/graph.json`, node EE 4465, `prereq_text`). It is the only
  such course in a planned group (`tests/test_choice.py:253`; 53 4000-level catalog courses qualify).
  Without the assumption a consent leaf counts as no prerequisite (`web/index.html:999`,
  `simulate.py:115`, `q2s.py:271`), so EE 4465 was the quickest Senior Project option: all 1000 simulated
  Electrical Engineering students took EE 4465 + EE 4466 (commit 85da0b3, `options_taken.json`). With it
  they take EE 4463 + EE 4464 (`options_taken.json`, `results.EE.groups.EE-g14.counts`, `EE-g15.counts`),
  as the planner does (`planner_units.json`, `majors.EE.choices`). Consent itself is still not modelled.

- **The simulator's parameters are assumptions, not fitted to Cal Poly records.** The runs used a base
  pass rate of 0.9, ability spread (sd on the logit scale) 0.5, a cap of 16 units per term, no summer
  terms, 1000 students per major and seed 2026 (`data/processed/simulation.json`, `options`; defaults
  at `simulate.py:68-73`). "there is no grade data, so every course gets BASE_PASS unless
  data/raw/pass_rates.json gives its own rate" and "The rates are an assumption"
  (`simulate.py:11-14`); the repo has only `data/raw/pass_rates.example.json`.
- **Simulated students follow the tool's advice** (lowest float first), take options by the planner's
  rule and keep capstone pairs together, and never change major or take a term off; offerings follow
  the catalog's "Term Typically Offered", TBD meaning fall and spring (`simulate.py:790`).
- **Every model is evaluated on simulated students,** so its numbers describe the simulator, not real
  students (`docs/report/changes-after-fixes.md:5`, generated by
  `src/prereq/report/changes.py`).

## (e) Evaluation

- **The GNN decision rule: what git shows.** `gnn.py`, with `MIN_GAIN = 0.01` and the verdict,
  attribution and conclusion functions, was first committed in c3418dd, the same commit that wrote the
  first `gnn.json`, and is unchanged since. Git shows that no result was committed before the rule; it
  cannot show whether the rule was written before the first run, as the docstring says
  (`src/prereq/analysis/gnn.py:11`; `docs/report/changes-after-fixes.md:132`).
- **The rule uses AUC only.** Brier score and MAE are reported outside it
  (`docs/report/changes-after-fixes.md:132`; `gnn.json`, `decision_rule`).
- **The official CSC quarter-to-semester document is a requirement-equivalence table, not a succession list.**
  A row such as "CSC 321 OR CSC 323 OR CSC 325 -> CSC 3201" says which old courses satisfy the new requirement,
  not which course became which; q2s ranks this document first, and its requirement-text source pairs
  prerequisite alternatives ("EE 225 or EE 3255"). Mapping Polyratings reviews to semester courses showed three
  effects (counts over every review in the pinned dump; "into scope" = reviews that become counted for an
  in-scope elective):
  1. *Wrong or missing successor.* For 12 quarter codes the official mapping shares no target with the
     course's own "Formerly" note: CSC 323 and CSC 325 go to CSC 3201 although CSC 3203 and CSC 3250 say
     "Formerly CSC 323" and "Formerly CSC 325"; MATH 244 goes to MATH 1151 instead of MATH 2341; BIO 161,
     BIO 213, BMED 213, BOT 121, MCRO 221, MATH 413, MATH 482, PHYS 142 and PHYS 143 are "no semester
     equivalent" although a Formerly note names one. 5 reviews into scope (CSC 3203, CSC 3250).
  2. *False merges from requirement text.* 21 quarter codes were excluded as merged only because a code that
     appears in requirement text alone ("EE 225 or EE 3255") counted as a second predecessor (PHYS 141 alone
     has 786 reviews). 846 reviews into scope: CHEM 124 (732, to CHEM 1120), EE 255 (52, EE 3255), IME 143
     (39, IME 1143), STAT 302 (23, STAT 3520).
  3. *A lecture mapped to itself and its lab.* CSC 101 -> CSC 1001, CSC 1001L and CSC 202 -> CSC 2001,
     CSC 2001L made one-to-many cases. 102 reviews into scope (CSC 2001).

  Three further codes (CSC 321, CPE 321, MATH 206) become their course's only predecessor as a result.
  Polyratings uses a corrected mapping (`corrected_mapping` and the `weak` codes of `quarter_status` in
  `src/prereq/analysis/polyratings.py`; every changed code is listed in `docs/analysis/polyratings.md`).
  `q2s.json`, `q2s.py`, `quarter.py` and the embedding evaluation (`embed_mapping.json`, which scores
  against the Formerly notes) are unchanged; `tests/test_polyratings.py` checks them against git.

## (f) Every San Luis Obispo program (planner only)

- <a id="extra-graph"></a>**The extra graph is planner-only.** The 59 San Luis Obispo bachelor's programs
  beyond our 8 majors use 46 subjects the analyses never scraped. Their pages are in
  `data/raw/semester-2026-extra/` (listed in `data/raw/semester-2026/MANIFEST.json`), which
  `prereq.scrape.extract` does not read. `all_programs.py:121` (`graph_patch`) builds the graph twice:
  from today's rows, which gives `graph.json` exactly, and from today's rows plus the new pages. The patch
  is the difference: 1843 new nodes, 84 changed nodes, 2514 added edges, nothing removed
  (`web/graph_extra_data.js`). `graph.json`, `graph_data.js`, `programs.json` and every analysis output are
  byte-identical (sha256). So the analyses of our 8 majors still treat courses in the new subjects as outside
  the graph. ENGR 2212 lists "ARCE 211, ARCE 1121, ENGR 2211, ME 211, or ME 2210"
  (`data/raw/semester-2026/engr.html:606`): ARCE 1121 is kind "external" in `graph.json` and a catalog
  course in the extra graph. EE 4420 lists "BRAE 216, BRAE 2216, EE 255, EE 3255, or EE 2115"
  (`data/raw/semester-2026/ee.html:896`): both BRAE codes are "external" in `graph.json`; with the extra
  graph, BRAE 2216 is a catalog course and BRAE 216 a legacy (quarter) code. The 84 changed nodes are all
  such external codes in the new subjects (`tests/test_all_programs.py:54`,
  `test_the_patch_never_changes_a_course_of_todays_graph`). The planner loads the extra graph and a new
  major's own `programs/<code>.js` only when that major is chosen (`web/index.html:619`,
  `window.EXTRA_MAJOR = { code, want }`) and then applies the patch (`:645`, `edges_remove`). Our 8 majors
  never load it (`tests/e2e/test_user_flow.py:379`, `test_our_majors_never_load_the_extra_graph`). For a
  new major, the forward pass can therefore use a branch our 8 majors cannot (Aerospace's ENGR 2212, see (c),
  "Negative float").
- **New majors: planner only.** Dominance is off (no "Bottleneck" in the course panel), auto-fill electives
  is off (`web/index.html:1944`, `canFill`), and no analysis, simulation or report number covers them. Programs and
  concentrations offered only at the Solano campus are left out ("Offered at: Solano Campus" on the catalog
  page; `data/raw/programs-all/MANIFEST.json`, `excluded`; `docs/analysis/program_health.md`).
- <a id="labels"></a>**Labels.** Every plan shows a banner with what its major was checked with, in words
  (`:1924`, `bannerHtml`):
  1. "Checked against an example flowchart": CS, SE, CPE, EE, ME. The plans were compared with the example
     flowcharts published by Cal Poly College of Engineering Student Services (2026-2028 semester catalog;
     `docs/analysis/flowchart_check.md`).
  2. "Reviewed by hand, no example flowchart": MATH, STAT, PHYS.
  3. "Automated checks passed, not verified": a new major (and, if chosen, its concentration) for which every
     automated check below passed.
  4. "Needs work": a new major for which a check failed.

  "Not verified" means no person compared the plan with the catalog or an advisor's flowchart: a pass says
  only that the checks found nothing, and the checks cannot see a requirement read wrongly into an existing
  group, a footnote rule ("not used to meet another requirement", Credit/No Credit), or a prerequisite parsed
  wrongly. At every level the banner lists each failed check in plain words
  (`data/processed/program_health.json`), so a higher label never hides a known gap: PHYS shows "Select any
  3000-4000 level ASTR, CSC, DATA, GEOL, MATH, PHYS, or STAT courses ... (part of 19 units) in Technical
  Electives is free text, not read as courses". Every banner links to the major's catalog page ("Check these against the
  catalog page"); the page does not link this report. For our 8 majors each check is mapped in the data
  to its entry here (`web/programs_index.js`, `checks[].doc`: lost-amounts, free-text-lists, unit-ranges,
  tracks, program-checks), and `tests/test_all_programs.py` checks that every such anchor exists. EE has no
  failed check since its three elective lists and their 15 units are read. Counts: of the 59 new majors, 20
  pass and 39 need work; of the 125 concentrations, 92 pass and 33 need work
  (`docs/analysis/program_health.md`; before fix a, 19 and 40, 84 and 41: `docs/report/changes_since_report.md`).
  A new major's label with a concentration covers the major courses and that concentration.
- <a id="program-checks"></a>**The automated checks** (`all_programs.py:329`, `plain_checks`). For the main
  table, the General Curriculum and each concentration:
  - the units read against the table's "Total Units";
  - a "Select from the following: N" amount the parser loses to the next "Select" row (see "lost amounts" above;
    none since fix a);
  - a "Select any ..." row, or a worded sub-row of a kept amount, that names its courses in words (free text);
  - an amount over several lists with a rule on which lists (see "Tracks" below);
  - a course row with no readable code;
  - a requirement that lists no course;
  - a course with no catalog data, even with the extra graph.

  A lost amount or a free-text row is not planned: the plan shows it as a note with its catalog line
  (`web/index.html:1936`, `notesHtml`), for example Civil Engineering's "Technical Electives: Select from the following:
  Select any 4000-5000 level CE or ENVE course not required in major, 18 units". Catalog lines in
  `data/raw/programs-all/` are the line of the requirements table, since each saved page holds a table on one
  line.
- <a id="unit-ranges"></a>**Unit ranges.** A table whose requirements give units as ranges ("2-8", "9-16") is
  reported when the catalog's total is inside the range the planner reads but not at its low end. The plan
  counts each range's low end: the CS General Curriculum reads 16-30 against 23, SE 116-124 against 120,
  MATH 114-126 and STAT 119-121 against 120. Biochemistry (118-122) and Chemistry (115-125) are in this case
  since fix d reads the units on their section header; before, they were "units short". Both still need work.
- <a id="tracks"></a>**Tracks.** An amount over several lists with a rule on which lists to take from is read
  (each list a group, the amount on all of them) but the rule is not: "Select one track from the following"
  (the Financial Management concentrations of Business Administration and Economics), "Select one of the
  following Tracks" (MATH), "Select Emphasis Area of choice" (Agricultural Science), "Select courses from two
  different subdisciplines" (Chemistry) and "Select from the following focus areas" (Communication Studies).
  Each is a "tracks" check, so these stay "Needs work".
- **Load cost.** Measured in headless Chromium against a local server, cache disabled, median of 7 loads
  until the plan is shown: CS 429 ms, 24.0 MB JS heap after garbage collection, 2.4 MB of local files;
  Business Administration (the largest program file, 18 KB) 639 ms, 34.5 MB, 3.1 MB, of which 0.7 MB is the
  extra graph.

## Not included: claims I could not source

1. **User testing in Chrome only, and the pickers differing in Safari and Firefox.** No file in the repo
   records the browser used in testing. What the code does show: the course pickers are `<datalist>`
   and `<select>` elements (`web/index.html:528`, `:538`, `:558-563`), and a script replaces the
   browser's datalist popup with its own list (`web/index.html:484-485`); `color-scheme: light` is set
   because native popups follow it (`web/index.html:30`). How Safari and Firefox draw them needs a test.
   This item will be added from the record of the December 7 user test.
