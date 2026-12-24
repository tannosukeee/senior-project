"""Agent-based cohort simulation of student trajectories, and structural features per student-term.

Each agent is one student starting from zero in a major (general curriculum). Every term the agent
  1. recomputes the CPM for its own state (what it has passed, its class standing),
  2. picks courses it is eligible for and that are offered that season (F/SP, SU optional),
     lowest float first, until the unit cap,
  3. passes each course with its own probability (course pass rate, shifted by the agent's ability),
  4. earns units for what it passed; class standing follows units (30 per level).
It stops when every non-elective requirement group is satisfied, or after MAX_TERMS.

Pass rates: there is no grade data, so every course gets BASE_PASS unless data/raw/pass_rates.json
gives its own rate ({"MATH 1261": 0.78, ...}). Agent ability a ~ Normal(0, ABILITY_SD) shifts every
pass rate on the logit scale, so some students fail more than others. The rates are an assumption;
the sensitivity table varies BASE_PASS.

Structural features, recorded at the start of every term (input for a later predictive model):
  remaining_float     terms of slack before the nominal 8-semester finish:
                      (8 - terms used) - CPM minimum terms still needed. Negative = already late.
  critical_done_frac  share of the major's critical courses (longest chain + float-0 courses of a
                      new student) already passed.
  dominator_depth     deepest dominance level reached: max over passed courses of the number of
                      courses that dominate it (how far into the dominance order the student is).
  blocked_downstream  remaining planned courses that are dominated by a course the student has
                      failed and not yet passed (work that cannot start until the retake).
Non-structural columns recorded alongside (TABULAR_NAMES): units earned so far (required courses plus
the GE/elective load that fills each term), GPA over required courses, courses passed and failed,
failed units, retakes pending, standing level, and last term's load. GPA comes from the same latent
score that decides pass/fail: z = logit(pass rate) + ability + logistic noise; pass if z > 0, and the
grade points of a pass are 1 + z, clipped to [1, 4]. So GPA and failures share a cause (ability),
as in real data.
Label: terms to degree, and late = more than 8 semesters.

Run from the repo root (after build and programs):
    PYTHONPATH=src python -m prereq.analysis.simulate            # all majors, default settings
    PYTHONPATH=src python -m prereq.analysis.simulate CS 2000    # one major, cohort size
    PYTHONPATH=src python -m prereq.analysis.simulate 1000       # all majors, cohort size

Writes: data/processed/simulation.json, data/processed/features_<MAJOR>.csv, docs/analysis/simulation.md
"""
import csv
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from prereq.analysis.choice import (CAPSTONE_PAIRS, INF, branch_units, choose_option, claim_options, count_of,
                                    extra_units, group_done, sticky_set,
                                    finish_terms, is_elective, load_graph, pick_branch, required_courses,
                                    sticky_option, units_of, with_major, bundles, concurrent_partner)
from prereq.analysis.dominance import UNSAT, Model, is_retired
from prereq.analysis.q2s import transition_only

GRAPH = Path("data/processed/graph.json")
PROGRAMS = Path("data/processed/programs.json")
PASS_RATES = Path("data/raw/pass_rates.json")
OUT_JSON = Path("data/processed/simulation.json")
OUT_MD = Path("docs/analysis/simulation.md")
FEATURES = "data/processed/features_{}.csv"

LEVELS = ["freshman", "sophomore", "junior", "senior", "graduate"]
UNITS_PER_LEVEL = 30
FULL_LOAD = 15                 # units a full term counts toward standing (as in the web app)
NOMINAL_TERMS = 8
MAX_TERMS = 16
COHORT = 500
BASE_PASS = 0.90
ABILITY_SD = 0.5
UNIT_CAP = 16
SUMMERS = False
SEED = 2026
FEATURE_NAMES = ["remaining_float", "critical_done_frac", "dominator_depth", "blocked_downstream"]
WEAK_AUC = 0.6                 # report text: a feature AUC below this counts as little signal
# Non-structural columns, the kind a registrar's table already has (baselines for the model).
TABULAR_NAMES = ["units_earned", "gpa", "courses_passed", "courses_failed", "failed_units",
                 "retakes_pending", "standing", "last_load"]


def seasons_of(node):
    term = (node or {}).get("term") or ""
    s = [x.strip() for x in term.split(",") if x.strip() in ("F", "SP", "SU")]
    return set(s) if s else {"F", "SP"}


