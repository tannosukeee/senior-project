# Notes for step 5 (docs/report/limitations.md)

Known issues with the structural elective rule (src/prereq/graph/requirements.py, mark_electives):

1. SE-g13 "Software Engineering Electives" asks for one course (3-4 units, "Select from the following: 3-4"),
   but the rule flags it as an elective list ("elective" in the label, 14 options), so the analyses leave it
   out of the plan. The web planner (label-based isElective until after Dec 7) still plans it as one choice.
2. STAT-g13 "List A" asks for 9 units ("Select from the following: 9"), i.e. three courses from its ten
   options (STAT 4740, 4750, 4760, 4770, 4780, 4790, 5530, 5550, 5710, 5740). It is a choice group with
   units [9, 9], so the planner (groupDone: min = max units, one option done) and the analyses plan only one.

Found in step 3 (rerun with the shared option rule):

3. Consent-only prerequisites are ignored. A prerequisite that is only "Consent of instructor" is
   unusable (CONSENT leaf: src/prereq/analysis/simulate.py:109, src/prereq/analysis/q2s.py:229), so the
   course counts as having no prerequisite. EE 4465 "Senior Design: Individual Project I" has only
   "Consent of instructor.", and EE 4466 "Senior Design: Individual Project II" needs only EE 4465, so both
   look takeable from the first terms. The EE advice in docs/analysis/explain.md tells second-year
   students "Take EE 4466 next term".
4. Bridge courses (MATH 1263 Bridge Calculus II, CE 4457; transition_only, src/prereq/analysis/q2s.py:198)
   are excluded only as prerequisites: a bridge course cannot meet another course's prerequisite
   (simulate.py:112, q2s.py:233) and is never pulled in as one (simulate.py:210, crossmajor.py:52,
   gnn.py:107). They are NOT excluded as options of a requirement group. MATH-g2 "Calculus II" lists
   MATH 1262 or MATH 1263; MATH 1263 needs only a placement, so the option rule (fewer terms) picks it,
   and MATH 1262 is then still needed as the prerequisite of later courses.
   - Exclude bridge courses as prerequisites: simulate, predict, predict 5, explain, gnn (all through the
     simulator's Curriculum), q2s (semester CPM), crossmajor (CPM and hidden prerequisites).
   - Exclude them as group options: none of the analyses.
   - Exclude them at all: not the web planner (web/index.html has no bridge rule).
   Only Mathematics is affected: MATH-g2 is the only requirement group that lists a bridge course.
   It is why crossmajor lists MATH 1262 as Mathematics' one hidden prerequisite, and why about 880 of
   1,000 simulated Mathematics students take both MATH 1263 and MATH 1262.
