"""Quarter to semester mapping by course-description similarity, evaluated against ground truth.

Each quarter course (CSC, MATH; 2022-26 catalog, data/raw/quarter-2025) is matched to semester courses
(2026-28 catalog, data/interim/courses_raw.json) by nearest-neighbour retrieval with cosine similarity.

Ground truth
  formerly  "Formerly X." / "Replaced X." notes in semester descriptions (prereq.graph.quarter.build_mapping):
            content equivalence, the primary truth. A course with several targets is a hit if any is retrieved.
  official  data/processed/official_mapping.json: requirement credit, reported separately.
Cross-listed semester rows ("Crosslisted as CPE/CSC 2050") are one candidate, under the graph's id
(prereq.graph.build.crosslist_aliases); targets are mapped to that id.

Leakage: before any text is used, both catalogs lose every sentence with "Formerly" / "Replaced" / "Replaces",
"Crosslisted as", a prerequisite / corequisite / concurrent / recommended clause, or a list of courses that block
credit ("Credit not available for students who have taken", "Not open to students with credit in", "Credit will
be granted in only one"), then every remaining course code ("CSC 357", "CPE/CSC 2050", "MATH 141, 142, 143").

Methods (cosine similarity over the candidates; pools: all semester courses, and same subject only)
  title      character 3-gram counts of the titles. No settings.
  tfidf      TF-IDF (scikit-learn), fitted on the candidate texts. Field and settings chosen on validation.
  embedding  sentence-transformers all-MiniLM-L6-v2 at REVISION. Field chosen on validation.
Choices: the best validation MRR (pool "all"); the first in grid order wins a tie (simpler settings first).
The quarter courses with any truth are split once (SEED), by subject and by whether they have a formerly
target, into a validation and a test half; every number in the report is on the test half.

Metrics: top-1, top-5 and MRR (reciprocal rank of the best-ranked target, 0 if not in the pool), each with a
95% percentile bootstrap CI (N_BOOT resamples of test courses); paired differences use the same resamples.
Probability on the correct course (inverse-distance weights, the lecture's rule): over the top 5,
d = max(1 - cosine, D_FLOOR), p = (1/d) / sum(1/d); the probability on the correct course is the sum of p over
targets in the top 5 (0 if none).

Run from the repo root:
    PYTHONPATH=src python -m prereq.analysis.embed_mapping

Reads:  data/raw/quarter-2025/*.html, data/interim/courses_raw.json, data/processed/official_mapping.json
Writes: data/processed/embed_mapping.json, docs/analysis/embed_mapping.md
"""
import json
import random
import re
from pathlib import Path

import numpy as np
from bs4 import BeautifulSoup
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer

from prereq.graph.build import crosslist_aliases
from prereq.graph.quarter import build_mapping
from prereq.scrape.extract_quarter import extract_block

QUARTER_DIR = Path("data/raw/quarter-2025")
SEMESTER = Path("data/interim/courses_raw.json")
OFFICIAL = Path("data/processed/official_mapping.json")
OUT = Path("data/processed/embed_mapping.json")
DOC = Path("docs/analysis/embed_mapping.md")

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
SEED = 2026
N_BOOT = 10000
TOP = 5
D_FLOOR = 1e-6
RENAMED = 0.5             # title similarity (character 3-grams) below this: the course was renamed
FIELDS = ["title", "description", "both"]
METHODS = ["title", "tfidf", "embedding"]
POOLS = ["all", "same"]
METRICS = ["top1", "top5", "mrr", "prob"]

# ---------------------------------------------------------------- cleaning

# Sentences dropped whole, by label. The last three only list courses; with the codes removed they would
# leave "Not open to students with credit in or."
DROP = [("formerly", r"\b(?:Formerly|Replaced|Replaces)\b"),
        ("crosslisted", r"Crosslisted as"),
        ("requisite", r"^(?:Prerequisites?|Corequisites?|Concurrent|Recommended)\b"),
        ("credit not available", r"Credit not available for students who have taken"),
        ("not open with credit in", r"Not open to students with credit in"),
        ("credit in only one", r"Credit will be granted in only one")]