class Curriculum:
    """Everything about one major that does not depend on the student."""

    def __init__(self, graph, program, excluded, forced=None):
        self.forced = dict(forced or {})        # {group id: option}: an option the student is told to take
        graph = with_major(graph, program["name"])   # "<Name> major" prerequisites (choice.for_major)
        self.partner = concurrent_partner(graph)      # "Concurrent:" pairs (choice.bundles)
        self.byid = {n["id"]: n for n in graph["nodes"]}
        self.out = defaultdict(list)
        for e in graph["edges"]:
            if e["type"] == "prereq":
                self.out[e["source"]].append(e["target"])
        groups = [g for g in program["groups"] if g["kind"] != "note" and g["options"]]
        self.groups = [g for g in groups if not is_elective(g)]
        self.required = required_courses(groups)
        self.excluded = excluded
        self.name = program["name"]

        model = Model(graph, {"groups": groups})
        model.takeable = lambda c: not is_retired(c) and c not in excluded
        self.dom = model.dominators()
        self.dom_depth = {c: len(d) - 1 for c, d in self.dom.items() if d is not UNSAT and c != "DEGREE"}

    def catalog(self, c):
        return c in self.byid and self.byid[c]["kind"] == "catalog"

    def usable(self, a):
        leaf = a.get("leaf")
        if leaf == "CONSENT":
            return False
        if leaf == "STANDING" and a.get("level") == "graduate":
            return False
        if leaf == "COURSE" and (a["code"] in self.excluded or not self.catalog(a["code"])):
            return False
        return True

    def args(self, t):
        if t["op"] == "OR" and any(self.usable(a) for a in t["args"]):
            return [a for a in t["args"] if self.usable(a)]
        return t["args"]

    def tree(self, c):
        return (self.byid.get(c) or {}).get("tree")

    def coreq(self, c):
        return (self.byid.get(c) or {}).get("coreq")


