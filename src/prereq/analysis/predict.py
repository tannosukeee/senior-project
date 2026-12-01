"""Predictive model, version 1: does curriculum structure add anything beyond the usual tabular data?

Data: the simulated cohorts (prereq.analysis.simulate), one snapshot per student taken at the start
of semester SNAPSHOT (default 3, i.e. after the first year).

Evaluation is done INSIDE each major (a model per major, cross-validated), then averaged over majors.
Pooled across majors, "which major" alone already separates late from on-time students (some majors
have no slack at all), and the major is itself a summary of curriculum structure. The question here is
whether a student's own structural position adds information beyond the tabular data of students in the
same major. A pooled "major only" result is reported as context.

Tasks
  regression      terms to degree (students who never finish are counted as MAX_TERMS + 1)
  classification  late = more than 8 semesters

Feature sets
  units only      units earned so far                                  (mandatory baseline)
  GPA only        GPA over required courses                            (mandatory baseline)
  tabular         units, GPA, courses passed/failed, failed units, retakes pending,
                  standing, last load                                  (mandatory baseline)
  structure only  remaining float, critical courses done, dominator depth, downstream blocked
  tabular + structure (full)

Ablation: full minus each structural feature, and tabular plus each structural feature alone.
The contribution of structure is full - tabular, measured on the same cross-validation folds, so each
of the (majors x folds) comparisons is paired; we report the mean difference, its standard deviation,
and in how many of the comparisons structure helped.

Models: a linear model (ridge / logistic regression, standardized inputs) and gradient-boosted trees
(scikit-learn HistGradientBoosting). 5-fold cross-validation, fixed seed.

Run from the repo root (after simulate):
    PYTHONPATH=src python -m prereq.analysis.predict          # snapshot at semester 3
    PYTHONPATH=src python -m prereq.analysis.predict 5        # snapshot at semester 5

Writes: data/processed/predict.json, docs/analysis/predict.md
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import brier_score_loss, mean_absolute_error, mean_squared_error, r2_score, roc_auc_score
from sklearn.model_selection import KFold, StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from prereq.analysis.simulate import FEATURE_NAMES, MAX_TERMS, NOMINAL_TERMS, TABULAR_NAMES

PROGRAMS = Path("data/processed/programs.json")
FEATURES = "data/processed/features_{}.csv"
OUT_JSON = Path("data/processed/predict{}.json")
OUT_MD = Path("docs/analysis/predict{}.md")
SNAPSHOT = 3
FOLDS = 5
SEED = 2026
STRUCT = FEATURE_NAMES


def load(snapshot):
    majors = list(json.loads(PROGRAMS.read_text(encoding="utf-8")))
    rows = []
    for m in majors:
        path = Path(FEATURES.format(m))
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if int(r["term"]) == snapshot:
                    r["major"] = m
                    rows.append(r)
    if not rows:
        sys.exit(f"No snapshot rows at semester {snapshot}: run prereq.analysis.simulate first.")
    present = [m for m in majors if any(r["major"] == m for r in rows)]
    X = {name: np.array([float(r[name]) for r in rows]) for name in STRUCT + TABULAR_NAMES}
    for m in present:
        X[f"major_{m}"] = np.array([1.0 if r["major"] == m else 0.0 for r in rows])
    y_terms = np.array([float(r["terms_to_degree"]) if r["terms_to_degree"] else MAX_TERMS + 1 for r in rows])
    y_late = np.array([int(r["late"]) for r in rows])
    major = np.array([r["major"] for r in rows])
    return X, y_terms, y_late, major, present


def feature_sets():
    tab = list(TABULAR_NAMES)
    sets = {
        "units only": ["units_earned"],
        "GPA only": ["gpa"],
        "tabular": tab,
        "structure only": STRUCT,
        "tabular + structure": tab + STRUCT,
    }
    ablation = {}
    for f in STRUCT:
        ablation[f"full - {f}"] = [c for c in tab + STRUCT if c != f]
        ablation[f"tabular + {f}"] = tab + [f]
    return sets, ablation


def models():
    return {
        "linear": (lambda: make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
                   lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000))),
        "boosted trees": (lambda: HistGradientBoostingRegressor(random_state=SEED),
                          lambda: HistGradientBoostingClassifier(random_state=SEED)),
    }


def folds_for(y_late):
    """Stratified on late/on-time when both classes have enough students, so every fold has both."""
    if min(np.bincount(y_late, minlength=2)) >= FOLDS:
        return list(StratifiedKFold(FOLDS, shuffle=True, random_state=SEED).split(y_late, y_late))
    return list(KFold(FOLDS, shuffle=True, random_state=SEED).split(y_late))


def evaluate(A, y_terms, y_late, folds, make_reg, make_cls):
    out = []
    for train, test in folds:
        pred = make_reg().fit(A[train], y_terms[train]).predict(A[test])
        both = len(set(y_late[train])) == 2
        prob = (make_cls().fit(A[train], y_late[train]).predict_proba(A[test])[:, 1] if both
                else np.full(len(test), y_late[train].mean()))
        two = len(set(y_late[test])) == 2
        out.append({
            "mae": mean_absolute_error(y_terms[test], pred),
            "rmse": mean_squared_error(y_terms[test], pred) ** 0.5,
            "r2": r2_score(y_terms[test], pred),
            "auc": roc_auc_score(y_late[test], prob) if two else float("nan"),
            "brier": brier_score_loss(y_late[test], prob),
        })
    return out


def summary(per_major):
    """Mean over majors of each major's fold-mean, and the spread of those major means."""
    keys = next(iter(per_major.values()))[0].keys()
    res = {}
    for k in keys:
        means = [np.nanmean([f[k] for f in folds]) for folds in per_major.values()]
        means = [x for x in means if not np.isnan(x)]
        res[k] = [round(float(np.mean(means)), 3), round(float(np.std(means)), 3)]
    return res


