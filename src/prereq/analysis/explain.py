"""Explanation and advising: which structural features does the model rely on, and what should a
student take next term?

Part 1. Permutation importance (data: the simulated snapshots used by prereq.analysis.predict)
  Inside each major and each cross-validation fold, the full model (tabular + structure) is fitted on the
  training students. On the held-out students, one feature column is shuffled and the drop in score is
  recorded (AUC for late graduation, MAE for terms to degree). Repeated REPEATS times per fold.
  "All structure" shuffles the four structural columns together (one shared permutation), which measures
  what the model loses without structural information at all, even when the four features overlap.
  Permutation importance only says what THIS fitted model uses. When two features carry the same
  information (remaining float and units earned, for example), the model can lean on either, and each
  one alone looks less important than the pair. The drop-column ablation in predict.md is the
  complementary view.

Part 2. Advising recommendations
  A risk model per major: logistic regression (standardized inputs) on tabular + structure + term,
  trained on every simulated student-term. Its quality is checked with 5-fold cross-validation grouped by
  student, so no student is in both train and test.
  For a student at the start of a term, the planner's own rule picks a load (smallest float first, then
  fewest seasons offered, then most dependents, up to the unit cap). For each course in that load, the
  advisor asks the model: what is the predicted chance of finishing late if this course is put off one
  term (the load is refilled without it) compared with taking it now? Both futures assume the student
  passes what they take. The answer is turned into one sentence, for example
    "Take CSC 3100 next term: zero float, unlocks 6 downstream courses. Putting it off raises the
     predicted chance of finishing late from 12% to 41%."
  "Unlocks N downstream courses" counts the courses still in the student's plan that dominance analysis
  says cannot be reached without this one.

Run from the repo root (after simulate):
    PYTHONPATH=src python -m prereq.analysis.explain          # snapshot at semester 3
    PYTHONPATH=src python -m prereq.analysis.explain 5        # snapshot at semester 5

Writes: data/processed/explain.json, docs/analysis/explain.md
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import mean_absolute_error, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from prereq.analysis.choice import bundles, load_graph
from prereq.analysis.predict import FOLDS, SEED, folds_for, load, models
from prereq.analysis.q2s import transition_only
from prereq.analysis.simulate import (FEATURE_NAMES, FEATURES, FULL_LOAD, GRAPH, LEVELS, NOMINAL_TERMS,
                                      PROGRAMS, TABULAR_NAMES, UNIT_CAP, UNITS_PER_LEVEL, Curriculum,
                                      State, critical_set, seasons_of, units_of)

OUT_JSON = Path("data/processed/explain{}.json")
OUT_MD = Path("docs/analysis/explain{}.md")
REPEATS = 10
SNAPSHOT = 3
RISK_COLS = list(TABULAR_NAMES) + list(FEATURE_NAMES) + ["term"]
SEASON_NAME = {"F": "Fall", "SP": "Spring", "SU": "Summer"}
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


# ---------------------------------------------------------------- part 1: permutation importance

def permutation_drop(score, A, y, groups, rng, repeats=REPEATS):
    """Mean and sd of score(A) - score(A with the columns of each group shuffled together)."""
    base = score(A, y)
    out = {}
    for name, cols in groups.items():
        drops = []
        for _ in range(repeats):
            B = A.copy()
            perm = rng.permutation(len(y))
            B[:, cols] = A[perm][:, cols]
            drops.append(base - score(B, y))
        out[name] = drops
    return out


def run_importance(snapshot):
    X, y_terms, y_late, major, present = load(snapshot)
    cols = list(TABULAR_NAMES) + list(FEATURE_NAMES)
    groups = {c: [cols.index(c)] for c in cols}
    groups["all structure"] = [cols.index(c) for c in FEATURE_NAMES]
    result = {}
    for mname, (mk_reg, mk_cls) in models().items():
        auc_drops = {g: [] for g in groups}
        mae_rises = {g: [] for g in groups}
        per_major = {}
        for m in present:
            k = np.where(major == m)[0]
            A = np.column_stack([X[c][k] for c in cols])
            yl, yt = y_late[k], y_terms[k]
            rng = np.random.default_rng(SEED)
            m_auc = {g: [] for g in groups}
            for train, test in folds_for(yl):
                if len(set(yl[train])) == 2 and len(set(yl[test])) == 2:
                    cls = mk_cls().fit(A[train], yl[train])
                    d = permutation_drop(lambda B, y: roc_auc_score(y, cls.predict_proba(B)[:, 1]),
                                         A[test], yl[test], groups, rng)
                    for g, v in d.items():
                        auc_drops[g].append(float(np.mean(v)))
                        m_auc[g].append(float(np.mean(v)))
                reg = mk_reg().fit(A[train], yt[train])
                # A rise in MAE is a loss, so the "drop" of the negated MAE is the rise in error.
                d = permutation_drop(lambda B, y: -mean_absolute_error(y, reg.predict(B)),
                                     A[test], yt[test], groups, rng)
                for g, v in d.items():
                    mae_rises[g].append(float(np.mean(v)))
            per_major[m] = {g: round(float(np.mean(v)), 4) if v else None for g, v in m_auc.items()}

        def agg(d):
            return {g: [round(float(np.mean(v)), 4), round(float(np.std(v)), 4),
                        int(np.sum(np.array(v) > 0)), len(v)] for g, v in d.items() if v}

        result[mname] = {"auc_drop": agg(auc_drops), "mae_rise": agg(mae_rises), "auc_drop_by_major": per_major}
        s = result[mname]["auc_drop"]
        print(f"{mname}: AUC drop  " + "  ".join(f"{g} {s[g][0]:+.3f}" for g in list(FEATURE_NAMES) + ["all structure"]))
    return result


# ---------------------------------------------------------------- part 2: the risk model

def load_all_terms():
    """Every simulated student-term, per major: the rows the advisor's risk model is trained on."""
    majors = list(json.loads(PROGRAMS.read_text(encoding="utf-8")))
    data = {}
    for m in majors:
        path = Path(FEATURES.format(m))
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            rows = [r for r in csv.DictReader(fh) if int(r["term"]) <= NOMINAL_TERMS]
        A = np.array([[float(r[c]) for c in RISK_COLS] for r in rows])
        y = np.array([int(r["late"]) for r in rows])
        sid = np.array([int(r["student"]) for r in rows])
        data[m] = (A, y, sid)
    return data