class State:
    """CPM for one student at one moment: what is passed, the current standing level, the season of the
    next term and the units already earned toward the next standing level. prev: {group key: option}
    chosen in the student's earlier terms; started: courses attempted but not passed (failed, to retake).
    Both feed the sticky option rule (choice.sticky_option)."""

    def __init__(self, cur, done, level, season="F", summers=False, earned=0, prev=None, started=frozenset(), cap=None):
        self.cur, self.done, self.level, self.cap = cur, done, level, cap
        self.prev, self.started = dict(prev or {}), set(started)
        self._chosen, self._usable = {}, None
        self.order = ["SP", "SU", "F"] if summers else ["SP", "F"]
        self.i0 = self.order.index(season)
        self.earned = earned
        self.memo = {}
        self._have = None
        self._finish = None

    def season_at(self, k):
        """Season of term k, counted from the next term (k = 0)."""
        return self.order[(self.i0 + k) % len(self.order)]

    def standing_term(self, level):
        """First term (from the next one) in which the student holds this standing: each fall or spring
        term earns a full load (FULL_LOAD units), as in simulate_student. Graduate standing never comes."""
        target = LEVELS.index(level)
        if target <= self.level:
            return 0
        if target >= len(LEVELS) - 1:
            return INF
        need, have = (target - self.level) * UNITS_PER_LEVEL - self.earned, 0
        for k in range(4 * NOMINAL_TERMS):
            if have >= need:
                return k
            if self.season_at(k) != "SU":
                have += FULL_LOAD
        return INF

    def finish_fn(self, not_before=None):
        cur = self.cur
        return finish_terms(tree=cur.tree, args=self.args, done=self.done, not_before=not_before,
                            offered=lambda c, k: self.season_at(k) in seasons_of(cur.byid.get(c)),
                            standing_term=self.standing_term)

    def finish(self, c):
        """Term (0 = next) in which course c would be finished: offerings and standing, no unit cap."""
        if self._finish is None:
            self._finish = self.finish_fn()
        return self._finish(c)

    def ready(self, t):
        """Term (0 = next) from which a prerequisite tree is met: pick_branch's finish key."""
        if self._finish is None:
            self._finish = self.finish_fn()
        return self._finish.ready(t)

    def args(self, t):
        """cur.args for this student: a course the student has done always counts, so a bridge course
        taken before (a transfer student) meets a prerequisite that lists it."""
        if t["op"] == "OR":
            ok = [a for a in t["args"] if self.cur.usable(a) or (a.get("leaf") == "COURSE" and a["code"] in self.done)]
            if ok:
                return ok
        return t["args"]

    def steps(self, c):
        if c in self.done:
            return 0
        if c in self.memo:
            return self.memo[c]
        self.memo[c] = math.inf
        t = self.cur.tree(c)
        self.memo[c] = 1 + (self.steps_tree(t) if t else 0)
        return self.memo[c]

    def steps_tree(self, t):
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                return self.steps(t["code"])
            if t["leaf"] == "STANDING":
                return max(0, LEVELS.index(t["level"]) - self.level) * 2
            return 0
        vals = [self.steps_tree(a) for a in self.args(t)]
        return max(vals) if t["op"] == "AND" else min(vals)

    def satisfied(self, t, have=None):
        """Is tree t met by the courses passed (or by `have`, for a corequisite: the courses attempted
        before and in this term)?"""
        have = self.done if have is None else have
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                return t["code"] in have
            if t["leaf"] == "STANDING":
                return self.level >= LEVELS.index(t["level"])
            return True
        a = self.args(t)
        return (all if t["op"] == "AND" else any)(self.satisfied(x, have) for x in a)

    def used(self, t, out):
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                out.add(t["code"])
            return out
        a = self.args(t)
        if t["op"] == "AND":
            for x in a:
                self.used(x, out)
            return out
        cur, have = self.cur, self.have()
        best = pick_branch(a, used=lambda x: self.used(x, set()), steps=self.steps_tree, have=have,
                           extra=lambda x: branch_units(x, tree=cur.tree, args=self.args, catalog=cur.catalog,
                                                        units=lambda c: units_of(cur.byid.get(c)), have=have.__contains__),
                           finish=self.ready)
        return self.used(best, out)

    def have(self):
        """Courses on the plan (the chosen option of every open group) or done."""
        if self._have is None:
            self._have = set(self.done) | {c for g in self.open_groups() for c in self.chosen(g)}
        return self._have

    def usable_options(self, g):
        """Options of g with no course claimed by an earlier group (choice.claim_options); all options if
        every one is claimed."""
        if self._usable is None:
            self._usable = {}
            self._usable = claim_options(self.cur.groups, done=self.done,
                                         chosen=lambda g, ok: self.courses_of(g, self._pick(g, ok)))
        return self._usable.get(id(g)) or g["options"]

    def options(self, g, ok=None):
        """Options the student can take: catalog courses, and no bridge course (cur.excluded) unless the
        student has done it; all options if none qualifies."""
        ok = ok if ok is not None else self.usable_options(g)
        known = [o for o in ok if all(c in self.done or (self.cur.catalog(c) and c not in self.cur.excluded)
                                      for c in o)]
        return known or ok

    def _pick(self, g, ok):
        """The option chosen for g, or for a group that needs n > 1 options (choice.count_of) the tuple of the n
        options (choice.sticky_set), in catalog order: what the student keeps for the next term."""
        key = group_key(g)
        if key not in self._chosen:
            cur = self.cur
            rule = dict(extra=lambda o: extra_units(o, tree=cur.tree, args=self.args, catalog=cur.catalog,
                                                    units=lambda c: units_of(cur.byid.get(c)),
                                                    free=lambda c: c in cur.required or c in self.done),
                        finish=lambda o: max(self.finish(c) for c in o),
                        started=lambda o: any(c in self.done or c in self.started for c in o),
                        previous=self.prev.get(key))
            if g.get("id") in cur.forced:
                self._chosen[key] = cur.forced[g["id"]]
            elif count_of(g) > 1:
                deg = None if self.cap is None else lambda pick: self.degree_finish(key, pick)
                self._chosen[key] = sticky_set(self.options(g, ok), count_of(g), **rule, degree_finish=deg)
            else:
                self._chosen[key] = sticky_option(self.options(g, ok), **rule)
        return self._chosen[key]

    def degree_finish(self, key, pick):
        """Terms (from the next one) until the degree is done if the student keeps `pick` for group `key` and
        passes everything from now on: the simulator's own schedule run forward, unit cap included. The
        set rule (choice.sticky_set) compares the stored set and the new one with it; in the forward run the
        set stays fixed (no cap given, so no look-ahead inside it)."""
        done, started, level, earned = set(self.done), set(self.started), self.level, self.earned
        prev, summers = {**self.prev, key: pick}, len(self.order) == 3
        k = 0
        while k < MAX_TERMS:
            season = self.season_at(k)
            state = State(self.cur, done, level, season, summers, earned, prev, started)
            if not state.open_groups():
                return k
            prev = {**prev, **state.choices()}
            cap = self.cap if season != "SU" else self.cap // 2
            plan = state.plan()
            taken, _ = take_term(self.cur, state, plan, state.floats(plan)[1], season, cap, done | started)
            done |= set(taken)
            started -= set(taken)
            if season != "SU" or taken:
                earned += min(cap, FULL_LOAD)
                while earned >= UNITS_PER_LEVEL and level < len(LEVELS) - 2:
                    earned -= UNITS_PER_LEVEL
                    level += 1
            k += 1
        return INF

    @staticmethod
    def courses_of(g, pick):
        """The courses of a pick: the option's, or for a group that needs several options all of theirs."""
        return [c for o in pick for c in o] if count_of(g) > 1 else pick

    def chosen(self, g):
        """The web planner's rule (ruleOption): fewest extra prerequisite units, then the earliest
        finishing term (offerings and standing), then catalog order; made sticky by choice.sticky_option
        (choice.sticky_set for a group that needs several options). A forced option (sensitivity runs) wins.
        The courses the plan takes for g."""
        return self.courses_of(g, self._pick(g, self.usable_options(g)))

    def choices(self):
        """{group key: option, or the tuple of options of a group that needs several} for every open group:
        what the student keeps for the next term. A set that does not change compares equal: no switch."""
        return {group_key(g): self._pick(g, self.usable_options(g)) for g in self.open_groups()}

    def open_groups(self):
        return [g for g in self.cur.groups if not group_done(g, self.usable_options(g), self.done)]

    def plan(self):
        """Chosen option of every open group, plus prerequisites and corequisites they still need."""
        plan = set()
        for g in self.open_groups():
            plan |= {c for c in self.chosen(g) if c not in self.done}
        stack = list(plan)
        while stack:
            c = stack.pop()
            for t in (self.cur.tree(c), self.cur.coreq(c)):
                if not t:
                    continue
                for p in self.used(t, set()):
                    if p not in plan and p not in self.done and not is_retired(p) and p not in self.cur.excluded:
                        plan.add(p)
                        stack.append(p)
        return plan

    def with_coreqs(self, c, ready, have, bundle=None):
        """c and the courses that must go in the same term: a course is never placed before its corequisite
        (the "coreq" tree in graph.json), so a corequisite not attempted yet (`have`: done, failed or already
        taken this term) comes along, with its own corequisites. Mutual corequisites (ME 1148 and IME 1143)
        thus land together. Every course comes with its bundle (`bundle(x)`: the courses joined to x by "Concurrent:"
        clauses, choice.bundles). None if one of them is not in `ready` (prerequisites met, offered this term).
        Same rule as withCoreqs in web/index.html."""
        bundle = bundle or (lambda x: [x])
        group = list(bundle(c))
        if any(x not in ready for x in group):
            return None
        for x in group:                       # grows while it is walked
            t = self.cur.coreq(x)
            if not t or self.satisfied(t, have | set(group)):
                continue
            for y in sorted(self.used(t, set()) - have - set(group)):
                if y in group:                # came in with an earlier bundle
                    continue
                more = [z for z in bundle(y) if z not in group]
                if any(z not in ready for z in more):
                    return None
                group += more
            if not self.satisfied(t, have | set(group)):
                return None
        return group

    def hold_back(self, plan):
        """First courses of a two-course capstone (CAPSTONE_PAIRS) to keep out of the next term: the
        student waits so that the first course comes in the term right before the second (or the latest
        term it is offered before it), when waiting does not move the second course or the finish of
        the plan later. Our planning preference, not a catalog rule."""
        hold = set()
        for a, b in CAPSTONE_PAIRS:
            if a not in plan or b not in plan or self.finish(a) != 0:
                continue
            fb = self.finish(b)
            later = [k for k in range(1, fb) if self.season_at(k) in seasons_of(self.cur.byid.get(a))] if fb != INF else []
            if not later:
                continue
            grad = max(self.finish(c) for c in plan)
            f2 = self.finish_fn({a: later[-1]})
            if f2(b) <= fb and max(f2(c) for c in plan) <= grad:
                hold.add(a)
        return hold

    def floats(self, plan):
        total = max([self.steps(c) for c in plan] or [0])
        memo = {}

        def latest(c):
            if c in memo:
                return memo[c]
            v = total
            for n in self.cur.out[c]:
                t = self.cur.tree(n)
                if n in plan and t and c in self.used(t, set()):
                    v = min(v, latest(n) - 1)
            memo[c] = v
            return v

        return total, {c: latest(c) - self.steps(c) for c in plan}


