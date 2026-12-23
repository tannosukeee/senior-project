# Changes since the report

The reports were sent from tag `report-2026-12-18` (commit 0cfc48c). This file lists every number that now differs
from that tag, with its value then, its value now and the fix that changed it. A number not listed here is unchanged.

## Fixes

- **Fix 0, simulator hash.** `data/processed/options_taken.json` recorded `simulator_sha256` 451c99539775, which
  matches no committed `simulate.py`. It was regenerated with the current simulator (a20ef7dd03fc). Every count in the
  file reproduced byte for byte; only the hash changed. A test (`tests/test_simulate.py`) now fails when the stored
  hash differs from the current `simulate.py`, so the counts cannot silently go stale again.

## Numbers that differ

None yet. Fix 0 changes no reported number.