def make_risk_model():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000))


def fit_risk_models(data):
    """Fit one model per major; report grouped cross-validated AUC (no student in both train and test)."""
    fitted, quality = {}, {}
    for m, (A, y, sid) in data.items():
        if len(set(y)) < 2:
            continue
        aucs = []
        for train, test in GroupKFold(FOLDS).split(A, y, sid):
            if len(set(y[train])) == 2 and len(set(y[test])) == 2:
                p = make_risk_model().fit(A[train], y[train]).predict_proba(A[test])[:, 1]
                aucs.append(roc_auc_score(y[test], p))
        fitted[m] = make_risk_model().fit(A, y)
        quality[m] = {"cv_auc": round(float(np.mean(aucs)), 3) if aucs else None,
                      "rows": int(len(y)), "late_rate": round(float(y.mean()), 3)}
    return fitted, quality


# ---------------------------------------------------------------- part 2: one student, one term

class Student:
    """What the advisor needs to know about a student at the start of a term."""

    # gpa 3.0 is close to the simulated cohorts' median after one year (about 2.9).
    def __init__(self, done, level=0, terms_used=0, failed_open=(), gpa=3.0, units=0,
                 passed=None, failed=0, failed_units=0, last_load=0):
        self.done = set(done)
        self.level = level
        self.terms_used = terms_used                 # regular (fall/spring) terms already used
        self.failed_open = set(failed_open)
        self.gpa = gpa
        self.units = units
        self.passed = len(self.done) if passed is None else passed
        self.failed = failed
        self.failed_units = failed_units
        self.last_load = last_load


def features(cur, crit, st, season="F"):
    """The same features the simulator records at the start of a term (see simulate_student).
    season: the season of the term about to start (the option rule counts offerings from it)."""
    s = State(cur, st.done, st.level, season, False, max(0, st.units - UNITS_PER_LEVEL * st.level),
              started=st.failed_open)      # no earlier choices known: a started option still wins
    plan = s.plan()
    total, fl = s.floats(plan)
    row = {
        "remaining_float": (NOMINAL_TERMS - st.terms_used) - total,
        "critical_done_frac": round(len(crit & st.done) / len(crit), 3) if crit else 1.0,
        "dominator_depth": max([cur.dom_depth.get(c, 0) for c in st.done] or [0]),
        "blocked_downstream": sum(1 for c in plan
                                  if any(f in (cur.dom.get(c) or set()) and f != c for f in st.failed_open)),
        "units_earned": st.units, "gpa": st.gpa, "courses_passed": st.passed, "courses_failed": st.failed,
        "failed_units": st.failed_units, "retakes_pending": len(st.failed_open), "standing": st.level,
        "last_load": st.last_load, "term": st.terms_used + 1,
    }
    return row, s, plan, total, fl