def group_key(g):
    return g.get("id") or g["label"]


def critical_set(cur):
    """Critical courses of a new student: float 0, plus one longest chain ignoring standing."""
    s = State(cur, set(), 0)
    plan = s.plan()
    _, fl = s.floats(plan)
    crit = {c for c, v in fl.items() if v == 0}
    chain_state = State(cur, set(), LEVELS.index("graduate"))      # standing never binds
    c = max(sorted(plan), key=chain_state.steps)      # sorted: ties broken the same way every run
    while c:
        crit.add(c)
        t = cur.tree(c)
        prev = [p for p in (chain_state.used(t, set()) if t else set())
                if chain_state.steps(p) == chain_state.steps(c) - 1]
        c = sorted(prev)[0] if prev else None
    return crit


def logit(p):
    return math.log(p / (1 - p))


def take_term(cur, state, plan, fl, season, cap, attempted):
    """The courses a student takes in one term: the planned courses that are offered, not held back and
    ready, by float, then fewest offerings, then most dependants, then code, up to the unit cap (one course
    with its corequisites always fits). Returns (courses, units)."""
    ready = [c for c in plan if cur.catalog(c) or cur.tree(c) is None]
    hold = state.hold_back(plan)
    ready = [c for c in ready if season in seasons_of(cur.byid.get(c)) and c not in hold
             and (not cur.tree(c) or state.satisfied(cur.tree(c)))]
    ready.sort(key=lambda c: (fl.get(c, 99), len(seasons_of(cur.byid.get(c))),
                              -len(cur.out[c]), c))
    taken, units = [], 0
    bundle_of = {x: g for g in bundles(sorted(plan), cur.partner) for x in g}
    for c in ready:
        if c in taken:                          # came in with a corequisite or a concurrent partner
            continue
        group = state.with_coreqs(c, set(ready), attempted | set(taken), lambda x: bundle_of.get(x, [x]))
        if group is None:
            continue
        u = sum(units_of(cur.byid.get(x)) for x in group)
        if units + u <= cap or not taken:       # one course (with its corequisites) always fits
            taken += group
            units += u
    return taken, units