DROP = [(label, re.compile(rx, re.I)) for label, rx in DROP]
# A course code: subjects joined by "/" (spaces allowed), a 3- or 4-digit number, then numbers that carry the
# subject forward ("MATH 141, 142, and 143").
CODE = re.compile(r"\b(?:[A-Z]{2,4}\s*/\s*)*[A-Z]{2,4}\s*\d{3,4}[A-Z]?\b"
                  r"(?:(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+)\d{3,4}[A-Z]?\b)*")
LEAK = re.compile(r"\b[A-Z]{2,4}\s*\d{3,4}[A-Z]?\b|\b(?i:formerly|replaced)\b")   # what the test looks for


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(])", text.strip()) if s]


def clean(text, stats=None):
    """The text with leaking sentences and every course code removed."""
    keep = []
    for s in sentences(text or ""):
        label = next((label for label, rx in DROP if rx.search(s)), None)
        if label:
            if stats is not None:
                stats[label] = stats.get(label, 0) + 1
            continue
        keep.append(s)
    out = " ".join(keep)
    if stats is not None:
        stats["codes removed"] = stats.get("codes removed", 0) + len(CODE.findall(out))
    out = CODE.sub("", out)
    out = re.sub(r"\(\s*[,;/]*\s*\)", "", out)              # "( )" left by a removed code
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = re.sub(r"([,;])\1+", r"\1", out)
    return re.sub(r"\s+", " ", out).strip()


# ---------------------------------------------------------------- data

def load_quarter():
    rows = {}
    for path in sorted(QUARTER_DIR.glob("*.html")):
        soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
        for b in soup.select("div.courseblock"):
            r = extract_block(b, path.name)
            if r and r["code"].split()[0] in ("CSC", "MATH"):
                rows.setdefault(r["code"], r)
    return rows


def load_data():
    sem_rows = json.loads(SEMESTER.read_text(encoding="utf-8"))
    alias = crosslist_aliases(sem_rows)
    canon = lambda c: alias.get(c, c)
    quarter = load_quarter()
    stats = {"quarter": {}, "semester": {}}

    cands = {}
    for r in sem_rows:
        c = canon(r["code"])
        if c not in cands:
            cands[c] = {"codes": [], "row": None}
        cands[c]["codes"].append(r["code"])
        if r["code"] == c:
            cands[c]["row"] = r
    semester = {c: {"title": clean(v["row"]["title"], stats["semester"]),
                    "description": clean(v["row"]["description"], stats["semester"]),
                    "subjects": sorted({x.split()[0] for x in v["codes"]}),
                    "codes": sorted(v["codes"])} for c, v in sorted(cands.items())}
    qtexts = {c: {"title": clean(r["title"], stats["quarter"]),
                  "description": clean(r["description"], stats["quarter"])} for c, r in sorted(quarter.items())}

    formerly = {}
    for q, targets in build_mapping(sem_rows).items():
        if q in quarter:
            formerly[q] = sorted({canon(t) for t in targets})
    official_raw = json.loads(OFFICIAL.read_text(encoding="utf-8"))["mapping"]
    official, dropped = {}, []
    for q, targets in official_raw.items():
        if q in quarter and targets:
            ok = sorted({canon(t) for t in targets if canon(t) in semester})
            dropped += [t for t in targets if canon(t) not in semester]
            if ok:
                official[q] = ok
    return {"quarter": qtexts, "semester": semester, "formerly": formerly, "official": official,
            "official_dropped": sorted(dropped), "clean_stats": stats, "alias": alias}


