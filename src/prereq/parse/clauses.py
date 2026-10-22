"""Split req_blob into 4 clause types: prereq, coreq, concurrent, recommended.

Run from the repo root:
    python -m prereq.parse.clauses

Reads:  data/interim/courses_raw.json
Writes: data/interim/courses_clauses.json
"""

import re
import json
from pathlib import Path

RAW = Path("data/interim/courses_raw.json")
OUT = Path("data/interim/courses_clauses.json")

# Catalog label -> key used in code.
# Single source of truth: SPLIT_RE is generated from this dict,
# so adding a fifth label means editing exactly one place.
LABEL_TO_KEY = {
    "Prerequisite": "prereq",
    "Corequisite": "coreq",
    "Concurrent": "concurrent",
    "Recommended": "recommended",
}

# The lookahead (?=...) splits AT THE POSITION before a label without consuming it,
# so every piece still starts with its own label.
SPLIT_RE = re.compile("(?=" + "|".join(re.escape(label + ":") for label in LABEL_TO_KEY) + ")")


def split_clauses(blob):
    """Split one req_blob into a 4-key dict. Missing clause types -> None."""
    out = {key: None for key in LABEL_TO_KEY.values()}

    if not blob:  # CSC 1000, CSC 1024... have no req_blob
        return out

    for piece in SPLIT_RE.split(blob):
        piece = piece.strip()
        if not piece:  # empty piece produced when the string starts exactly at a split point
            continue

        for label, key in LABEL_TO_KEY.items():
            prefix = label + ":"
            if piece.startswith(prefix):
                text = piece[len(prefix) :].strip()
                if out[key] is None:
                    out[key] = text
                else:
                    # Same label twice (e.g. "Prerequisite: X. Prerequisite: Y.")
                    # -> append, do NOT overwrite, or the first clause is silently lost.
                    out[key] = out[key] + " " + text
                break

    return out


def main():
    rows = json.loads(RAW.read_text(encoding="utf-8"))

    for r in rows:
        r["clauses"] = split_clauses(r["req_blob"])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    # --- Regression check: a req_blob that yields no clause at all = unknown format
    orphans = [r["code"] for r in rows if r["req_blob"] and not any(r["clauses"].values())]

    # --- Labels repeated within one string (worth knowing; affects parsing)
    repeated = []
    for r in rows:
        if not r["req_blob"]:
            continue
        for label in LABEL_TO_KEY:
            if r["req_blob"].count(label + ":") > 1:
                repeated.append((r["code"], label))

    have_blob = sum(1 for r in rows if r["req_blob"])
    print(f"{len(rows)} courses -> {OUT}")
    print(f"with req_blob:              {have_blob}")
    print(f"no clause found:            {len(orphans)}  {orphans[:5]}")
    print(f"repeated label in a string: {len(repeated)}  {repeated[:5]}")
    print()

    # --- Distribution
    print("Clause distribution:")
    for key in LABEL_TO_KEY.values():
        n = sum(1 for r in rows if r["clauses"][key])
        print(f"  {key:12} {n:4}")
    multi = sum(1 for r in rows if sum(1 for v in r["clauses"].values() if v) > 1)
    only_non_prereq = sum(1 for r in rows if r["req_blob"] and not r["clauses"]["prereq"])
    print(f"  {'>1 type':12} {multi:4}")
    print(f"  {'blob but no prereq':30} {only_non_prereq:4}")

    # --- 3 known edge cases
    print()
    for code in ["CSC 1001", "MATH 1016", "CSC 4553"]:
        r = next((x for x in rows if x["code"] == code), None)
        if r is None:
            print(f"{code}: NOT FOUND")
            continue
        print(code)
        for key, val in r["clauses"].items():
            shown = val if val is None else val[:75]
            print(f"  {key:12} {shown}")


if __name__ == "__main__":
    main()
