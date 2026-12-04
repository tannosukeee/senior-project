"""Write the results report, docs/report/results.md, from the analysis JSON files.

Reads data/processed/{simulation,predict,explain,gnn}.json (written by prereq.analysis.simulate, predict,
explain and gnn) and writes the content the old results web page showed, in the same order and numbering:
the headline figures, Figure 1 (as a table), Tables 1 to 4, the next-term advice for every major, and Method.
Every figure comes from those files or from the analysis code's own constants; none is typed here.
The few presentation thresholds below are named and their values are stated in the report text.
Numbers are formatted as the page formatted them (JavaScript Math.round and toFixed); NaN prints "n/a".

Run: PYTHONPATH=src python -m prereq.report.results
"""
import json
import math
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from prereq.analysis.predict import FOLDS
from prereq.analysis.simulate import NOMINAL_TERMS

PROCESSED = Path("data/processed")
OUT = Path("docs/report/results.md")

# Presentation rules carried over from the results page; each value is stated where it is used.
HIGHLIGHT_GAIN = 0.02   # Table 1: a major whose AUC gain from structure is this or more is in bold
CLOSE_TO_ZERO = 0.001   # Table 2 lead: an AUC drop smaller than this (either sign) is "close to zero"
WAIT_COST = 0.02        # advice: marked when waiting one term raises predicted risk by this or more
GNN_ORDER = ["F", "D", "E", "C", "B", "A"]          # Table 3 row order
GNN_PANEL = ["D", "E", "F"]                         # the three models shown side by side
COMPARISONS = [("D - B", "GNN vs boosted trees, hand-crafted features"),
               ("D - F", "GNN vs logistic regression, hand-crafted features"),
               ("D - E", "GNN vs the same network without edges"),
               ("F - B", "Logistic regression vs boosted trees, same features")]
STRUCTURAL = [("remaining_float", "Remaining float"), ("critical_done_frac", "Critical courses done"),
              ("dominator_depth", "Dominator depth"), ("blocked_downstream", "Courses blocked downstream")]
FEATURE_NAMES = dict(STRUCTURAL + [("gpa", "GPA"), ("units_earned", "Units earned"), ("courses_passed", "Courses passed"),
                                   ("courses_failed", "Courses failed"), ("failed_units", "Failed units"),
                                   ("retakes_pending", "Retakes pending"), ("standing", "Class standing"),
                                   ("last_load", "Last term’s load")])
SEASON = {"F": "Fall", "SP": "Spring", "SU": "Summer"}
RERUN = "Run the analysis, then `PYTHONPATH=src python -m prereq.report.results`."


# ---- formatting, as the page did it ----
def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def fixed(x, places):
    """JavaScript Number.prototype.toFixed: round half up on the exact binary value."""
    if not _num(x):
        return "n/a"
    q = Decimal(x).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return f"{q:.{places}f}"


def pct(x):
    """JavaScript `${Math.round(x * 100)}%`."""
    return f"{math.floor(x * 100 + 0.5)}%" if _num(x) else "n/a"


def f3(x):
    return fixed(x, 3)


def signed(x):
    if not _num(x):
        return "n/a"
    return ("+" if x >= 0 else "−") + fixed(abs(x), 3)


def pval(p):
    if not _num(p):
        return "n/a"
    return "<0.001" if p < 0.001 else fixed(p, 3)


def cap(s):
    return s[:1].upper() + s[1:]


def table(head, rows, right=()):
    """A Markdown table; columns whose index is in `right` are right-aligned."""
    align = ["---:" if i in right else "---" for i in range(len(head))]
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join(align) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def read(name, processed):
    path = processed / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def missing(what):
    return f"No {what} results yet. {RERUN}"


# ---- sections ----
def simulation_section(sim):
    out = ["## Degree length", ""]
    if not sim:
        return out + [missing("simulation"), ""]
    rows = list(sim["results"].items())
    by_on_time = sorted(rows, key=lambda mr: mr[1]["on_time"])
    lo, hi = by_on_time[0][1], by_on_time[-1][1]
    out += [f"With failures and real offerings, the share finishing on time ranges from {pct(lo['on_time'])} in "
            f"{lo['name']} to {pct(hi['on_time'])} in {hi['name']}.", ""]

    keys = list(dict.fromkeys(k for _, r in rows for k in r["distribution"]))
    plain = [int(k) for k in keys if not k.startswith(">")]
    cols = [str(t) for t in range(min(plain), max(plain) + 1)] + [k for k in keys if k.startswith(">")]
    term_of = lambda k: int(k[1:]) + 1 if k.startswith(">") else int(k)
    label = lambda k: f"{term_of(k)}+" if k.startswith(">") else k
    head = ["Major", "Planned"] + [label(k) + ("" if term_of(k) <= NOMINAL_TERMS else " (late)") for k in cols] \
        + ["Mean terms", "On time", "Within 10"]
    body = []
    for _, r in rows:
        total = sum(r["distribution"].values())
        cells = []
        for k in cols:
            c = r["distribution"].get(k, 0)
            cells.append(f"{c} ({pct(c / total)})" if c else "")
        body.append([r["name"], r["deterministic_terms"], *cells, fixed(r["mean_terms"], 2), pct(r["on_time"]), pct(r["within_10"])])
    out += ["**Figure 1.** Terms to graduate by major: students per number of terms (share of the cohort). "
            f"On time means {NOMINAL_TERMS} regular terms or fewer; columns marked (late) are after {NOMINAL_TERMS}. "
            "An empty cell is no students.", "",
            table(head, body, right=set(range(1, len(head)))), ""]
    return out