def ready_courses(cur, s, plan, fl, season):
    """Courses in the plan that can be taken this season, in the planner's priority order."""
    hold = s.hold_back(plan)
    ready = [c for c in plan if (cur.catalog(c) or cur.tree(c) is None)
             and season in seasons_of(cur.byid.get(c)) and c not in hold
             and (not cur.tree(c) or s.satisfied(cur.tree(c)))]
    ready.sort(key=lambda c: (fl.get(c, 99), len(seasons_of(cur.byid.get(c))), -len(cur.out[c]), c))
    return ready


def fill(cur, s, plan, ready, attempted, cap=UNIT_CAP, skip=()):
    """The simulator's term rule (simulate_student): in priority order, each ready course comes with its
    corequisites and its "Concurrent:" bundle (State.with_coreqs, choice.bundles); the whole group is taken if it
    fits (one group always fits), else skipped. `attempted`: courses done or failed before. `skip` ("put it off")
    drops every group that holds a skipped course. Before Dec 8 this was an older copy without corequisites and
    bundles (docs/report/limitations.md); tests/test_explain.py checks it takes what the simulator takes."""
    bundle_of = {x: g for g in bundles(sorted(plan), cur.partner) for x in g}
    taken, units = [], 0
    for c in ready:
        if c in taken or c in skip:
            continue
        group = s.with_coreqs(c, set(ready), set(attempted) | set(taken), lambda x: bundle_of.get(x, [x]))
        if group is None or set(group) & set(skip):
            continue
        u = sum(units_of(cur.byid.get(x)) for x in group)
        if units + u <= cap or not taken:
            taken += group
            units += u
    return taken, units


def after_term(st, taken, units, cap=UNIT_CAP):
    """The student one regular term later, assuming every course taken is passed."""
    earned = st.units + min(cap, FULL_LOAD)
    level = st.level
    while earned // UNITS_PER_LEVEL > level and level < len(LEVELS) - 2:
        level += 1
    return Student(st.done | set(taken), level, st.terms_used + 1, st.failed_open - set(taken), st.gpa,
                   earned, st.passed + len(taken), st.failed, st.failed_units, units)


def other(season):
    return "SP" if season == "F" else "F"


def risk(model, cur, crit, st, season="F"):
    row, *_ = features(cur, crit, st, season)
    return float(model.predict_proba(np.array([[row[c] for c in RISK_COLS]]))[0, 1])


def unlocks(cur, c, plan):
    """Courses still in the plan that cannot be reached without c (c dominates them)."""
    return sorted(x for x in plan if x != c and c in (cur.dom.get(x) or set()))


def phrase_float(f):
    if f == 0:
        return "zero float"
    return f"can wait {WORDS[f] if f < len(WORDS) else f} term{'s' if f != 1 else ''}"


def phrase_unlocks(n):
    if n == 0:
        return "nothing else depends on it"
    return f"unlocks {WORDS[n] if n < len(WORDS) else n} downstream course{'s' if n != 1 else ''}"


MATTERS = 0.02          # a change in predicted risk smaller than this is reported as no change


def sentence(c, f, n, p_take, p_skip, lighter=False):
    s = f"Take {c} next term: {phrase_float(f)}, {phrase_unlocks(n)}."
    if p_skip - p_take >= MATTERS:
        s += (f" Putting it off {'leaves a lighter load and ' if lighter else ''}raises the predicted chance "
              f"of finishing late from {p_take:.0%} to {p_skip:.0%}.")
    elif f > 0:
        s += " Putting it off one term does not change the predicted risk."
    else:
        s += " The predicted risk is low either way, but any delay here delays graduation."
    return s


def advise(model, cur, crit, st, season, cap=UNIT_CAP):
    """Recommended load for next term, one sentence per course, most urgent first."""
    row, s, plan, total, fl = features(cur, crit, st, season)
    ready = ready_courses(cur, s, plan, fl, season)
    attempted = st.done | st.failed_open
    load_, units = fill(cur, s, plan, ready, attempted, cap)
    p_take = risk(model, cur, crit, after_term(st, load_, units, cap), other(season))
    items = []
    for c in load_:
        alt, alt_units = fill(cur, s, plan, ready, attempted, cap, skip={c})
        p_skip = risk(model, cur, crit, after_term(st, alt, alt_units, cap), other(season))
        n = len(unlocks(cur, c, plan))
        items.append({"course": c, "float": int(fl.get(c, 0)), "unlocks": n,
                      "risk_take": round(p_take, 3), "risk_skip": round(p_skip, 3),
                      "sentence": sentence(c, int(fl.get(c, 0)), n, p_take, p_skip,
                                           lighter=fl.get(c, 0) > 0 and alt_units < units)})

    def urgency(i):
        d = i["risk_skip"] - i["risk_take"]
        return d if d >= MATTERS else 0.0          # below MATTERS, fall back to float and dependents

    items.sort(key=lambda i: (-urgency(i), i["float"], -i["unlocks"], i["course"]))
    return {"season": season, "terms_left_min": total, "risk_now": round(risk(model, cur, crit, st, season), 3),
            "load_units": units, "items": items}


