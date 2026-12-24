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
| New majors failing "unit ranges" | 23 | 23 | — | unchanged |
| New majors failing "units short" | 2 | 2 | — | unchanged (Biochemistry, Chemistry) |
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
