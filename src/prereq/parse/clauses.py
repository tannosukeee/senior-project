import re
import json
from pathlib import Path

RAW = Path("data/interim/courses_raw.json")
OUT = Path("data/interim/courses_clauses.json")

LABELS = ["Prerequisite", "Corequisite", "Concurrent", "Recommended"]
LABEL_TO_KEY = {"Prerequisite": "prereq", "Corequisite": "coreq", "Concurrent": "concurrent", "Recommended": "recommended"}
SPLIT_RE = re.compile("(?=" + "|".join(re.escape(l + ":") for l in LABELS) + ")")


def split_clauses(blob):
    out = {key: None for key in LABEL_TO_KEY.values()}

    if not blob:
        return out

    for piece in SPLIT_RE.split(blob):
        piece = piece.strip()
        if not piece:
            continue

        for label, key in LABEL_TO_KEY.items():
            prefix = label + ":"
            if piece.startswith(prefix):
                text = piece[len(prefix) :].strip()
                if out[key] is None:
                    out[key] = text
                else:
                    out[key] = out[key] + " " + text
                break

    return out


def main():
    rows = json.loads(RAW.read_text(encoding="utf-8"))

    for r in rows:
        r["clauses"] = split_clauses(r["req_blob"])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")

    orphans = [r["code"] for r in rows if r["req_blob"] and not any(r["clauses"].values())]

    repeated = []
    for r in rows:
        if not r["req_blob"]:
            continue
        for label in LABEL_TO_KEY:
            if r["req_blob"].count(label + ":") > 1:
                repeated.append((r["code"], label))

    have_blob = sum(1 for r in rows if r["req_blob"])
    print(f"{len(rows)} class -> {OUT}")
    print(f"have req_blob: {have_blob}")
    print(f"cut but doesn't have any clauses:  {len(orphans)}  {orphans[:5]}")
    print(f"label repeated in 1 string:    {len(repeated)}  {repeated[:5]}")
    print()

    print("Separate clauses:")
    for key in LABEL_TO_KEY.values():
        n = sum(1 for r in rows if r["clauses"][key])
        print(f"  {key:12} {n:4}")
    multi = sum(1 for r in rows if sum(1 for v in r["clauses"].values() if v) > 1)
    only_non_prereq = sum(1 for r in rows if r["req_blob"] and not r["clauses"]["prereq"])
    print(f"  {'>1 kind':12} {multi:4}")
    print(f"  {'have blob but does not have prereq':30} {only_non_prereq:4}")

    print()
    for code in ["CSC 1001", "MATH 1016", "CSC 4553"]:
        r = next((x for x in rows if x["code"] == code), None)
        if r is None:
            print(f"{code}: Can't find")
            continue
        print(code)
        for key, val in r["clauses"].items():
            shown = val if val is None else val[:75]
            print(f"  {key:12} {shown}")


if __name__ == "__main__":
    main()