def simulate_student(cur, crit, rates, rng, opts, writer, sid, states=None):
    """One student, term by term. If `states` is a list, the student's state at the start of every
    term (courses passed, failed and not yet retaken, standing level) is appended to it; the random
    draws are the same either way."""
    ability = rng.gauss(0, opts["ability_sd"])
    done, failed_open, attempts, prev, switches = set(), set(), Counter(), {}, Counter()
    level, earned, used_terms = 0, 0, 0
    seasons = ["SP", "SU", "F"] if opts["summers"] else ["SP", "F"]
    season_i = seasons.index("F") if "F" in seasons else 0
    rows = []
    total_units, gp_sum, gp_units, n_pass, n_fail, failed_units, last_load = 0, 0.0, 0, 0, 0, 0, 0
    while used_terms < MAX_TERMS:
        season = seasons[season_i]
        state = State(cur, done, level, season, opts["summers"], earned, prev, failed_open, cap=opts["cap"])
        if not state.open_groups():
            break
        now = state.choices()
        switches.update(k for k, o in now.items() if k in prev and prev[k] != o)
        prev = {**prev, **now}                      # the choice sticks (choice.sticky_option)
        if states is not None:
            states.append({"done": set(done), "failed_open": set(failed_open), "level": level,
                           "season": season, "earned": earned, "prev": dict(prev)})
        season_i = (season_i + 1) % len(seasons)
        plan = state.plan()
        total, fl = state.floats(plan)
        regular = sum(1 for r in rows if r["season"] != "SU")
        feat = {
            "remaining_float": (NOMINAL_TERMS - regular) - total,
            "critical_done_frac": round(len(crit & done) / len(crit), 3) if crit else 1.0,
            "dominator_depth": max([cur.dom_depth.get(c, 0) for c in done] or [0]),
            "blocked_downstream": sum(1 for c in plan
                                      if any(f in (cur.dom.get(c) or set()) and f != c for f in failed_open)),
        }
        tab = {
            "units_earned": total_units,
            "gpa": round(gp_sum / gp_units, 3) if gp_units else 0.0,
            "courses_passed": n_pass,
            "courses_failed": n_fail,
            "failed_units": failed_units,
            "retakes_pending": len(failed_open),
            "standing": level,
            "last_load": last_load,
        }
        cap = opts["cap"] if season != "SU" else opts["cap"] // 2
        # a failed course was attempted: its corequisite may follow
        taken, units = take_term(cur, state, plan, fl, season, cap, done | set(attempts))
        if states is not None:
            states[-1]["taken"] = list(taken)
        lost = 0
        for c in taken:
            attempts[c] += 1
            u_c = units_of(cur.byid.get(c))
            p = rates.get(c, opts["base_pass"])
            r = min(max(rng.random(), 1e-12), 1 - 1e-12)
            z = logit(p) + ability + math.log(r / (1 - r))      # pass if z > 0: P(pass) = sigmoid(logit p + ability)
            if z > 0:
                done.add(c)
                failed_open.discard(c)
                n_pass += 1
                gp_sum += min(4.0, 1.0 + z) * u_c
            else:
                failed_open.add(c)
                lost += u_c
                n_fail += 1
                failed_units += u_c
            gp_units += u_c
        last_load = units
        if season != "SU" or taken:
            earned += max(0, min(cap, FULL_LOAD) - lost)
            total_units += max(0, min(cap, FULL_LOAD) - lost)
            while earned >= UNITS_PER_LEVEL and level < len(LEVELS) - 2:
                earned -= UNITS_PER_LEVEL
                level += 1
        used_terms += 1
        rows.append({"student": sid, "term": used_terms, "season": season, **feat, **tab,
                     "taken": len(taken), "failed": sum(1 for c in taken if c not in done)})
    finished = not State(cur, done, level).open_groups()
    terms = sum(1 for r in rows if r["season"] != "SU") if finished else None
    for r in rows:
        r["terms_to_degree"] = terms if terms is not None else ""
        r["late"] = int(terms is None or terms > NOMINAL_TERMS)
        if writer:
            writer.writerow(r)
    return {"terms": terms, "failed": [c for c, k in attempts.items() if k > 1 or c in failed_open],
            "rows": rows, "switches": dict(switches)}


def auc(scores, labels):
    """Probability that a random late student has a higher score than a random on-time one."""
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return None
    wins = 0.0
    neg_sorted = sorted(neg)
    import bisect
    for s in pos:
        lo = bisect.bisect_left(neg_sorted, s)
        hi = bisect.bisect_right(neg_sorted, s)
        wins += lo + 0.5 * (hi - lo)
    return round(wins / (len(pos) * len(neg)), 3)


