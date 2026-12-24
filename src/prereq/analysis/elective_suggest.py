"""Electives like your courses: TF-IDF similarity between elective candidates and the courses a student lists, the
table the planner uses, and an offline evaluation by a proxy.

Text and similarity: prereq.analysis.embed_mapping's cleaned semester texts (load_data: Formerly/Replaced,
cross-listing, requisite and credit-exclusion sentences dropped, then every course code), its text_of and cosine, and
the TF-IDF settings it chose on its own validation half (data/processed/embed_mapping.json, validation.choices.tfidf),
fitted on every semester course as there. Nothing is tuned here, and embed_mapping's files are only read.

Scope, for the 8 planner majors (programs.json):
  candidates  every course of a kept elective group (flagged `elective`, no "External" in the label, as in
              prereq.analysis.polyratings), of the major or of any concentration, plus every concentration's required
              courses outside the major core (the major's pool);
  core        every course of the major's own groups that are not electives (required and choose-one groups, the
              core and the general curriculum; not a concentration's);
  universe    every course in any group of the 8 majors (the courses a profile can hold).

Rule (the planner's likeSuggestions, the same integers): the profile is the courses the student lists that are not in
the major core, plus the required courses of the chosen concentration outside the core; a candidate's score is the
highest of its similarities to the profile courses (sim1000 / 1000; PLANNER_RULE, re-chosen on validation after the
core was widened to the choose-one groups); the top 5 of the major's pool, without courses taken,
planned or in the core, score above 0, ties by course code; "Similar to" names the two profile courses most similar
to it (above 0). An empty profile gives no suggestions.

Evaluation (a proxy; no ground truth for a good suggestion): for each concentration (CS, CPE, ME and EE have them;
EE's have no target), its own courses are the targets: its required courses outside the core, plus the courses its
elective groups list that no other concentration of the major and not the general curriculum lists. Leave one out:
the profile is the concentration's other targets (interest profile) or the core plus them; the held-out course is
ranked among the major's pool minus the profile and the core. Six variants: those two profiles x the mean, the max
or the mean of the top 3 similarities. Baselines: random order, and popularity (how many of the major's other
concentrations list the candidate). Ties are broken at random, averaged over N_SHUF seeded shuffles. The instances
are split once (SEED), by major, into validation and test halves; the variant is chosen on validation MRR (the first
in VARIANTS wins a tie); every reported number is on the test half, with 95% percentile bootstrap CIs (N_BOOT) for
all majors together.

Run from the repo root:
    PYTHONPATH=src python -m prereq.analysis.elective_suggest

Reads:  data/processed/programs.json, data/processed/embed_mapping.json, embed_mapping's inputs
Writes: data/processed/elective_suggest.json, web/elective_similarity_data.js, docs/analysis/elective_suggest.md
"""
import json
import random
import re
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from prereq.analysis.embed_mapping import CODE, cosine, load_data, text_of

PROGRAMS = Path("data/processed/programs.json")
EMBED = Path("data/processed/embed_mapping.json")
OUT = Path("data/processed/elective_suggest.json")
OUT_WEB = Path("web/elective_similarity_data.js")
DOC = Path("docs/analysis/elective_suggest.md")

MAJORS = ["CS", "SE", "CPE", "EE", "ME", "MATH", "STAT", "PHYS"]
SEED = 2026
N_SHUF = 1000
N_BOOT = 10000
TOP = 5
SIMILAR = 2
EXTERNAL_RE = re.compile(r"external", re.I)
PROFILES = ["interest", "core+concentration"]
AGGS = ["mean", "max", "top3"]
VARIANTS = [f"{p}/{a}" for p in PROFILES for a in AGGS]
PLANNER_RULE = "interest/max"       # the rule the planner runs: the validation choice (a test checks they agree)
METRICS = ["mrr", "hit5", "hit10"]
SPARSE = [50, 100]          # export alternatives: keep sim1000 above these (validation only)


# ---------------------------------------------------------------- data

def settings():
    return json.loads(EMBED.read_text(encoding="utf-8"))["validation"]["choices"]["tfidf"]