def split(formerly, official):
    """Validation / test halves, by subject and by whether the course has a formerly target."""
    strata = {}
    for q in sorted(set(formerly) | set(official)):
        strata.setdefault((q.split()[0], q in formerly), []).append(q)
    rng, val, test = random.Random(SEED), [], []
    for key in sorted(strata):
        codes = strata[key][:]
        rng.shuffle(codes)
        val += codes[:len(codes) // 2]
        test += codes[len(codes) // 2:]
    return sorted(val), sorted(test)


# ---------------------------------------------------------------- similarity

def text_of(t, field):
    if field == "title":
        return t["title"]
    if field == "description":
        return t["description"]
    return f"{t['title']}. {t['description']}"


def cosine(a, b):
    """Rows of a against rows of b (dense or sparse)."""
    a = a.toarray() if hasattr(a, "toarray") else np.asarray(a, dtype=float)
    b = b.toarray() if hasattr(b, "toarray") else np.asarray(b, dtype=float)
    na = np.linalg.norm(a, axis=1, keepdims=True)
    nb = np.linalg.norm(b, axis=1, keepdims=True)
    return (a / np.where(na == 0, 1, na)) @ (b / np.where(nb == 0, 1, nb)).T


def title_sim(qt, ct):
    v = CountVectorizer(analyzer="char_wb", ngram_range=(3, 3), lowercase=True).fit(list(ct) + list(qt))
    return cosine(v.transform(qt), v.transform(ct))


TFIDF_GRID = (
    [{"field": f, "analyzer": "word", "ngram": [1, n], "sublinear": s, "stop_words": sw, "min_df": md}
     for f in FIELDS for n in (1, 2) for sw in (None, "english") for s in (False, True) for md in (1, 2)]
    + [{"field": f, "analyzer": "char_wb", "ngram": [3, 5], "sublinear": s, "stop_words": None, "min_df": md}
       for f in FIELDS for s in (False, True) for md in (1, 2)])


def tfidf_sim(qt, ct, cfg):
    v = TfidfVectorizer(analyzer=cfg["analyzer"], ngram_range=tuple(cfg["ngram"]), sublinear_tf=cfg["sublinear"],
                        stop_words=cfg["stop_words"], min_df=cfg["min_df"], lowercase=True).fit(ct)
    return cosine(v.transform(qt), v.transform(ct))


_MODEL = None


def model():
    global _MODEL
    if _MODEL is None:
        from sentence_transformers import SentenceTransformer
        _MODEL = SentenceTransformer(MODEL, revision=REVISION, device="cpu")
    return _MODEL


def embed(texts):
    return model().encode(list(texts), batch_size=64, normalize_embeddings=True, convert_to_numpy=True)


def truncated(texts):
    """How many texts are longer than the model reads (max_seq_length word pieces, with [CLS] and [SEP])."""
    m = model()
    return sum(len(m.tokenizer(t)["input_ids"]) > m.max_seq_length for t in texts)


# ---------------------------------------------------------------- retrieval and metrics

def rank_rows(sim, queries, cand_ids, cand_subjects, truth, pool):
    """Per query: the ranked candidate ids (top 5 and best target rank) in the pool."""
    cand_ids = np.asarray(cand_ids)
    out = {}
    for i, q in enumerate(queries):
        if pool == "same":
            mask = np.array([q.split()[0] in s for s in cand_subjects])
        else:
            mask = np.ones(len(cand_ids), bool)
        idx = np.flatnonzero(mask)
        s = sim[i, idx]
        order = idx[np.lexsort((cand_ids[idx], -s))]          # similarity, then id: deterministic ties
        ranked = cand_ids[order]
        sims = sim[i, order]
        targets = truth[q]
        pos = [int(np.flatnonzero(ranked == t)[0]) + 1 for t in targets if t in set(ranked)]
        best = min(pos) if pos else None
        top = [{"code": str(c), "sim": round(float(x), 6)} for c, x in zip(ranked[:TOP], sims[:TOP])]
        out[q] = {"targets": targets, "rank": best, "top": top, "prob": prob_correct(top, targets)}
    return out


def probabilities(sims):
    """Inverse-distance weights over the top 5: d = max(1 - cosine, D_FLOOR), p proportional to 1 / d."""
    w = [1 / max(1 - s, D_FLOOR) for s in sims]
    return [x / sum(w) for x in w]


def prob_correct(top, targets):
    p = probabilities([t["sim"] for t in top])
    return sum(pi for pi, t in zip(p, top) if t["code"] in targets)


def per_course(rows):
    """Arrays of top1, top5, reciprocal rank and probability, in sorted course order."""
    qs = sorted(rows)
    r = [rows[q]["rank"] for q in qs]
    return {"top1": np.array([x == 1 for x in r], float),
            "top5": np.array([x is not None and x <= TOP for x in r], float),
            "mrr": np.array([1 / x if x else 0.0 for x in r]),
            "prob": np.array([rows[q]["prob"] for q in qs])}


def boot_index(n):
    return np.random.default_rng(SEED).integers(0, n, size=(N_BOOT, n))


def summary(values, idx):
    return {"value": round(float(values.mean()), 4),
            "ci": [round(float(np.percentile(values[idx].mean(axis=1), p)), 4) for p in (2.5, 97.5)]}


def mrr_of(rows):
    return float(per_course(rows)["mrr"].mean())


# ---------------------------------------------------------------- error groups

def miss_group(q, row, pool, formerly, title_sims, same_title):
    """First rule that applies, in this order. same_title(t, q, pool): other candidates in the pool with the
    title of target t (a department's generic course: Special Problems, Cooperative Education, ...)."""
    targets = row["targets"]
    if row["rank"] is None:
        return "target in another subject" if pool == "same" else "target not a candidate"
    shared = any(t in v for other, v in formerly.items() if other != q for t in targets)
    if len(targets) > 1 or shared:
        return "restructured sequence"
    if any(same_title(t, q, pool) for t in targets):
        return "generic title shared by other courses"
    if max(title_sims[(q, t)] for t in targets) < RENAMED:
        return "renamed"
    if row["rank"] <= TOP:
        return "near miss (rank 2-5)"
    return "other"


GROUP_ORDER = ["target in another subject", "target not a candidate", "restructured sequence",
               "generic title shared by other courses", "renamed", "near miss (rank 2-5)", "other"]


# ---------------------------------------------------------------- run

def main():
    data = load_data()
    Q, S = data["quarter"], data["semester"]
    formerly, official = data["formerly"], data["official"]
    val, test = split(formerly, official)
    cids = list(S)
    csub = [S[c]["subjects"] for c in cids]
    allq = sorted(set(formerly) | set(official))
    qtext = {f: [text_of(Q[q], f) for q in allq] for f in FIELDS}
    ctext = {f: [text_of(S[c], f) for c in cids] for f in FIELDS}
    row_of = {q: i for i, q in enumerate(allq)}

    def subset(sim, qs):
        return sim[[row_of[q] for q in qs]]

    def rows_for(sim, qs, truth, pool):
        return rank_rows(subset(sim, qs), qs, cids, csub, truth, pool)

    val_f = [q for q in val if q in formerly]
    test_f = [q for q in test if q in formerly]
    test_o = [q for q in test if q in official]

    # validation choices (truth: formerly, pool: all)
    sims, grid = {}, {"tfidf": [], "embedding": []}
    sims["title"] = title_sim(qtext["title"], ctext["title"])
    best = None
    for cfg in TFIDF_GRID:
        sim = tfidf_sim(qtext[cfg["field"]], ctext[cfg["field"]], cfg)
        score = mrr_of(rows_for(sim, val_f, formerly, "all"))
        grid["tfidf"].append({**cfg, "val_mrr": round(score, 4)})
        if best is None or score > best[0]:
            best = (score, cfg, sim)
    sims["tfidf"], tfidf_cfg = best[2], best[1]
    best, emb = None, {}
    for f in FIELDS:
        sim = cosine(embed(qtext[f]), embed(ctext[f]))
        emb[f] = sim
        score = mrr_of(rows_for(sim, val_f, formerly, "all"))
        grid["embedding"].append({"field": f, "val_mrr": round(score, 4)})
        if best is None or score > best[0]:
            best = (score, f)
    emb_field = best[1]
    sims["embedding"] = emb[emb_field]
    choices = {"title": {"field": "title", "analyzer": "char_wb", "ngram": [3, 3], "weights": "counts"},
               "tfidf": tfidf_cfg, "embedding": {"field": emb_field}}
    val_mrr = {"title": round(mrr_of(rows_for(sims["title"], val_f, formerly, "all")), 4),
               "tfidf": max(g["val_mrr"] for g in grid["tfidf"]),
               "embedding": max(g["val_mrr"] for g in grid["embedding"])}

    # test
    tsim = title_sim([Q[q]["title"] for q in allq], [S[c]["title"] for c in cids])
    title_sims = {(q, t): float(tsim[row_of[q], cids.index(t)]) for q in allq
                  for t in formerly.get(q, []) + official.get(q, [])}
    by_title = {}
    for cid in cids:
        by_title.setdefault(S[cid]["title"].lower(), []).append(cid)

    def same_title(t, q, pool):
        return [c for c in by_title[S[t]["title"].lower()]
                if c != t and (pool == "all" or q.split()[0] in S[c]["subjects"])]

    results, diffs, misses = {}, {}, {}
    for truth_name, truth, qs in (("formerly", formerly, test_f), ("official", official, test_o)):
        idx = boot_index(len(qs))
        results[truth_name], diffs[truth_name] = {}, {}
        for pool in POOLS:
            vals, res = {}, {}
            for m in METHODS:
                rows = rows_for(sims[m], qs, truth, pool)
                v = per_course(rows)
                vals[m] = v
                res[m] = {"courses": rows, **{k: summary(v[k], idx) for k in METRICS}}
                if truth_name == "formerly":
                    misses.setdefault(pool, {})[m] = [
                        {"quarter": q, "title": Q[q]["title"], "group": miss_group(q, r, pool, formerly, title_sims, same_title),
                         "targets": [{"code": t, "title": S[t]["title"]} for t in r["targets"]], "rank": r["rank"],
                         "top3": [{**x, "title": S[x["code"]]["title"]} for x in r["top"][:3]]}
                        for q, r in sorted(rows.items()) if r["rank"] != 1]
            results[truth_name][pool] = res
            diffs[truth_name][pool] = {
                f"{a} - {b}": {k: summary(vals[a][k] - vals[b][k], idx) for k in METRICS}
                for a, b in (("embedding", "tfidf"), ("tfidf", "title"), ("embedding", "title"))}

    out = {
        "options": {"model": MODEL, "revision": REVISION, "seed": SEED, "n_boot": N_BOOT, "top": TOP,
                    "d_floor": D_FLOOR, "renamed_below": RENAMED},
        "counts": {
            "quarter_courses": len(Q),
            "quarter_by_subject": {s: sum(q.startswith(s) for q in Q) for s in ("CSC", "MATH")},
            "semester_rows": sum(len(v["codes"]) for v in S.values()),
            "candidates": len(S),
            "same_pool": {s: sum(s in v["subjects"] for v in S.values()) for s in ("CSC", "MATH")},
            "formerly": len(formerly), "formerly_multi_target": sum(len(v) > 1 for v in formerly.values()),
            "no_formerly_target": sorted(set(Q) - set(formerly)),
            "official": len(official), "official_dropped_targets": data["official_dropped"],
            "official_and_formerly": sum(q in formerly for q in official),
            "official_overlap": sum(bool(set(v) & set(formerly.get(q, []))) for q, v in official.items()),
            "validation": len(val), "test": len(test),
            "validation_formerly": len(val_f), "test_formerly": len(test_f),
            "validation_official": sum(q in official for q in val), "test_official": len(test_o),
            "same_pool_unreachable_test": sorted(q for q in test_f if not any(
                q.split()[0] in S[t]["subjects"] for t in formerly[q])),
            "truncated": {f: truncated(qtext[f] + ctext[f]) for f in FIELDS},
        },
        "cleaning": data["clean_stats"],
        "split": {"validation": val, "test": test},
        "validation": {"choices": choices, "val_mrr": val_mrr, "grid": grid},
        "results": results,
        "differences": diffs,
        "misses": misses,
        "miss_groups": {pool: {m: {g: sum(x["group"] == g for x in misses[pool][m]) for g in GROUP_ORDER
                                   if any(x["group"] == g for x in misses[pool][m])}
                               for m in METHODS} for pool in POOLS},
        "texts": {"quarter": {q: Q[q] for q in sorted(Q)},
                  "semester": {c: {"title": S[c]["title"], "description": S[c]["description"]} for c in cids}},
    }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    DOC.write_text(write_md(out), encoding="utf-8")
    print(f"-> {OUT}, {DOC}")


# ---------------------------------------------------------------- report

def fmt(s, pct=True):
    f = (lambda x: f"{100 * x:.1f}%") if pct else (lambda x: f"{x:.3f}")
    return f"{f(s['value'])} [{f(s['ci'][0])}, {f(s['ci'][1])}]"


def fmt_d(s, pct=True):
    f = (lambda x: f"{100 * x:+.1f}") if pct else (lambda x: f"{x:+.3f}")
    return f"{f(s['value'])} [{f(s['ci'][0])}, {f(s['ci'][1])}]"


NAME = {"title": "Title (character 3-grams)", "tfidf": "TF-IDF", "embedding": "Sentence embedding"}
POOL_NAME = {"all": "all semester courses", "same": "same subject only"}


def write_md(r):
    c, o, v = r["counts"], r["options"], r["validation"]
    ch = v["choices"]
    t = ch["tfidf"]
    lines = [
        "# Quarter to semester mapping by course-description similarity",
        "",
        "Generated by `prereq.analysis.embed_mapping` from `data/processed/embed_mapping.json`; every number "
        "below is read from that file.",
        "",
        "## Data",
        "",
        f"- Quarter courses (2022-26 catalog): {c['quarter_courses']} "
        f"(CSC {c['quarter_by_subject']['CSC']}, MATH {c['quarter_by_subject']['MATH']}), each with a description.",
        f"- Semester candidates (2026-28 catalog): {c['candidates']}, from {c['semester_rows']} catalog rows; "
        f"cross-listed rows are one candidate. Same-subject pools: CSC {c['same_pool']['CSC']}, "
        f"MATH {c['same_pool']['MATH']}.",
        f"- Ground truth, content (\"Formerly\" notes): {c['formerly']} quarter courses with a semester target, "
        f"{c['formerly_multi_target']} of them with more than one (a hit on any target counts); "
        f"{len(c['no_formerly_target'])} have none and are not scored.",
        f"- Ground truth, requirement credit (`official_mapping.json`): {c['official']} quarter courses; "
        f"{c['official_and_formerly']} also have a Formerly target, and for {c['official_overlap']} the two share "
        "a target. Reported separately: embeddings measure content, not credit.",
        f"- Split (seed {o['seed']}, by subject and by whether a Formerly target exists): validation "
        f"{c['validation']} courses ({c['validation_formerly']} Formerly, {c['validation_official']} official), "
        f"test {c['test']} ({c['test_formerly']} Formerly, {c['test_official']} official). "
        "Every choice was made on validation; every number below is on test.",
        f"- Texts longer than the model reads (title / description / both): "
        f"{c['truncated']['title']} / {c['truncated']['description']} / {c['truncated']['both']}.",
        "",
        "Leakage: before any text is used, both catalogs lose every sentence with \"Formerly\", \"Replaced\" or "
        "\"Replaces\" (formerly), \"Crosslisted as\" (crosslisted), a prerequisite, corequisite, concurrent or "
        "recommended clause (requisite), or a list of courses that block credit (\"Credit not available for "
        "students who have taken\", \"Not open to students with credit in\", \"Credit will be granted in only "
        "one\"), and then every remaining course code. Sentences and codes removed: "
        + "; ".join(f"{side}: " + ", ".join(f"{k} {n}" for k, n in sorted(r["cleaning"][side].items()))
                  for side in ("quarter", "semester"))
        + ". `tests/test_embed_mapping.py` checks that no processed text contains a course code or \"Formerly\".",
        "",
        "## Methods and validation choices",
        "",
        "Nearest-neighbour retrieval with cosine similarity, over all semester courses and over the "
        "same subject only (a cross-listed course belongs to each of its subjects).",
        "",
        f"- **Title:** character 3-gram counts of the titles; no settings. Validation MRR {v['val_mrr']['title']:.3f}.",
        f"- **TF-IDF** (scikit-learn), fitted on the candidate texts; {len(v['grid']['tfidf'])} settings tried. "
        f"Chosen: field `{t['field']}`, analyzer `{t['analyzer']}`, n-grams {t['ngram'][0]}-{t['ngram'][1]}, "
        f"sublinear tf {t['sublinear']}, stop words {t['stop_words']}, min_df {t['min_df']}. "
        f"Validation MRR {v['val_mrr']['tfidf']:.3f}.",
        f"- **Sentence embedding:** `{o['model']}` at revision `{o['revision']}`. Chosen field: "
        f"`{ch['embedding']['field']}` ("
        + ", ".join(f"{g['field']} {g['val_mrr']:.3f}" for g in v["grid"]["embedding"]) + " validation MRR).",
        "",
        "Choices maximise validation MRR over all semester courses; on a tie the first setting in grid order "
        "(the simpler) wins. Fields: `title`, `description`, or `both` (\"title. description\").",
        "",
        f"## Results on the test half ({c['test_formerly']} courses, Formerly ground truth)",
        "",
        f"95% percentile bootstrap intervals, {o['n_boot']:,} resamples of test courses. Top-5 counts a hit on "
        "any target; MRR uses the best-ranked target. **Probability (inverse-distance weights)**: over the top "
        f"{o['top']}, d = max(1 - cosine similarity, {o['d_floor']:g}) and p is proportional to 1/d, "
        "normalised to sum to 1; the column is the mean probability on the correct course(s), 0 when none is in "
        "the top 5.",
        "",
    ]
    for pool in POOLS:
        lines += [f"### Candidates: {POOL_NAME[pool]}", "",
                  "| Method | Top-1 | Top-5 | MRR | Probability on the correct course |", "|---|---|---|---|---|"]
        for m in METHODS:
            x = r["results"]["formerly"][pool][m]
            lines.append(f"| {NAME[m]} | {fmt(x['top1'])} | {fmt(x['top5'])} | {fmt(x['mrr'], False)} | "
                         f"{fmt(x['prob'], False)} |")
        lines += ["", "Paired differences (same resamples; percentage points for top-1 and top-5):", "",
                  "| Difference | Top-1 | Top-5 | MRR | Probability |", "|---|---|---|---|---|"]
        for k, d in r["differences"]["formerly"][pool].items():
            lines.append(f"| {k} | {fmt_d(d['top1'])} | {fmt_d(d['top5'])} | {fmt_d(d['mrr'], False)} | "
                         f"{fmt_d(d['prob'], False)} |")
        lines.append("")
    if c["same_pool_unreachable_test"]:
        lines += [f"With same-subject candidates, {len(c['same_pool_unreachable_test'])} test courses cannot be "
                  f"matched: their only target is in another subject ({', '.join(c['same_pool_unreachable_test'])}).",
                  ""]
    lines += [f"## Requirement credit (`official_mapping.json`, {c['test_official']} test courses)", "",
              "The same rankings, scored against the official requirement mapping.", "",
              "| Candidates | Method | Top-1 | Top-5 | MRR | Probability |", "|---|---|---|---|---|---|"]
    for pool in POOLS:
        for m in METHODS:
            x = r["results"]["official"][pool][m]
            lines.append(f"| {POOL_NAME[pool]} | {NAME[m]} | {fmt(x['top1'])} | {fmt(x['top5'])} | "
                         f"{fmt(x['mrr'], False)} | {fmt(x['prob'], False)} |")
    lines += ["", "## Error analysis (test, Formerly ground truth)", "",
              "Every test course whose first match is wrong, grouped by the first rule that applies: target in "
              "another subject (same-subject pool only); restructured sequence (several targets, or a target "
              "shared with another quarter course); generic title shared by other courses (another candidate in "
              "the pool has the target's title, e.g. every department's Special Problems); renamed (title similarity to the target below "
              f"{o['renamed_below']}); near miss (target ranked 2-5); other.", "",
              "| Candidates | Method | Misses | " + " | ".join(GROUP_ORDER) + " |",
              "|---|---|---|" + "---|" * len(GROUP_ORDER)]
    for pool in POOLS:
        for m in METHODS:
            g = r["miss_groups"][pool][m]
            lines.append(f"| {POOL_NAME[pool]} | {NAME[m]} | {len(r['misses'][pool][m])} | "
                         + " | ".join(str(g.get(k, 0)) for k in GROUP_ORDER) + " |")
    for pool in POOLS:
        for m in METHODS:
            lines += ["", f"### Misses: {NAME[m]}, {POOL_NAME[pool]}", ""]
            for grp in GROUP_ORDER:
                xs = [x for x in r["misses"][pool][m] if x["group"] == grp]
                if not xs:
                    continue
                lines += [f"**{grp}** ({len(xs)})", "", "| Quarter course | True target(s) | Rank | Top 3 |",
                          "|---|---|---|---|"]
                for x in xs:
                    tg = "; ".join(f"{t['code']} {t['title']}" for t in x["targets"])
                    top = "; ".join(f"{t['code']} {t['title']} ({t['sim']:.2f})" for t in x["top3"])
                    lines.append(f"| {x['quarter']} {x['title']} | {tg} | {x['rank'] or '-'} | {top} |")
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    main()