def run_major(graph, key, program, rates, opts, write_features=True, forced=None):
    excluded = transition_only(graph)
    cur = Curriculum(graph, program, excluded, forced)
    crit = critical_set(cur)
    rng = random.Random(f"{opts['seed']}-{key}-{opts['base_pass']}")
    writer, fh = None, None
    if write_features:
        Path(FEATURES.format(key)).parent.mkdir(parents=True, exist_ok=True)
        fh = open(FEATURES.format(key), "w", newline="", encoding="utf-8")
        writer = csv.DictWriter(fh, fieldnames=["student", "term", "season", *FEATURE_NAMES, *TABULAR_NAMES, "taken",
                                                "failed", "terms_to_degree", "late"])
        writer.writeheader()
    results = [simulate_student(cur, crit, rates, rng, opts, writer, i) for i in range(opts["cohort"])]
    if fh:
        fh.close()

    # Deterministic plan (everyone passes): the same simulator with pass rate 1.
    det = simulate_student(cur, crit, {}, random.Random(0), {**opts, "base_pass": 0.999999, "ability_sd": 0},
                           None, -1)["terms"]
    done_terms = [r["terms"] for r in results if r["terms"] is not None]
    late = [r for r in results if r["terms"] is None or r["terms"] > NOMINAL_TERMS]

    # Which failures cost the most: mean terms to degree of students who had to retake the course,
    # minus the mean of those who did not (only courses failed by at least 10 students).
    fin = [r for r in results if r["terms"] is not None]
    failers = defaultdict(list)
    for r in fin:
        for c in set(r["failed"]):
            failers[c].append(r["terms"])
    all_terms = [r["terms"] for r in fin]
    risky = []
    for c, ts in failers.items():
        if len(ts) >= 10:
            others = [t for r, t in zip(fin, all_terms) if c not in set(r["failed"])]
            if others:
                risky.append((c, round(mean(ts) - mean(others), 2), len(ts)))
    risky.sort(key=lambda x: (-x[1], x[0]))

    # Feature AUCs at the start of term 3 (one year in), predicting late graduation.
    snap = [r["rows"][2] for r in results if len(r["rows"]) > 2]
    labels = [s["late"] for s in snap]
    sign = {"remaining_float": -1, "critical_done_frac": -1, "dominator_depth": -1, "blocked_downstream": 1}
    aucs = {f: auc([sign[f] * s[f] for s in snap], labels) for f in FEATURE_NAMES}
    by_term = {}
    for t in range(1, 7):
        sn = [r["rows"][t] for r in results if len(r["rows"]) > t]
        by_term[t + 1] = {f: auc([sign[f] * x[f] for x in sn], [x["late"] for x in sn]) for f in FEATURE_NAMES}

    return {
        "name": cur.name,
        "cohort": len(results),
        "deterministic_terms": det,
        "mean_terms": round(mean(done_terms), 2) if done_terms else None,
        "on_time": round(sum(1 for t in done_terms if t <= NOMINAL_TERMS) / len(results), 3),
        "within_10": round(sum(1 for t in done_terms if t <= 10) / len(results), 3),
        "not_finished": sum(1 for r in results if r["terms"] is None),
        "distribution": dict(sorted(Counter(r["terms"] if r["terms"] is not None else f">{MAX_TERMS}"
                                            for r in results).items(), key=lambda kv: str(kv[0]).zfill(3))),
        "critical_courses": sorted(crit),
        "riskiest_failures": risky[:8],
        # How often a student's option in a choose-one group changed from one term to the next.
        "option_switches": {g: {"students": sum(1 for r in results if r["switches"].get(g)),
                                "max": max(r["switches"].get(g, 0) for r in results)}
                            for g in sorted({g for r in results for g in r["switches"]})},
        "feature_auc_term3": aucs,
        "feature_auc_by_term": by_term,
    }


def default_opts(**kw):
    return {"cohort": COHORT, "base_pass": BASE_PASS, "ability_sd": ABILITY_SD, "cap": UNIT_CAP,
            "summers": SUMMERS, "seed": SEED, **kw}


def early_warning(res):
    """The counts behind finding 3 of the report: the feature with the highest AUC at the start of semester 3
    in most majors ("lead", with how many majors), the majors where its AUC is higher at the last snapshot
    than at semester 3, and the majors where dominator depth reaches WEAK_AUC at semester 3."""
    best = Counter(max(FEATURE_NAMES, key=lambda f: r["feature_auc_term3"][f] or 0) for r in res.values())
    lead = best.most_common(1)[0][0]

    def auc_at(r, t):                       # by-term keys are ints in memory and strings in simulation.json
        by = r["feature_auc_by_term"]
        return (by.get(t) or by.get(str(t)) or {}).get(lead) or 0

    cs = res.get("CS") or next(iter(res.values()))
    last_t = max(int(t) for t in cs["feature_auc_by_term"])
    return {"lead": lead, "lead_majors": best[lead], "last_term": last_t,
            "grows": [r for r in res.values() if auc_at(r, last_t) > auc_at(r, 3)],
            "dominator_strong": [r for r in res.values()
                                 if (r["feature_auc_term3"]["dominator_depth"] or 0) >= WEAK_AUC]}


# Sensitivity of time to degree to the senior project a Computer Science student takes: the same cohort with
# each of these options of the senior-project group forced (the student takes it whatever the rule says).
SENIOR_SENSITIVITY = ("CS", "Senior Project", [["CSC 4160", "CSC 4161"], ["CSC 4460"], ["CSC 4461"]])


def senior_project_sensitivity(graph, programs, rates, opts):
    key, label, forced_options = SENIOR_SENSITIVITY
    program = programs[key]
    g = next(g for g in program["groups"] if g["label"] == label and g["kind"] == "choose")
    cur = Curriculum(graph, program, transition_only(graph))
    rule = State(cur, set(), 0, "F", opts["summers"]).chosen(g)
    rows = []
    for o in forced_options:
        if o not in g["options"]:
            raise ValueError(f"{o} is not an option of {g['id']}")
        r = run_major(graph, key, program, rates, opts, write_features=False, forced={g["id"]: o})
        rows.append({"option": o, "rule_choice": o == rule,
                     **{k: r[k] for k in ("deterministic_terms", "mean_terms", "on_time", "within_10", "not_finished")}})
    return {"major": key, "name": program["name"], "group": g["id"], "label": g["label"], "rule_choice": rule,
            "options": rows}