def predict_section(pred, names):
    out = ["## Predicting late graduation", ""]
    if not pred:
        return out + [missing("prediction"), ""]
    lin, g = pred["per_major"]["linear"], pred["structure_gain"]["linear"]["auc"]
    gains = sorted(((m, r["auc_full"] - r["auc_tabular"]) for m, r in lin.items()), key=lambda mg: -mg[1])
    top_m, top_g = gains[0]
    out += [f"Adding the four structural features {'raises' if g[0] >= 0 else 'lowers'} AUC by {signed(g[0])} on average "
            f"and helps in {g[2]} of {g[3]} major-fold pairs. The largest gain is in {names.get(top_m, top_m)} ({signed(top_g)}).", ""]
    body = []
    for m, r in lin.items():
        d = r["auc_full"] - r["auc_tabular"]
        name = names.get(m, m)
        body.append([f"**{name}**" if d >= HIGHLIGHT_GAIN else name, pct(pred["late_by_major"][m]),
                     f3(r["auc_tabular"]), f3(r["auc_full"]), signed(d)])
    out += [f"**Table 1.** AUC by major at the start of semester {pred['snapshot']}. "
            f"Majors in bold gain {fixed(HIGHLIGHT_GAIN, 2)} AUC or more from the structural features.", "",
            table(["Major", "Late", "AUC, tabular", "AUC, + structure", "Gain"], body, right={1, 2, 3, 4}), ""]
    return out


def importance_parts(expl):
    imp = expl["importance"]["linear"]["auc_drop"]
    ranked = sorted(STRUCTURAL, key=lambda kn: -imp[kn[0]][0])
    overall = sorted((k for k in imp if k != "all structure"), key=lambda k: -imp[k][0])[0]
    return imp, ranked, overall


def explain_section(expl):
    out = ["## Feature importance", ""]
    if not expl:
        return out + [missing("feature importance"), ""]
    imp, ranked, _ = importance_parts(expl)
    top = ranked[0][0]
    near = [nm.lower() for k, nm in ranked if abs(imp[k][0]) < CLOSE_TO_ZERO]
    lead = f"Shuffling {ranked[0][1].lower()} costs the most, {signed(imp[top][0])} AUC."
    if near:
        lead += f" {cap(' and '.join(near))} {'are' if len(near) > 1 else 'is'} close to zero"
        lead += f" (a drop under {fixed(CLOSE_TO_ZERO, 3)} either way)."
    out += [lead, ""]
    row = lambda k, nm: [f"**{nm}**" if k == top else nm, signed(imp[k][0]), f"{imp[k][2]}/{imp[k][3]}"]
    body = [row(k, nm) for k, nm in STRUCTURAL] + [row("all structure", "All four together")]
    out += ["**Table 2.** Structural features, AUC lost when each is shuffled. The largest drop is in bold.", "",
            table(["Feature", "AUC drop", "Pairs with a drop"], body, right={1, 2}), ""]
    return out


def advice_section(expl, names):
    out = ["## Next-term advice", "",
           "For sample students in each major: the courses they could take next term, why each one matters, and what "
           "putting it off one term does to their predicted risk of finishing late. "
           f"▲ marks a course where waiting one term raises the predicted risk by {fixed(WAIT_COST * 100, 0)} points or more.", ""]
    if not expl:
        return out + [missing("advising"), ""]
    for m, cases in expl["advice"].items():
        out += [f"### {names.get(m, m)}", ""]
        q = expl["risk_model"].get(m)
        if q:
            out += [f"Risk model for {names.get(m, m)}: logistic regression, cross-validated AUC {f3(q['cv_auc'])}, folds grouped by student.", ""]
        for a in cases:
            out += [f"**{cap(a['student'])}.** Next term {SEASON.get(a['season'], a['season'])}, at least {a['terms_left_min']} "
                    f"terms left, {a['load_units']} units recommended.", ""]
            out += [f"- {'▲ ' if i['risk_skip'] - i['risk_take'] >= WAIT_COST else ''}{i['sentence']}" for i in a["items"]]
            out += [""]
    return out