# ---------------------------------------------------------------- scenarios for the report

def on_track(cur, crit, terms, cap=UNIT_CAP, fail=()):
    """A student who followed the planner's own choices for `terms` regular terms from a fall start,
    passing everything except the courses in `fail` (failed once, at their first attempt)."""
    st, season = Student(set()), "F"
    failed_once = set()
    for _ in range(terms):
        _, s, plan, _, fl = features(cur, crit, st, season)
        taken, units = fill(cur, s, plan, ready_courses(cur, s, plan, fl, season), st.done | st.failed_open, cap)
        bad = [c for c in taken if c in fail and c not in failed_once]
        failed_once |= set(bad)
        good = [c for c in taken if c not in bad]
        lost = sum(units_of(cur.byid.get(c)) for c in bad)
        nxt = after_term(st, good, units, cap)
        nxt.units = st.units + max(0, min(cap, FULL_LOAD) - lost)
        nxt.level = min(nxt.units // UNITS_PER_LEVEL, len(LEVELS) - 2)
        nxt.failed_open = (st.failed_open | set(bad)) - set(good)
        nxt.failed = st.failed + len(bad)
        nxt.failed_units = st.failed_units + lost
        st, season = nxt, ("SP" if season == "F" else "F")
    return st, season


# The about page's sample student (scripts/export_about_whatif.mjs, ABOUT_STUDENT): a CS freshman, General
# Curriculum, no courses, starting in Fall (Fall 2027 there). No term before it, so no last load. The planner's own
# "Open the sample student" is a CS sophomore and is not this student. tests/test_about_page.py checks the two agree.
SAMPLE = {"courses": [], "level": 0, "terms_used": 0, "units": 0, "last_load": 0, "season": "F"}


def scenarios(cur, crit, key):
    """Two students per major after two terms: on track, and one who failed a critical course
    (and retook it in the second term). For CS, also the about page's sample student."""
    st, season = on_track(cur, crit, 2)
    out = [("on track after two terms", st, season, None)]
    if key == "CS":
        out.append(("the about page's sample student",
                    Student(SAMPLE["courses"], SAMPLE["level"], SAMPLE["terms_used"], units=SAMPLE["units"],
                            last_load=SAMPLE["last_load"]),
                    SAMPLE["season"], None))
    _, s0, plan0, _, fl0 = features(cur, crit, Student(set()))
    first = [c for c in fill(cur, s0, plan0, ready_courses(cur, s0, plan0, fl0, "F"), set())[0] if c in crit]
    if first:
        f = first[0]
        st2, season2 = on_track(cur, crit, 2, fail={f})
        out.append((f"failed {f} in the first term and retook it", st2, season2, f))
    return out


def run_advice(fitted, graph, programs):
    excluded = transition_only(graph)
    out = {}
    for m, model in fitted.items():
        cur = Curriculum(graph, programs[m], excluded)
        crit = critical_set(cur)
        out[m] = []
        for label, st, season, failed in scenarios(cur, crit, m):
            a = advise(model, cur, crit, st, season)
            a.update({"student": label, "done": len(st.done), "failed_course": failed})
            out[m].append(a)
    return out


# ---------------------------------------------------------------- report

def write_report(snapshot, imp, quality, advice, suffix):
    L = [f"# Explanation and advising (snapshot: start of semester {snapshot})", "",
         "Generated by `prereq.analysis.explain` from the simulated cohorts. Numbers describe the simulator, "
         "not real Cal Poly students.", "",
         "## 1. Permutation importance", "",
         f"Full model (tabular + structure), fitted inside each major and fold; each column of the held-out "
         f"students is shuffled {REPEATS} times. Values are the mean drop in AUC (late graduation) and the mean "
         f"rise in MAE (terms to degree) over all (major x fold) pairs, with the standard deviation and the "
         f"number of pairs where the drop was positive.", ""]
    for mname, r in imp.items():
        L += [f"### {mname}", "", "| feature | AUC drop | sd | positive | MAE rise (terms) | sd |", "|---|---|---|---|---|---|"]
        order = sorted(r["auc_drop"], key=lambda g: -r["auc_drop"][g][0])
        for g in order:
            a, e = r["auc_drop"][g], r["mae_rise"].get(g, [0, 0, 0, 0])
            name = f"**{g}**" if g in FEATURE_NAMES or g == "all structure" else g
            L.append(f"| {name} | {a[0]:+.4f} | {a[1]:.4f} | {a[2]}/{a[3]} | {e[0]:+.4f} | {e[1]:.4f} |")
        L += ["", "AUC drop by major (structural features):", "",
              "| major | " + " | ".join(FEATURE_NAMES) + " | all structure |", "|---" * (len(FEATURE_NAMES) + 2) + "|"]
        for m, d in r["auc_drop_by_major"].items():
            vals = [d.get(f) for f in list(FEATURE_NAMES) + ["all structure"]]
            L.append(f"| {m} | " + " | ".join("n/a" if v is None else f"{v:+.3f}" for v in vals) + " |")
        L.append("")
    for mname, r in imp.items():
        top = max(FEATURE_NAMES, key=lambda f: r["auc_drop"][f][0])
        by = {m: d.get("all structure") for m, d in r["auc_drop_by_major"].items() if d.get("all structure") is not None}
        hi = max(by, key=by.get) if by else None
        L.append(f"- {mname}: among the structural features the model leans most on `{top}` "
                 f"(AUC drop {r['auc_drop'][top][0]:+.3f}); shuffling all four together costs "
                 f"{r['auc_drop']['all structure'][0]:+.3f} AUC on average"
                 + (f", most in {hi} ({by[hi]:+.3f})." if hi else "."))
    L.append("")
    L += ["Reading the table: a structural feature with a large drop is one the model relies on; a value near "
          "zero means the model ignores it or gets the same information from another column. Compare "
          "\"all structure\" with the drop-column gain in `predict.md`: shuffling keeps the model fixed, "
          "while dropping a column lets the model be refitted without it.", "",
          "## 2. Advising recommendations", "",
          "Risk model per major: logistic regression on tabular + structure + term, trained on every simulated "
          "student-term up to semester 8. Cross-validated AUC, grouped by student:", "",
          "| major | CV AUC | student-terms | late rate |", "|---|---|---|---|"]
    for m, q in quality.items():
        L.append(f"| {m} | {q['cv_auc']} | {q['rows']} | {q['late_rate']:.0%} |")
    L += ["", "For each course in the recommended load, the model compares the predicted chance of finishing "
          "late if the student takes it now with putting it off one term (the load is refilled without it). "
          "Both futures assume every course taken is passed.", ""]
    for m, cases in advice.items():
        L.append(f"### {m}")
        for a in cases:
            L += ["", f"**{a['student'][0].upper() + a['student'][1:]}**: next term {SEASON_NAME[a['season']]}, at least "
                  f"{a['terms_left_min']} terms left, predicted chance of finishing late now {a['risk_now']:.0%}, "
                  f"recommended load {a['load_units']} units.", ""]
            for i in a["items"]:
                L.append(f"- {i['sentence']}")
        L.append("")
    L += ["## Limits", "",
          "- The risk model learns from the simulator, so it can only find patterns the simulator produces "
          "(pass rates, offering seasons, the planner's choices). It is a demonstration of the method.",
          "- Putting a course off is compared under the assumption that everything taken is passed; a failure "
          "would make a zero-float course matter even more.",
          "- Logistic regression is used for advising, not the boosted trees, because its predicted risk "
          "changes smoothly with the features, so a one-term change gives a stable comparison."]
    OUT_MD.with_name(OUT_MD.name.format(suffix)).write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    snapshot = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else SNAPSHOT
    suffix = "" if snapshot == SNAPSHOT else f"_s{snapshot}"
    imp = run_importance(snapshot)
    graph = load_graph(GRAPH)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    fitted, quality = fit_risk_models(load_all_terms())
    print("risk model CV AUC:", {m: q["cv_auc"] for m, q in quality.items()})
    advice = run_advice(fitted, graph, programs)
    for m, cases in advice.items():
        for a in cases:
            print(f"{m:5} {a['student']}: " + (a["items"][0]["sentence"] if a["items"] else "nothing to take"))
    out = {"snapshot": snapshot, "repeats": REPEATS, "importance": imp, "risk_model": quality, "advice": advice}
    path = OUT_JSON.with_name(OUT_JSON.name.format(suffix))
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    write_report(snapshot, imp, quality, advice, suffix)
    print(f"-> {path}, {OUT_MD.with_name(OUT_MD.name.format(suffix))}")


if __name__ == "__main__":
    main()
