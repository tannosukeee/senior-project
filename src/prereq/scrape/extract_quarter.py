"""Extract the 2022-26 QUARTER catalog into the same row format as extract.py.

The quarter pages use the older Courseleaf layout:
  <p class="courseblocktitle"><strong>CSC 101. Fundamentals of Computer Science. <span>4 units</span></strong></p>
  <div class="courseextendedwrap"><p>Term Typically Offered: F, W, SP</p><p>Prerequisite: ...</p></div>
  <div class="courseblockdesc"><p>...</p></div>

Run from the repo root:
    PYTHONPATH=src python -m prereq.scrape.extract_quarter

Reads:  data/raw/quarter-2025/*.html
Writes: data/interim/quarter_clauses.json   (rows with "clauses" already split)
"""
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from prereq.parse.clauses import LABEL_TO_KEY, split_clauses
from prereq.parse.normalize import normalize

RAW = Path("data/raw/quarter-2025")
OUT = Path("data/interim/quarter_clauses.json")

TITLE_RE = re.compile(r"^([A-Z]{2,4} \d{3}[A-Z]?)\.\s*(.*?)\.\s*(\d+(?:-\d+)? units?)?$")


def extract_block(b, source):
    title = normalize(b.select_one(".courseblocktitle").get_text(" ", strip=True))
    m = TITLE_RE.match(title)
    if not m:
        return None
    code, name, hours = m.group(1), m.group(2), m.group(3)
    term, req = None, []
    for p in b.select(".courseextendedwrap p"):
        text = normalize(p.get_text(" ", strip=True))
        if text.startswith("Term Typically Offered:"):
            term = text.split(":", 1)[1].strip()
        elif any(text.startswith(label + ":") for label in LABEL_TO_KEY):
            req.append(text)
    desc = b.select_one(".courseblockdesc")
    blob = " ".join(req) or None
    return {
        "code": code,
        "title": name,
        "hours": f"({hours})" if hours else None,
        "term": term,
        "req_blob": blob,
        "description": normalize(desc.get_text(" ", strip=True)) if desc else None,
        "source_file": source,
        "clauses": split_clauses(blob),
    }


def main():
    rows = []
    for path in sorted(RAW.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for b in soup.select("div.courseblock"):
            r = extract_block(b, path.name)
            if r:
                rows.append(r)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} quarter courses -> {OUT}")


if __name__ == "__main__":
    main()