def paired(a, b, key, higher_better):
    """a - b over every (major, fold) pair where the metric is defined."""
    d = np.array([x[key] - y[key] for m in a for x, y in zip(a[m], b[m])])
    d = d[~np.isnan(d)]
    wins = int(np.sum(d > 0) if higher_better else np.sum(d < 0))
    return [round(float(d.mean()), 3), round(float(d.std()), 3), wins, int(len(d))]


def run(snapshot):
    X, y_terms, y_late, major, present = load(snapshot)
    sets, ablation = feature_sets()
    out = {"snapshot": snapshot, "students": int(len(y_terms)), "late_rate": round(float(y_late.mean()), 3),
           "majors": present, "late_by_major": {m: round(float(y_late[major == m].mean()), 3) for m in present},
           "results": {}, "ablation": {}, "structure_gain": {}, "per_major": {}}

    # Context: pooled over majors, how much does the major alone explain?
    pooled = list(KFold(FOLDS, shuffle=True, random_state=SEED).split(y_late))
    mk = models()["linear"]
    ctx = {}
    for name, cols in {"major only": [f"major_{m}" for m in present],
                       "tabular + major": TABULAR_NAMES + [f"major_{m}" for m in present],
                       "tabular, no major": TABULAR_NAMES}.items():
        A = np.column_stack([X[c] for c in cols])
        ctx[name] = round(float(np.nanmean([f["auc"] for f in evaluate(A, y_terms, y_late, pooled, *mk)])), 3)
    out["pooled_context_auc"] = ctx

    for mname, (mk_reg, mk_cls) in models().items():
        raw = {name: {} for name in list(sets) + list(ablation)}
        for m in present:
            k = np.where(major == m)[0]
            folds = folds_for(y_late[k])
            for name, cols in {**sets, **ablation}.items():
                A = np.column_stack([X[c][k] for c in cols])
                raw[name][m] = evaluate(A, y_terms[k], y_late[k], folds, mk_reg, mk_cls)
        out["results"][mname] = {name: summary(raw[name]) for name in sets}
        full, tab = raw["tabular + structure"], raw["tabular"]
        out["ablation"][mname] = {
            name: {"auc_change": paired(raw[name], full if name.startswith("full") else tab, "auc", True),
                   "mae_change": paired(raw[name], full if name.startswith("full") else tab, "mae", False)}
            for name in ablation}
        out["structure_gain"][mname] = {"auc": paired(full, tab, "auc", True), "mae": paired(full, tab, "mae", False),
                                        "r2": paired(full, tab, "r2", True)}
        out["per_major"][mname] = {
            m: {"auc_tabular": round(float(np.nanmean([f["auc"] for f in tab[m]])), 3),
                "auc_full": round(float(np.nanmean([f["auc"] for f in full[m]])), 3),
                "mae_tabular": round(float(np.mean([f["mae"] for f in tab[m]])), 3),
                "mae_full": round(float(np.mean([f["mae"] for f in full[m]])), 3)}
            for m in present}
        g = out["structure_gain"][mname]
        print(f"{mname}: structure gain  AUC {g['auc']}  MAE {g['mae']}  R2 {g['r2']}")
    return out


def fmt(ms):
    return f"{ms[0]:.3f} ± {ms[1]:.3f}"