def gnn_section(gnn):
    out = ["## Graph neural network", ""]
    if not gnn:
        return out + [missing("GNN"), ""]
    s, c = gnn["summary"], gnn["comparisons"]
    negative = gnn["conclusion"].startswith("negative")
    out += ["A graph neural network does no better than logistic regression on the four hand-crafted features."
            if negative else "The graph neural network beats the hand-crafted features.", "",
            f"{cap(gnn['attribution'])}.", ""]
    body = [[f"**{cap(gnn['models'][k])}**" if k == "D" else cap(gnn["models"][k]), f3(s[k]["auc"][0]), f3(s[k]["mae"][0]),
             f"{fixed(float(gnn['seconds'][k]), 1)} s"] for k in GNN_ORDER if k in s]
    out += [f"**Table 3.** Mean AUC over majors, late graduation at the start of semester {gnn['snapshot']}. The graph neural network is in bold.", "",
            table(["Model", "AUC", "MAE, terms", "Training time"], body, right={1, 2, 3}), ""]
    body = [[name, signed(c[k]["auc"]["mean"]), f"{c[k]['auc']['wins']}/{c[k]['auc']['pairs']}", pval(c[k]["auc"]["p"])]
            for k, name in COMPARISONS if k in c]
    out += ["**Table 4.** Paired comparisons over every major and fold.", "",
            table(["Comparison", "AUC difference", "Pairs won", "p, Wilcoxon"], body, right={1, 2, 3}), ""]
    return out


def headline_section(sim, expl, gnn):
    """The figures the page printed large, with the sentences quoted beside them."""
    out = ["## Headline figures", ""]
    if sim:
        rows = sorted(sim["results"].values(), key=lambda r: r["on_time"])
        out += [f"- **{pct(rows[0]['on_time'])}** of {rows[0]['name']} students finish on time; "
                f"**{pct(rows[-1]['on_time'])}** of {rows[-1]['name']} students do.",
                "  > “No slack means almost nobody finishes on time.” (docs/analysis/simulation.md, findings)"]
    if expl:
        imp, ranked, overall = importance_parts(expl)
        top = ranked[0][0]
        line = (f"- **{signed(imp[overall][0])}** AUC lost when {FEATURE_NAMES.get(overall, overall.replace('_', ' '))} is shuffled, "
                f"{imp[overall][2]} of {imp[overall][3]} major-fold pairs. {FEATURE_NAMES[top]}, the strongest structural feature: "
                f"**{signed(imp[top][0])}**.")
        if "all structure" in imp:
            line += f" All four structural features shuffled together: **{signed(imp['all structure'][0])}**."
        out += [line, "  > “Reading the table: a structural feature with a large drop is one the model relies on; a value near zero "
                      "means the model ignores it or gets the same information from another column.” (docs/analysis/explain.md, permutation importance)"]
    if gnn:
        s = gnn["summary"]
        out += ["- AUC: " + ", ".join(f"**{f3(s[k]['auc'][0])}** {gnn['models'][k]}" for k in GNN_PANEL if k in s) + "."]
        if gnn.get("attribution"):
            out += [f"  > “{cap(gnn['attribution'])}.” (docs/analysis/gnn.md, conclusion)"]
    return out + [""]


def method_section(expl):
    repeats = expl["repeats"] if expl else "n/a"
    return ["## Method", "",
            f"**Simulation.** Each major’s cohort runs on the 2026-28 catalog with course failures and real term offerings. "
            f"Planned terms assume every course is passed. On time means {NOMINAL_TERMS} regular terms.", "",
            f"**Prediction.** Logistic regression with {FOLDS}-fold cross-validation inside each major. Tabular features: units, GPA, "
            "failures, standing and load. Structure adds remaining float, critical courses done, dominator depth and courses "
            "blocked downstream.", "",
            f"**Feature importance.** Each feature is shuffled for the held-out students, {repeats} shuffles per fold, mean over "
            "every major and fold. “All four together” shuffles the structural features at once. It is larger than the gain "
            "from adding them in Table 1 because the fitted model is kept: refitting without them recovers part of the "
            "information from units earned.", "",
            "**Next-term advice.** Each major’s risk model is described with its advice above. The planner’s float and "
            "dominance give the reason for each course; the risk model gives the cost of waiting.", "",
            "**Graph neural network.** Table 4 compares two models over every (major, fold) pair: the mean AUC difference, "
            "the pairs the first model wins, and the Wilcoxon signed-rank p. Full report in [docs/analysis/gnn.md](../analysis/gnn.md).", ""]


def render(processed=PROCESSED):
    sim, pred, expl, gnn = (read(n, processed) for n in ("simulation", "predict", "explain", "gnn"))
    names = {m: r["name"] for m, r in sim["results"].items()} if sim else {}
    cohort = f"{sim['options']['cohort']:,}" if sim else "n/a"
    lines = ["# Simulated cohorts, 2026-28 catalog", "",
             "Generated by `prereq.report.results` from data/processed; do not edit by hand.", "",
             f"{cohort} students per major, each taken through the planner’s own prerequisite, offering and load rules. "
             "They are simulated students, not Cal Poly records.", ""]
    lines += headline_section(sim, expl, gnn)
    lines += simulation_section(sim)
    lines += predict_section(pred, names)
    lines += explain_section(expl)
    lines += advice_section(expl, names)
    lines += gnn_section(gnn)
    lines += method_section(expl)
    return "\n".join(lines).rstrip() + "\n"


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
