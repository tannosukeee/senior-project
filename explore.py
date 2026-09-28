from bs4 import BeautifulSoup
from pathlib import Path
from collections import Counter

html = Path("data/raw/semester-2026/csc.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")

blocks = soup.select("div.courseblock")
print("Number of classes:", len(blocks))
print("Number of classes has prereq:", len([b for b in blocks if b.select_one("span.detail-prereq")]))
print()

c = Counter()
for b in blocks:
    for tag in b.find_all(True):
        for cls in tag.get("class") or []:
            c[cls] += 1
for cls, n in c.most_common():
    print(f"{n:5}  {cls}")
print()

for b in blocks:
    if b.select_one("span.detail-prereq"):
        print(b.prettify()[:2500])
        break