def similarity(semester, cfg):
    """(ids, cosine matrix) over every semester course, the diagonal 0."""
    ids = sorted(semester)
    v = TfidfVectorizer(analyzer=cfg["analyzer"], ngram_range=tuple(cfg["ngram"]), sublinear_tf=cfg["sublinear"],
                        stop_words=cfg["stop_words"], min_df=cfg["min_df"], lowercase=True)
    texts = [text_of(semester[c], cfg["field"]) for c in ids]
    S = cosine(*(2 * [v.fit_transform(texts)]))
    np.fill_diagonal(S, 0.0)
    return ids, S, texts


def kept(g):
    return bool(g.get("elective")) and not EXTERNAL_RE.search(g.get("label") or "")


def scope(programs, canon, known):
    """Per major: core, pool, the concentrations' required courses outside the core, and (for the evaluation) each
    concentration's targets and the courses each concentration lists. Only courses with a text (`known`)."""
    codes = lambda g: {canon(x) for o in g["options"] for x in o}
    out = {}
    for major in MAJORS:
        m = programs[major]
        concs = m.get("concentrations", [])
        core = set().union(set(), *[codes(g) for g in m["groups"]
                                    if g["kind"] in ("required", "choose") and not g.get("elective")])
        general = set().union(set(), *[codes(g) for g in m["groups"] if g.get("source") == "general curriculum"])
        elective = set().union(set(), *[codes(g) for g in m["groups"] + [g for c in concs for g in c["groups"]] if kept(g)])
        universe = set().union(set(), *[codes(g) for g in m["groups"] + [g for c in concs for g in c["groups"]]])
        listed = {c["key"]: set().union(set(), *[codes(g) for g in c["groups"]]) for c in concs}
        required, targets = {}, {}
        for c in concs:
            req = set().union(set(), *[codes(g) for g in c["groups"] if g["kind"] == "required" and not g.get("elective")])
            required[c["key"]] = sorted(x for x in req - core if x in known)
            others = set().union(set(), *[v for k, v in listed.items() if k != c["key"]])
            own = set().union(set(), *[codes(g) for g in c["groups"] if g.get("elective")]) - others - general - core
            targets[c["key"]] = sorted(x for x in (req - core) | own if x in known)
        pool = sorted(x for x in elective | set().union(set(), *map(set, required.values())) if x in known)
        out[major] = {"core": sorted(x for x in core if x in known), "pool": pool, "required": required,
                      "targets": targets, "universe": sorted(x for x in universe if x in known),
                      "popularity": {k: {x: sum(x in v for kk, v in listed.items() if kk != k) for x in pool}
                                     for k in listed}}
    return out


def table(S, idx, sc):
    """sim1000: round(1000 x cosine) between every candidate (any major's pool) and every universe course."""
    cands = sorted(set().union(*[set(x["pool"]) for x in sc.values()]))
    courses = sorted(set().union(*[set(x["universe"]) for x in sc.values()]) | set(cands))
    M = np.rint(S[np.ix_([idx[c] for c in cands], [idx[u] for u in courses])] * 1000).astype(int)
    return {"electives": cands, "courses": courses, "sim1000": M.tolist()}


# ---------------------------------------------------------------- the rule (as the planner runs it)

def profile_of(data, major, conc, courses):
    """The planner's likeProfile: listed courses outside the major core (those in the table), plus the chosen
    concentration's required courses outside the core; unknown: listed courses outside the core not in the table."""
    core, known = set(data["core"].get(major, [])), set(data["courses"])
    listed = [c for c in courses if c not in core]
    req = (data["required"].get(major) or {}).get(conc, []) if conc else []
    return {"profile": sorted({c for c in listed if c in known} | set(req)),
            "unknown": sorted(c for c in listed if c not in known)}


def suggest(tab, profile, pool, exclude, top=TOP, similar=SIMILAR):
    """The planner's likeSuggestions on the exported table: the highest sim1000 over the profile, an integer, so
    Python and JS rank identically."""
    col = {c: j for j, c in enumerate(tab["courses"])}
    row = {c: i for i, c in enumerate(tab["electives"])}
    prof = sorted({p for p in profile if p in col})
    if not prof:
        return []
    out = []
    for e in pool:
        if e in exclude or e in prof or e not in row:
            continue
        sims = [(tab["sim1000"][row[e]][col[p]], p) for p in prof]
        best = max(s for s, _ in sims)
        if best <= 0:
            continue
        near = [p for s, p in sorted(sims, key=lambda x: (-x[0], x[1])) if s > 0][:similar]
        out.append({"code": e, "best": best, "score": best / 1000, "similar": near})
    out.sort(key=lambda x: (-x["best"], x["code"]))
    return out[:top]