def write_report(out):
    s = out["snapshot"]
    ctx = out["pooled_context_auc"]
    L = ["# Predictive model, version 1", "",
         f"Generated by `prereq.analysis.predict`. {out['students']} simulated students in {len(out['majors'])} "
         f"majors, one snapshot each at the start of semester {s}. Late (> {NOMINAL_TERMS} semesters): "
         f"{out['late_rate']:.0%} overall, from {min(out['late_by_major'].values()):.0%} to "
         f"{max(out['late_by_major'].values()):.0%} by major.", "",
         "**Why the evaluation is inside each major.** Pooled over majors, the major alone predicts late "
         f"graduation with AUC {ctx['major only']} (tabular without major: {ctx['tabular, no major']}; with major: "
         f"{ctx['tabular + major']}), because some majors have no slack at all. The major is itself a summary of "
         "curriculum structure. The question here is narrower and harder: among students *in the same major*, does "
         "a student's structural position add information beyond the registrar's tabular data? So every model is "
         f"fit and {FOLDS}-fold cross-validated inside one major, and the tables average over the majors "
         "(mean ± spread across majors). All feature sets use the same folds, so the comparisons are paired.", ""]
    L += ["## Summary", ""]
    for mname, g in out["structure_gain"].items():
        r = out["results"][mname]
        L.append(f"- **{mname.capitalize()}:** units only AUC {r['units only']['auc'][0]:.3f}, GPA only "
                 f"{r['GPA only']['auc'][0]:.3f}, tabular {r['tabular']['auc'][0]:.3f}, tabular + structure "
                 f"{r['tabular + structure']['auc'][0]:.3f}. Adding structure changes AUC by {g['auc'][0]:+.3f} "
                 f"(better in {g['auc'][2]}/{g['auc'][3]} major-folds) and MAE by {g['mae'][0]:+.3f} semesters "
                 f"(better in {g['mae'][2]}/{g['mae'][3]}).")
    L.append("")
    for mname, res in out["results"].items():
        L += [f"## {mname.capitalize()} models", "",
              "| Feature set | Terms to degree: MAE | Terms: R² | Late: AUC | Late: Brier |",
              "|---|---|---|---|---|"]
        for name, r in res.items():
            L.append(f"| {name} | {fmt(r['mae'])} | {fmt(r['r2'])} | {fmt(r['auc'])} | {fmt(r['brier'])} |")
        g = out["structure_gain"][mname]
        L += ["", f"**Contribution of structure (tabular + structure vs. tabular):** AUC {g['auc'][0]:+.3f} "
                  f"(sd {g['auc'][1]}, better in {g['auc'][2]} of {g['auc'][3]} major-folds), MAE {g['mae'][0]:+.3f} "
                  f"semesters (better in {g['mae'][2]} of {g['mae'][3]}), R² {g['r2'][0]:+.3f}.", "",
              "### Ablation", "",
              "Change when one structural feature is removed from the full set, or added alone to the tabular set "
              "(AUC: positive = better; MAE in semesters: negative = better).", "",
              "| Variant | AUC change | MAE change |", "|---|---|---|"]
        for name, a in out["ablation"][mname].items():
            ref = "vs. full" if name.startswith("full") else "vs. tabular"
            L.append(f"| {name} ({ref}) | {a['auc_change'][0]:+.3f} (better in {a['auc_change'][2]}/{a['auc_change'][3]}) | "
                     f"{a['mae_change'][0]:+.3f} (better in {a['mae_change'][2]}/{a['mae_change'][3]}) |")
        L += ["", "Per major:", "",
              "| Major | Late rate | AUC tabular | AUC + structure | MAE tabular | MAE + structure |",
              "|---|---|---|---|---|---|"]
        for m, r in out["per_major"][mname].items():
            L.append(f"| {m} | {out['late_by_major'][m]:.0%} | {r['auc_tabular']:.3f} | {r['auc_full']:.3f} | "
                     f"{r['mae_tabular']:.3f} | {r['mae_full']:.3f} |")
        L.append("")
    L += ["## How to read this, and its limits", "",
          "- The mandatory baselines answer \"does structure add anything a registrar's table does not already "
          "know?\" Units and GPA are the usual early-warning signals; the tabular set adds failures, retakes, "
          "standing and last term's load.",
          "- **The outcomes are simulated from the same curriculum structure the structural features describe.** "
          "A positive gain shows that the features capture information the tabular data does not, inside a model "
          "where structure matters by construction. It does not measure the gain for real students; that needs "
          "real trajectories (the same code runs on a real feature table with the same columns).",
          "- GPA is generated from the same latent ability that drives failures, so it is an honest baseline: "
          "informative, as in real data, not a strawman.",
          "- Majors where almost every student is late (or almost none is) have few students in the minority "
          "class, so their AUC is noisy; the per-major table shows each one.",
          "- Students who never finish (within 16 semesters) are counted as 17 semesters in the regression.",
          f"- Snapshot at semester {s}; run `python -m prereq.analysis.predict 5` for a later snapshot."]
    path = Path(str(OUT_MD).format("" if s == SNAPSHOT else f"_s{s}"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def main():
    snapshot = int(sys.argv[1]) if len(sys.argv) > 1 else SNAPSHOT
    out = run(snapshot)
    jpath = Path(str(OUT_JSON).format("" if snapshot == SNAPSHOT else f"_s{snapshot}"))
    jpath.parent.mkdir(parents=True, exist_ok=True)
    jpath.write_text(json.dumps(out, indent=2), encoding="utf-8")
    mpath = write_report(out)
    print(f"pooled context AUC: {out['pooled_context_auc']}")
    print(f"-> {jpath}, {mpath}")


if __name__ == "__main__":
    main()