def write_report(res, sens, opts, sp=None):
    L = ["# Trajectory simulation and structural features", "",
         f"Generated by `prereq.analysis.simulate`. Cohort of {opts['cohort']} students per major, starting from "
         f"zero in fall, general curriculum. Pass rate {opts['base_pass']:.2f} for every course (no grade data; "
         f"see assumptions), student ability sd {opts['ability_sd']} on the logit scale, unit cap {opts['cap']}, "
         f"{'with' if opts['summers'] else 'no'} summer terms. Required courses only.", "",
         "## Time to degree", "",
         "| Major | Everyone passes | Mean (semesters) | On time (<= 8) | Within 10 | Not finished in 16 |",
         "|---|---|---|---|---|---|"]
    for k, r in res.items():
        L.append(f"| {r['name']} | {r['deterministic_terms']} | {r['mean_terms']} | {r['on_time']:.0%} | "
                 f"{r['within_10']:.0%} | {r['not_finished']} |")
    L += ["", "## Which failures cost the most", "",
          "Extra semesters to degree for students who had to retake a course, compared with students who did not "
          "(courses failed by at least 10 simulated students; n = how many).", ""]
    for k, r in res.items():
        items = ", ".join(f"{c} (+{d}, n={n})" for c, d, n in r["riskiest_failures"][:5]) or "none"
        L.append(f"- **{r['name']}**: {items}")
    L += ["", "## Structural features as early-warning signals", "",
          "AUC of each feature, measured at the start of the third semester, for predicting a late finish "
          "(0.5 = no signal, 1.0 = perfect).", "",
          "| Major | " + " | ".join(FEATURE_NAMES) + " |", "|---|" + "---|" * len(FEATURE_NAMES)]
    for k, r in res.items():
        L.append(f"| {r['name']} | " + " | ".join(str(r["feature_auc_term3"][f]) for f in FEATURE_NAMES) + " |")
    cs = res.get("CS") or next(iter(res.values()))
    L += ["", f"Same AUCs for {cs['name']}, by the semester at which the features are read:", "",
          "| Start of semester | " + " | ".join(FEATURE_NAMES) + " |", "|---|" + "---|" * len(FEATURE_NAMES)]
    for t, a in cs["feature_auc_by_term"].items():
        L.append(f"| {t} | " + " | ".join(str(a[f]) for f in FEATURE_NAMES) + " |")
    L += ["", "## Sensitivity to the pass rate (Computer Science)", "",
          "| Pass rate | Mean (semesters) | On time | Within 10 |", "|---|---|---|---|"]
    for p, r in sens.items():
        L.append(f"| {p:.2f} | {r['mean_terms']} | {r['on_time']:.0%} | {r['within_10']:.0%} |")
    if sp:
        L += ["", f"## Sensitivity to the senior project ({sp['name']})", "",
              f"The same cohort with each option of {sp['group']} \"{sp['label']}\" forced. The option rule picks "
              f"{' + '.join(sp['rule_choice'])} for a student starting in fall; the CSC 4160 + CSC 4161 pair is kept "
              "in consecutive terms when that does not delay graduation (our planning preference).", "",
              "| Option | Rule's choice | Everyone passes | Mean (semesters) | On time (<= 8) | Within 10 |",
              "|---|---|---|---|---|---|"]
        for r in sp["options"]:
            L.append(f"| {' + '.join(r['option'])} | {'yes' if r['rule_choice'] else 'no'} | {r['deterministic_terms']} | "
                     f"{r['mean_terms']} | {r['on_time']:.0%} | {r['within_10']:.0%} |")
    L += ["", "## Option switches", "",
          "Students whose option in a choose-one group changed from one term to the next (the sticky rule allows "
          "a change when a course of another option is passed or failed, or when the rule's pick finishes at "
          "least two terms earlier), and the most changes for one student.", "",
          "| Major | Group | Students | Most changes |", "|---|---|---|---|"]
    rows = [(r["name"], g, v) for r in res.values() for g, v in r["option_switches"].items()]
    L += [f"| {n} | {g} | {v['students']} | {v['max']} |" for n, g, v in rows] or ["| none | | | |"]
    zero = [r for r in res.values() if r["deterministic_terms"] == NOMINAL_TERMS and r["on_time"] < 0.25]
    slack = [r for r in res.values() if r["on_time"] >= 0.9]
    best = Counter(max(FEATURE_NAMES, key=lambda f: r["feature_auc_term3"][f] or 0) for r in res.values())
    top_cost = [f"{r['name']} ({r['riskiest_failures'][0][0]}, +{r['riskiest_failures'][0][1]})"
                for r in res.values() if r["riskiest_failures"]]
    ew = early_warning(res)
    lead, last_t, grows, dom_strong = ew["lead"], ew["last_term"], ew["grows"], ew["dominator_strong"]
    lead_title = (f"{lead.replace('_', ' ').capitalize()} is the strongest early-warning feature."
                  if best[lead] > len(res) / 2 else "No single structural feature is the strongest early warning.")
    grows_list = f" ({', '.join(r['name'] for r in grows)})" if 0 < len(grows) < len(res) else ""
    names = [f"{r['name']} ({r['feature_auc_term3']['dominator_depth']})" for r in dom_strong]
    dom_list = ("; the exceptions are " + (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1
                                           else names[0])) if names else ""
    L += ["", "## Findings", "",
          f"1. **No slack means almost nobody finishes on time.** {', '.join(r['name'] for r in zero)} need "
          f"exactly {NOMINAL_TERMS} semesters even when every course is passed; at a {opts['base_pass']:.0%} pass "
          f"rate only {min(r['on_time'] for r in zero):.0%} to {max(r['on_time'] for r in zero):.0%} of their "
          f"students finish on time. Majors with slack ({', '.join(r['name'] for r in slack)}) absorb the same "
          f"failure rate: {min(r['on_time'] for r in slack):.0%} or more finish on time.",
          "2. **The most expensive failures are at the end of the chain, not the start.** The costliest retake "
          f"in each major: {'; '.join(top_cost)}. Senior project sequences are offered once a year and have "
          "nothing after them to overlap with, so a failure there costs a full year; an early failure can "
          "usually be absorbed by reordering.",
          f"3. **{lead_title}** It has the highest AUC at the start of the third semester in "
          f"{best.get(lead, 0)} of {len(res)} majors. Its AUC is higher at the start of semester {last_t} than at "
          f"the start of semester 3 in {len(grows)} of {len(res)} majors{grows_list}. Dominator depth has an AUC "
          f"below {WEAK_AUC} at the start of the third semester in {len(res) - len(dom_strong)} of {len(res)} "
          f"majors{dom_list}.",
          ]
    L += ["", "## Assumptions and limitations", "",
          "- **Pass rates are assumed, not measured.** There is no grade data in this project. Every course gets "
          "the same base rate unless `data/raw/pass_rates.json` gives one; the sensitivity table shows how much "
          "the conclusions move. With real per-course rates the same code gives calibrated answers.",
          "- **The features are evaluated on simulated outcomes produced by the same structure they describe**, so "
          "their AUCs show that the features carry the structural signal, not that they predict real students. "
          "That needs real trajectories.",
          "- Required courses only; GE and electives fill the rest of each term (a term counts as a full load of "
          "up to 15 units toward standing; a failed course earns nothing).",
          "- Students follow the advice of the tool (lowest float first) and never change major or take a term off.",
          "- In a choose-one group a student takes the option with the fewest extra prerequisite units, then the one "
          "that would finish earliest given offerings and standing (no unit cap), then the first listed. The choice "
          "is sticky: an option with a course passed or failed (to retake) wins, and otherwise the option chosen "
          "the term before is kept unless the rule's pick finishes at least two terms earlier.",
          "- A bridge course (a title starting \"Bridge\" and a placement-only prerequisite, as `prereq.analysis.q2s.transition_only`) meets no "
          "prerequisite, is never pulled in and is not an option of a requirement group for a student who has "
          "not taken it; the simulated students start from zero, so none takes one.",
          "- A 4000-level course whose only prerequisite is consent of instructor also needs senior standing "
          "(our assumption; `prereq.analysis.choice.consent_needs_senior`).",
          "- A course counts toward one requirement group only (the catalog's footnote on the elective lists, "
          "`data/raw/programs/bs-cs.html:597`).",
          "- The first course of a two-course capstone waits until the term before the second when that does not "
          "delay the second course or the end of the plan (our planning preference, not a catalog rule).",
          "- Course offerings follow the catalog's 'Term Typically Offered'; TBD means fall and spring.",
          "- Generated feature tables: `data/processed/features_<MAJOR>.csv`, one row per student-term, "
          "ready for a predictive model."]
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    graph = load_graph(GRAPH)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    rates = json.loads(PASS_RATES.read_text(encoding="utf-8")) if PASS_RATES.exists() else {}
    args = sys.argv[1:]
    keys = [a for a in args if a in programs] or list(programs)
    sizes = [int(a) for a in args if a.isdigit()]
    opts = default_opts(cohort=sizes[0] if sizes else COHORT)

    res = {}
    for k in keys:
        res[k] = run_major(graph, k, programs[k], rates, opts)
        r = res[k]
        print(f"{k:5} plan {r['deterministic_terms']}  mean {r['mean_terms']}  on time {r['on_time']:.0%}  "
              f"within 10 {r['within_10']:.0%}  unfinished {r['not_finished']}  AUC {r['feature_auc_term3']}")
    sens_key = "CS" if "CS" in programs else keys[0]
    sens = {}
    for p in (0.85, 0.90, 0.95, 0.98):
        sens[p] = run_major(graph, sens_key, programs[sens_key], rates,
                            default_opts(cohort=opts["cohort"], base_pass=p), write_features=False)
    print("sensitivity:", {p: (r["mean_terms"], r["on_time"]) for p, r in sens.items()})
    sp = senior_project_sensitivity(graph, programs, rates, opts) if SENIOR_SENSITIVITY[0] in keys else None
    if sp:
        print("senior project:", [(r["option"], r["mean_terms"], r["on_time"], r["deterministic_terms"]) for r in sp["options"]])

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"options": opts, "results": res,
                                    "sensitivity": {str(p): r for p, r in sens.items()},
                                    **({"senior_project_sensitivity": sp} if sp else {})}, indent=2), encoding="utf-8")
    write_report(res, sens, opts, sp)
    print(f"-> {OUT_JSON}, {OUT_MD}, {FEATURES.format('<MAJOR>')}")


if __name__ == "__main__":
    main()