# ---------------------------------------------------------------- evaluation

def aggregate(S, idx, agg, cand, profile):
    if not profile:
        return np.zeros(len(cand))                      # nothing to compare with: every candidate ties
    sims = S[np.ix_([idx[c] for c in cand], [idx[p] for p in profile])]
    if agg == "mean":
        return sims.mean(axis=1)
    if agg == "max":
        return sims.max(axis=1)
    return -np.sort(-sims, axis=1)[:, :min(3, sims.shape[1])].mean(axis=1)


def rank_scores(scores, cand, target, rng):
    """(1 / rank, hit@5, hit@10) of the target, ties broken at random and averaged over N_SHUF shuffles."""
    t = scores[cand.index(target)]
    better = int(np.sum(scores > t))
    tied = int(np.sum(scores == t)) - 1
    ranks = [better + 1] if tied == 0 else [better + 1 + rng.randint(0, tied) for _ in range(N_SHUF)]
    return (float(np.mean([1 / r for r in ranks])), float(np.mean([r <= 5 for r in ranks])),
            float(np.mean([r <= 10 for r in ranks])))


def instances(sc):
    out = []
    for major in MAJORS:
        for conc, ts in sc[major]["targets"].items():
            for t in ts:
                out.append((major, conc, t))
    return out


def split(inst):
    rng, val, test = random.Random(SEED), [], []
    for major in MAJORS:
        mine = [i for i in inst if i[0] == major]
        rng.shuffle(mine)
        val += mine[:len(mine) // 2]
        test += mine[len(mine) // 2:]
    return val, test


def per_instance(S, idx, sc, inst, method):
    """Rows of (1/rank, hit5, hit10) for a variant ("interest/mean", ...), "popular" or "random"."""
    rows = []
    rng = random.Random(SEED)
    for major, conc, target in inst:
        x = sc[major]
        others = [t for t in x["targets"][conc] if t != target]
        profile = others if method.startswith("interest") else x["core"] + others
        cand = [c for c in x["pool"] if c not in set(profile) | set(x["core"])]
        if method == "random":
            scores = np.zeros(len(cand))
        elif method == "popular":
            scores = np.array([x["popularity"][conc][c] for c in cand], dtype=float)
        else:
            scores = aggregate(S, idx, method.split("/")[1], cand, profile)
        rows.append(rank_scores(scores, cand, target, rng))
    return np.array(rows).reshape(-1, 3)


def summary(rows):
    return {"n": len(rows), **{k: round(float(rows[:, i].mean()), 3) if len(rows) else None
                               for i, k in enumerate(METRICS)}}


def boot(values):
    rng = np.random.default_rng(SEED)
    v = values[rng.integers(0, len(values), size=(N_BOOT, len(values)))].mean(axis=1)
    return [round(float(np.percentile(v, 2.5)), 3), round(float(np.percentile(v, 97.5)), 3)]


def evaluate(S, idx, sc, tab, sizes):
    inst = instances(sc)
    val, test = split(inst)
    valid = {v: summary(per_instance(S, idx, sc, val, v)) for v in VARIANTS}
    chosen = max(VARIANTS, key=lambda v: (valid[v]["mrr"], -VARIANTS.index(v)))
    methods = VARIANTS + ["popular", "random"]
    per_major = {}
    for major in [m for m in MAJORS if any(sc[m]["targets"].values())] + ["all"]:     # EE: concentrations, no target
        mine = [i for i in test if major == "all" or i[0] == major]
        per_major[major] = {meth: summary(per_instance(S, idx, sc, mine, meth)) for meth in methods}
    rule = PLANNER_RULE
    rows = {meth: per_instance(S, idx, sc, test, meth) for meth in dict.fromkeys([rule, chosen, "popular", "random"])}
    ci = {meth: {k: boot(r[:, i]) for i, k in enumerate(METRICS)} for meth, r in rows.items()}
    others = [b for b in dict.fromkeys([chosen, "interest/mean", "random", "popular"]) if b != rule]
    rows.update({b: per_instance(S, idx, sc, test, b) for b in others if b not in rows})
    diff = {f"{rule} - {b}": boot(rows[rule][:, 0] - rows[b][:, 0]) for b in others}
    ci = {meth: {k: boot(r[:, i]) for i, k in enumerate(METRICS)} for meth, r in rows.items()}
    # Core only (no concentration courses in the profile), for the empty-profile rule.
    core_only = {}
    for meth in ["core+concentration/mean", "random"]:
        r = []
        rng = random.Random(SEED)
        for major, conc, target in test:
            x = sc[major]
            cand = [c for c in x["pool"] if c not in set(x["core"])]
            scores = (np.zeros(len(cand)) if meth == "random"
                      else aggregate(S, idx, "mean", cand, x["core"]))
            r.append(rank_scores(scores, cand, target, rng))
        core_only[meth] = summary(np.array(r))
    # The exported table (rounded to thousandths) and sparse alternatives, on validation; the table also on test.
    col = {c: j for j, c in enumerate(tab["courses"])}
    row = {c: i for i, c in enumerate(tab["electives"])}
    M = np.array(tab["sim1000"])
    exported = {}
    for thr in [None] + SPARSE:
        T = np.zeros_like(S)
        keep = M if thr is None else np.where(M > thr, M, 0)
        T[np.ix_([idx[c] for c in tab["electives"]], [idx[u] for u in tab["courses"]])] = keep / 1000
        name = "table" if thr is None else f"above {thr / 1000:.2f}"
        exported[name] = {"validation": summary(per_instance(T, idx, sc, val, rule))}
        if thr is None:
            exported[name]["test"] = summary(per_instance(T, idx, sc, test, rule))
        else:
            nz = {e: {u: int(keep[row[e], col[u]]) for u in tab["courses"] if keep[row[e], col[u]]}
                  for e in tab["electives"]}
            exported[name]["bytes"] = len(json.dumps(nz, separators=(",", ":")))
    return {"instances": {"all": len(inst), "validation": len(val), "test": len(test),
                          "per_major": {m: sum(i[0] == m for i in inst) for m in MAJORS}},
            "validation": valid, "chosen": chosen, "planner_rule": rule, "test": per_major, "test_ci": ci, "test_diff_mrr": diff,
            "core_only_test": core_only, "export": {**exported, "full validation": valid[rule]},
            "sizes": sizes}


# ---------------------------------------------------------------- outputs

def build():
    cfg = settings()
    data = load_data()
    semester, alias = data["semester"], data["alias"]
    ids, S, texts = similarity(semester, cfg)
    idx = {c: i for i, c in enumerate(ids)}
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    sc = scope(programs, lambda c: alias.get(c, c), set(ids))
    tab = table(S, idx, sc)
    web = web_js(tab, sc)
    sizes = {"electives": len(tab["electives"]), "courses": len(tab["courses"]), "web_bytes": len(web.encode("utf-8"))}
    ev = evaluate(S, idx, sc, tab, sizes)
    example = {}
    x = sc["CS"]
    key = "artificial-intelligence-and-machine-learning"
    profile = x["required"][key]
    example = {"major": "CS", "concentration": key, "profile": profile,
               "top": [dict(s, title=semester[s["code"]]["title"])
                       for s in suggest(tab, profile, x["pool"], set(x["core"]) | set(profile))]}
    res = {"meta": {"tfidf": cfg, "source": str(EMBED), "texts": len(ids),
                    "codes_left_in_texts": sum(bool(CODE.search(t)) for t in texts),
                    "rule": "profile = listed courses outside the major core + the concentration's required courses "
                            "outside the core; score = the highest sim1000 / 1000 over the profile; top 5 of the "
                            "major's pool without taken, planned and core courses, score above 0, ties by code",
                    "seed": SEED, "n_shuf": N_SHUF, "n_boot": N_BOOT},
           "scope": {m: {"core": len(sc[m]["core"]), "pool": len(sc[m]["pool"]),
                         "targets": {k: len(v) for k, v in sc[m]["targets"].items()}} for m in MAJORS},
           "evaluation": ev, "example": example}
    return res, web


def web_js(tab, sc):
    data = {"electives": tab["electives"], "courses": tab["courses"], "sim1000": tab["sim1000"],
            "pool": {m: sc[m]["pool"] for m in MAJORS}, "core": {m: sc[m]["core"] for m in MAJORS},
            "required": {m: sc[m]["required"] for m in MAJORS}}
    return ("// Elective similarity for \"Electives like your courses\": round(1000 x TF-IDF cosine) of catalog descriptions.\n"
            "// Generated by prereq.analysis.elective_suggest; do not edit. Loaded only when the section is opened.\n"
            "window.ELECTIVE_SIMILARITY = " + json.dumps(data, separators=(",", ":"), sort_keys=True) + ";\n")


def dump(res):
    return json.dumps(res, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def f3(x):
    return "-" if x is None else f"{x:.3f}"


def report(res):
    res = json.loads(dump(res))
    ev, m = res["evaluation"], res["meta"]
    t = m["tfidf"]
    ch, rule = ev["chosen"], ev["planner_rule"]
    L = ["# Electives like your courses: TF-IDF similarity and an offline evaluation", "",
         "Generated by `prereq.analysis.elective_suggest`; do not edit by hand.", "",
         "## Method", "",
         f"Texts: `prereq.analysis.embed_mapping`'s cleaned semester descriptions ({m['texts']:,} courses; "
         "Formerly/Replaced, cross-listing, requisite and credit-exclusion sentences dropped, then every course code; "
         f"{m['codes_left_in_texts']} texts still contain a code). TF-IDF settings read from `{m['source']}` "
         f"(chosen there on its own validation half, for quarter-to-semester matching): field `{t['field']}`, analyzer "
         f"`{t['analyzer']}`, n-grams {t['ngram'][0]}-{t['ngram'][1]}, sublinear tf {t['sublinear']}, stop words "
         f"{t['stop_words']}, min_df {t['min_df']}. Nothing is tuned here.", "",
         f"Rule: {m['rule']}. \"Similar to\" names the two profile courses most similar to a suggestion. An empty "
         "profile gives no suggestions.", "",
         "## Evaluation (a proxy)", "",
         "There is no ground truth for a good suggestion. Proxy: for each concentration, its own courses are the "
         "targets (its required courses outside the core, plus the courses its elective groups list that no other "
         "concentration of the major and not the general curriculum lists). Leave one out: the profile is the "
         "concentration's other targets (`interest`) or the core plus them (`core+concentration`); the held-out course "
         "is ranked among the major's pool minus the profile and the core. Aggregations: the mean, the max, or the mean "
         "of the top 3 similarities. Baselines: random order, and popularity (how many of the major's other "
         f"concentrations list the candidate). Ties are broken at random ({m['n_shuf']:,} seeded shuffles). The "
         f"instances are split once (seed {m['seed']}), by major, into validation and test halves; the variant is "
         "chosen on validation MRR, and every number below is on the test half.", "",
         "Instances per major: " + ", ".join(f"{k} {v}" for k, v in ev["instances"]["per_major"].items() if v) +
         f" ({ev['instances']['validation']} validation, {ev['instances']['test']} test). CS, CPE, ME and EE have "
         "concentrations in `programs.json`. EE's two have no target: every course they list is also in a General "
         "Curriculum list, and they have no required group outside the core (Power's EE 4406 or EE 4410 is a "
         "choice). The other majors have no concentration; none of these can be evaluated this way.", "",
         "Pools: " + "; ".join(f"{k} {v['pool']} candidates, core {v['core']}" for k, v in res["scope"].items()) + ".",
         "", "Validation MRR: " + ", ".join(f"`{k}` {f3(v['mrr'])}" for k, v in ev["validation"].items()) +
         f". Chosen on validation: `{ch}`; the planner runs `{rule}`. The rule was chosen again on validation after "
         "the major core was widened from the required groups to every non-elective group (required and choose-one): "
         "with the narrower core, validation had chosen `interest/mean`. On test the MRR difference "
         f"`{rule}` - `interest/mean` has the 95% interval [{ev['test_diff_mrr'][f'{rule} - interest/mean'][0]:.3f}, "
         f"{ev['test_diff_mrr'][f'{rule} - interest/mean'][1]:.3f}]: within noise. The planner's rule is in bold.", "",
         "### Test", "",
         "| Major | Method | n | MRR | hit@5 | hit@10 |", "|---|---|---|---|---|---|"]
    for major, x in ev["test"].items():
        for meth, s in x.items():
            L.append(f"| {major} | {'**' + meth + '**' if meth == rule else meth} | {s['n']} | {f3(s['mrr'])} | "
                     f"{f3(s['hit5'])} | {f3(s['hit10'])} |")
    ci = ev["test_ci"]
    L += ["", f"95% bootstrap CIs, all majors ({m['n_boot']:,} resamples of test instances): " + "; ".join(
        f"`{meth}` " + ", ".join(f"{k} [{a:.3f}, {b:.3f}]" for k, (a, b) in v.items()) for meth, v in ci.items()) + ". "
        "Differences in MRR: " + "; ".join(f"{k} [{a:.3f}, {b:.3f}]" for k, (a, b) in ev["test_diff_mrr"].items()) + ".",
          "", "Core only (the profile is the major core, no concentration courses; the same ranking for every "
          "concentration): " + "; ".join(f"`{k}` MRR {f3(v['mrr'])}, hit@5 {f3(v['hit5'])}" for k, v in
                                       ev["core_only_test"].items()) + ". So a profile with no courses beyond the core "
          "gives no suggestions.", "",
          "### Weaknesses", "",
          "- The proxy measures whether a concentration's courses resemble each other in catalog wording, not whether "
          "a student would like a suggestion; no student outcome or preference data is used.",
          "- Real profiles (the courses a student lists) are noisier than a concentration's list.",
          "- The popularity baseline is weak by construction: the elective-group targets are, by definition, listed "
          "by no other concentration.",
          f"- Small samples: CS has {ev['test']['CS'][rule]['n']} test instances, CPE {ev['test']['CPE'][rule]['n']}, "
          f"ME {ev['test']['ME'][rule]['n']}; a concentration with one target has an empty profile and ranks at "
          f"random. The ME pool is small ({res['scope']['ME']['pool']} candidates), which makes ME easier.",
          "- 5 of the 8 majors are not evaluated: SE, MATH, STAT and PHYS have no concentration, and EE's two have "
          "no target.",
          "- The TF-IDF settings were chosen for course equivalence (a quarter course and its semester successor), "
          "not for topical similarity between different courses.",
          "- With the max, one profile course can carry a suggestion on its own: an off-topic listed course pulls "
          "suggestions toward it.", "",
          "## The planner's table", ""]
    sz, ex = ev["sizes"], ev["export"]
    L += [f"`web/elective_similarity_data.js`: round(1000 x cosine) between {sz['electives']} candidates (every "
          f"major's pool) and {sz['courses']} courses (every course in a group of the 8 majors), "
          f"{sz['web_bytes']:,} bytes, loaded only when the section is opened. A listed course outside the "
          f"{sz['courses']} is not in the profile.", "",
          f"Rounding to thousandths: `{rule}` with the table, validation MRR {f3(ex['table']['validation']['mrr'])} "
          f"(unrounded {f3(ex['full validation']['mrr'])}), test MRR {f3(ex['table']['test']['mrr'])}. Sparse "
          "alternatives (validation): " + "; ".join(f"{k}: {v['bytes']:,} bytes as JSON, MRR {f3(v['validation']['mrr'])}"
                                                     for k, v in ex.items() if k.startswith("above")) + ".", "",
          f"Example (CS, {res['example']['concentration']}, profile {', '.join(res['example']['profile'])}):", ""]
    L += [f"- {s['code']} {s['title']} ({s['score']:.3f}); similar to {', '.join(s['similar'])}" for s in res["example"]["top"]]
    L.append("")
    return "\n".join(L)


def main():
    res, web = build()
    OUT.write_text(dump(res), encoding="utf-8")
    OUT_WEB.write_text(web, encoding="utf-8")
    DOC.write_text(report(res), encoding="utf-8")
    print(f"chosen {res['evaluation']['chosen']}; {res['evaluation']['sizes']} -> {OUT}, {OUT_WEB}, {DOC}")


if __name__ == "__main__":
    main()
