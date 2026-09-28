from pathlib import Path
import json
from bs4 import BeautifulSoup, NavigableString

RAW = Path("data/raw/semester-2026")
OUT = Path("data/interim/courses_raw.json")


def text_only(el):
    if el is None:
        return None

    parts = []

    for c in el.children:
        if isinstance(c, NavigableString):
            parts.append(str(c))

    s = " ".join(parts).strip()
    if s == "":
        return None
    else:
        return s


def extract_block(b, source):
    prereq_el = b.select_one("span.detail-prereq")
    desc_el = b.select_one("div.courseblock__description")
    return {
        "code": b.select_one("span.courseblockcode").get_text(strip=True),
        "title": b.select_one("span.courseblock__title").get_text(strip=True),
        "hours": b.select_one("span.courseblock__hours").get_text(strip=True),
        "term": text_only(b.select_one("span.detail-typically_offered")),
        "req_blob": prereq_el.get_text(" ", strip=True) if prereq_el else None,
        "linked_codes": [a.get("title") for a in (prereq_el.select("a.bubblelink") if prereq_el else [])],
        "description": desc_el.get_text(" ", strip=True) if desc_el else None,
        "source_file": source,
    }


def main():
    rows = []
    for path in sorted(RAW.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for b in soup.select("div.courseblock"):
            rows.append(extract_block(b, path.name))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    print(f"{len(rows)} classes -> {OUT}")


if __name__ == "__main__":
    main()
