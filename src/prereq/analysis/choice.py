"""The web planner's choices (web/index.html), shared by the simulation and the CPM analyses.

  is_elective      a group the plan leaves to the student: the "elective" flag written into the
                   requirement data by prereq.graph.requirements.mark_electives (a structural rule).
  extra_units      units of the prerequisites an option pulls in that the degree does not require
                   and the student has not done (the option's own units are not counted); an either/or
                   prerequisite costs nothing when a required or done course meets it, else its
                   cheapest branch counts. As extraUnits.
  choose_option    the option a student takes in a choose-one group: fewest extra units, then the earliest
                   term in which the option is finished; catalog order is the final tie-break (the first
                   listed wins). As ruleOption without a stored choice.
  sticky_option    choose_option made stable from term to term: a started option wins, else the option
                   chosen before is kept unless the rule's pick finishes at least SWITCH_TERMS (two)
                   terms earlier. As ruleOption.
  count_of         how many distinct options a group needs: its "count" (STAT-g13, List A: 3 of 10), else 1.
                   As countOf.
  sticky_set       the rule for a group that needs count_of(g) > 1 options: chosen and kept as a set, switched
                   only when the whole degree finishes a term earlier with the new set. As ruleSet.
  group_done       a planned group is done when count_of(g) of its options are finished. As doneWith.
  claim_options    no course counts for two requirement groups (catalog footnote, see the function). As
                   claimedBefore.
  finish_terms     the term in which each course would be finished, counted from the student's next term:
                   prerequisites one term earlier, the class standing reached, and a term in which the
                   course is offered (the caller says which seasons; TBD counts as F and SP). No unit cap.
                   As finishTerm.
  CAPSTONE_PAIRS   two-course senior projects kept in consecutive terms when that does not delay
                   graduation. Our planning preference, not a catalog rule. As CAPSTONE_PAIRS.
  load_graph       graph.json with our consent assumption (consent_needs_senior): a 4000-level course
                   whose only prerequisite is consent of instructor also needs senior standing. As the
                   consent rule applied to byId.
  pick_branch      the branch of an either/or prerequisite the plan uses: the quickest branch whose
                   courses are all on the plan or done, if there is one; else the option rule's keys:
                   fewest extra units (branch_units), then the earliest finish (finish.ready), then catalog
                   order. As usedCourses.
  branch_units     units of the courses a branch pulls in (its own courses and their prerequisites) that
                   are not on the plan or done. As branchUnits.

The functions take the caller's own tree, usability, catalog and unit lookups, so each analysis keeps
its rules for which courses a student can use (bridge courses, retired courses, consent).
"""
import json
import re


def is_elective(g):
    return bool(g.get("elective"))


def units_of(node):
    m = re.search(r"(\d+)", (node or {}).get("units") or "")
    return int(m.group(1)) if m else 3


def required_courses(groups):
    """Courses every plan of the degree takes: the options of its required groups."""
    return {c for g in groups if g["kind"] == "required" for o in g["options"] for c in o}


def pulled_courses(t, *, tree, args, catalog, units, free, path=frozenset()):
    """The courses a prerequisite tree pulls in: its course leaves that are not free(code), and their own
    prerequisites; for an either/or, the branch that pulls in the fewest units. None if nothing in it can
    be taken (a course with no catalog data, or a cycle)."""
    if "leaf" in t:
        code = t.get("code")
        if t["leaf"] != "COURSE" or free(code):
            return set()
        if not catalog(code) or code in path:
            return None
        out = {code}
        sub = tree(code)
        if sub:
            out |= pulled_courses(sub, tree=tree, args=args, catalog=catalog, units=units, free=free,
                                  path=path | {code}) or set()
        return out
    parts = [pulled_courses(a, tree=tree, args=args, catalog=catalog, units=units, free=free, path=path)
             for a in args(t)]
    if t["op"] == "AND":
        return set().union(*(p for p in parts if p is not None))
    takeable = [p for p in parts if p is not None]
    return min(takeable, key=lambda p: sum(units(c) for c in p)) if takeable else None


def extra_units(opt, *, tree, args, catalog, units, free):
    """tree(code) -> prerequisite tree or None; args(t) -> the usable arguments of an AND/OR node;
    catalog(code) -> True if we have its data; units(code) -> its units; free(code) -> True if the
    degree requires it or the student has done it."""
    every = set()
    for code in opt:
        t = tree(code)
        if t:
            every |= pulled_courses(t, tree=tree, args=args, catalog=catalog, units=units,
                                    free=lambda c: c in opt or free(c), path=frozenset({code})) or set()
    return sum(units(c) for c in every)


def branch_units(t, *, tree, args, catalog, units, have):
    """Units of the courses an either/or branch pulls in, its own courses included, that are not on the
    plan or done (have(code)); INF if it cannot be taken. As branchUnits in web/index.html."""
    p = pulled_courses(t, tree=tree, args=args, catalog=catalog, units=units, free=have)
    return INF if p is None else sum(units(c) for c in p)


def choose_option(options, *, extra, finish):
    """finish(o) -> the term index in which option o would be finished. min() keeps the first of equal
    keys, so catalog order breaks the last tie."""
    return min(options, key=lambda o: (extra(o), finish(o)))


def sticky_option(options, *, extra, finish, started, previous=None):
    """The option a student keeps in a choose-one group, so advice does not flip from term to term.
    1. An option with a course done or in progress (started(o)) wins over options with none: the rule
       picks among the started options only, if there are any.
    2. Otherwise the option chosen before (previous) is kept unless the rule's pick (choose_option)
       finishes at least SWITCH_TERMS terms earlier. Two, not one: two options offered in different
       seasons are a term apart whenever both are ready, and a one-term threshold switched between them
       every term until the student took one.
    3. Catalog order stays the last tie-break (inside choose_option). As ruleOption in web/index.html."""
    cands = [o for o in options if started(o)] or list(options)
    pick = choose_option(cands, extra=extra, finish=finish)
    if previous is not None and previous != pick and previous in cands \
            and not finish(pick) <= finish(previous) - SWITCH_TERMS:
        return previous
    return pick


SWITCH_TERMS = 2      # as SWITCH_TERMS in web/index.html


def count_of(g):
    """Distinct options a group needs: "count" (written by prereq.graph.requirements.mark_counts), else 1."""
    return g.get("count") or 1


def group_done(g, options, done):
    """A planned group is done when count_of(g) of its options are finished (all their courses in done)."""
    return sum(1 for o in options if all(c in done for c in o)) >= count_of(g)


def sticky_set(options, n, *, extra, finish, started, previous=None, degree_finish=None):
    """The n options a student takes in a group that needs n distinct ones (STAT-g13: 3 of List A), kept as a set
    so advice does not flip from term to term:
    1. started options (a course done or in progress) are in the set first, the best of them by the option rule's
       keys if there are more than n;
    2. the other places go to the best other options by those keys: fewest extra units, then the earliest finish,
       then catalog order;
    3. the set chosen before (previous) is kept, with the started options in it, unless the degree with the new
       set finishes at least one term earlier than with the kept set: degree_finish(set) is the term in which the
       whole degree is done with that set planned, unit cap included (simulate.State.degree_finish runs both
       schedules forward; the planner builds both plans). Without degree_finish the kept set stays.
    Why the degree finish and not the option finish (SWITCH_TERMS, sticky_option): the option finish ignores the
    unit cap. With three options in the set, the cap delays one of them often (a prerequisite moved a term by
    the cap); the option finish then saw a set two terms earlier that the cap delays just as much, and 699 of
    1000 simulated Statistics students switched their List A set once with no gain. A set of one (n = 1) keeps
    the option rule. Returns the options as a tuple in catalog order, so an unchanged set compares equal (no
    switch). As ruleSet and settleChoices in web/index.html."""
    options = list(options)
    rank = lambda o: (extra(o), finish(o), options.index(o))
    base = sorted((o for o in options if started(o)), key=rank)[:n]
    rest = sorted((o for o in options if o not in base), key=rank)
    k = n - len(base)
    in_order = lambda xs: tuple(sorted(xs, key=options.index))
    pick = in_order(base + rest[:k])
    if previous is not None:
        kept = [o for o in rest if o in previous][:k]
        before = in_order(base + kept)
        if len(kept) == k and before != pick:
            if n == 1:
                if not max(finish(o) for o in pick) <= max(finish(o) for o in before) - SWITCH_TERMS:
                    return before
            elif degree_finish is None or not degree_finish(pick) <= degree_finish(before) - 1:
                return before
    return pick


# Our assumption, not catalog data: a 4000-level course whose only prerequisite is "consent of instructor"
# also needs senior standing. The prerequisite tree becomes AND(the consent leaf, senior standing), so the
# consent stays visible. As the consent rule in web/index.html (applied to byId).
CONSENT_STANDING = {"leaf": "STANDING", "level": "senior",
                    "text": "senior standing (our assumption for a 4000-level course whose only prerequisite is consent)"}


def consent_only(tree):
    if not tree:
        return False
    if "leaf" in tree:
        return tree["leaf"] == "CONSENT"
    return all(consent_only(a) for a in tree["args"])


def consent_needs_senior(graph):
    """Apply the consent assumption to graph (in place). Returns the course codes it changed."""
    changed = []
    for n in graph["nodes"]:
        if n.get("kind") == "catalog" and re.fullmatch(r"[A-Z]+ 4\d{3}", n["id"]) and consent_only(n.get("tree")):
            n["tree"] = {"op": "AND", "args": [n["tree"], dict(CONSENT_STANDING)]}
            changed.append(n["id"])
    return changed


def load_graph(path):
    """A semester graph JSON file with the consent assumption applied: what every analysis plans with."""
    graph = json.loads(open(path, encoding="utf-8").read())
    consent_needs_senior(graph)
    return graph


# "<Name> major" prerequisites. An OTHER leaf whose whole text is a major's name followed by "major" or "majors"
# ("Philosophy major", "Physics majors") is met only for a student in that major: PHIL 3323 "Junior standing or
# Philosophy major" (data/raw/semester-2026/phil.html:790) needs junior standing in Computer Science. Any other
# OTHER text ("English major or minor", "one of the following majors: CPE", "engineering major") still counts as
# met. Same rule as forMajor in web/index.html; tests/test_major_rule.py checks that the two agree.
MAJOR_LEAF = re.compile(r"([A-Z][a-z]+(?: [A-Z][a-z]+)*) majors?")


def required_major(leaf):
    """The major an OTHER leaf names ("Philosophy major" -> "Philosophy"), or None if it is not of that form."""
    if leaf.get("leaf") != "OTHER":
        return None
    m = MAJOR_LEAF.fullmatch(leaf.get("text") or "")
    return m.group(1) if m else None


def for_major(tree, major):
    """The tree for a student in `major` (programs.json "name", e.g. "Computer Science"): a major leaf naming
    another major is unmet, so an either/or drops it and an AND with it is unmet. A tree left with nothing a
    student of this major can meet (a course only for another major) becomes graduate standing, which no
    undergraduate plan reaches. The leaf for the student's own major stays and counts as met."""
    def go(t):
        if "leaf" in t:
            name = required_major(t)
            return t if name is None or name == major else None
        args = [go(a) for a in t["args"]]
        if t["op"] == "AND":
            return None if any(a is None for a in args) else {**t, "args": args}
        args = [a for a in args if a is not None]
        if not args:
            return None
        return args[0] if len(args) == 1 else {**t, "args": args}
    if not tree:
        return tree
    out = go(tree)
    return out if out is not None else {"leaf": "STANDING", "level": "graduate",
                                        "text": "open only to another major (never met in this plan)"}


# "Concurrent:" clauses (CSC 2001 "Concurrent: CSC 2001L."): courses joined by a "concurrent" edge, both on the
# plan, go in one term. Each connected set is a bundle: it goes only if every course in it is ready, offered and
# fits; a failed course is retaken alone. A connected set, not a pair: EE 4461 ("Concurrent: EE 4463 or EE 4465"),
# EE 4463 and EE 4465 (each "Concurrent: EE 4461") are one bundle when all three are planned. Same rule as bundles
# in web/index.html (tests/test_concurrent.py compares the two).
def concurrent_partner(graph):
    """The "concurrent" edges as (course, partner) pairs, in graph order."""
    return [(e["source"], e["target"]) for e in graph["edges"] if e["type"] == "concurrent"]


def bundles(plan, partner):
    """The plan as bundles: each course with every course a chain of "concurrent" edges joins it to on the plan.
    `plan` is iterated in order (pass it sorted); a bundle lists its courses in that order."""
    plan = list(plan)
    links = {c: set() for c in plan}
    for s, t in partner:
        if s in links and t in links:
            links[s].add(t)
            links[t].add(s)
    seen, out = set(), []
    for c in plan:
        if c in seen:
            continue
        comp, stack = {c}, [c]
        while stack:
            for d in links[stack.pop()] - comp:
                comp.add(d)
                stack.append(d)
        seen |= comp
        out.append([x for x in plan if x in comp])
    return out


def with_major(graph, major):
    """A copy of graph with every prerequisite and corequisite tree resolved for `major` (for_major)."""
    nodes = []
    for n in graph["nodes"]:
        if n.get("tree") or n.get("coreq"):
            n = {**n, "tree": for_major(n.get("tree"), major), "coreq": for_major(n.get("coreq"), major)}
        nodes.append(n)
    return {**graph, "nodes": nodes}


def claim_options(groups, *, done, chosen):
    """No course counts for two requirement groups. Groups are visited in catalog order; each claims the
    courses of its first finished option, or else of the option chosen for it (chosen(g, usable)), and a
    later group can use only options with no claimed course. Source: "Courses used to satisfy any other
    Major or Support requirement are not allowed to count toward this electives requirement."
    (data/raw/programs/bs-cs.html:597, footnote 3; the same rule in bs-se.html:569).
    A group that needs n options (count_of) claims its first n finished options, or else the courses of the set
    chosen for it (chosen returns their courses).
    Returns {id(g): the options g may use}."""
    claimed, usable = set(), {}
    for g in groups:
        ok = [o for o in g["options"] if not claimed & set(o)]
        usable[id(g)] = ok
        fin = [o for o in ok if all(c in done for c in o)]
        n = count_of(g)
        if len(fin) >= n:
            claimed |= {c for o in fin[:n] for c in o}
        else:
            claimed |= set(chosen(g, ok) if ok else ())
    return usable


# (first, second): the second course's prerequisite names the first (tests/test_choice.py checks graph.json).
CAPSTONE_PAIRS = [("CSC 4160", "CSC 4161"), ("CSC 4260", "CSC 4261"), ("CPE 4460", "CPE 4461"),
                  ("ENGR 4460", "ENGR 4461"), ("ENGR 4463", "ENGR 4464"), ("EE 4461", "EE 4462"),
                  ("ME 4460", "ME 4461"), ("MATH 4461", "MATH 4462"), ("PHYS 4461", "PHYS 4462"),
                  # HVAC&R concentration: ME 4465 "First semester of a two-semester sequence.", ME 4466
                  # "Continuation of senior project." (data/raw/semester-2026/me.html:1225, :1232)
                  ("ME 4465", "ME 4466")]

INF = float("inf")


def finish_terms(*, tree, args, offered, standing_term, done=frozenset(), not_before=None, horizon=40):
    """Returns finish(code): the index of the term (0 = the student's next term) at the end of which the
    course is finished, -1 if done, inf if it cannot be. tree(code) -> prerequisite tree or None;
    args(t) -> the usable arguments of an AND/OR node; offered(code, k) -> is it offered in term k;
    standing_term(level) -> first term index in which that standing is held (inf if never);
    not_before: {code: earliest term index the course may be taken}. Leaves other than COURSE and
    STANDING (placement, consent, GE) count as met, as in the planner. No unit limit."""
    not_before = not_before or {}
    memo = {}

    def ready(t):
        if "leaf" in t:
            if t["leaf"] == "COURSE":
                f = finish(t["code"])
                return f + 1
            if t["leaf"] == "STANDING":
                return standing_term(t["level"])
            return 0
        vals = [ready(a) for a in args(t)]
        return max(vals) if t["op"] == "AND" else min(vals)

    def finish(code):
        if code in done:
            return -1
        if code in memo:
            return memo[code]
        memo[code] = INF                     # guard: a cycle would otherwise recurse forever
        t = tree(code)
        r = max(ready(t) if t else 0, not_before.get(code, 0))
        out = INF
        if r != INF:
            for k in range(int(r), int(r) + horizon):
                if offered(code, k):
                    out = k
                    break
        memo[code] = out
        return out

    finish.ready = ready                     # the term from which a tree is met: pick_branch's finish key
    return finish


def pick_branch(args, *, used, steps, have, extra, finish):
    """The branch of an either/or prerequisite the plan uses. used(a) -> the courses branch a uses;
    steps(a) -> terms until it is met; have -> courses on the plan or done; extra(a) -> branch_units;
    finish(a) -> the term from which the branch is met (finish.ready of finish_terms).
    1. A branch whose courses are all on the plan or done is met: the quickest of them (a branch that uses
       no course, a placement or a standing, counts as met).
    2. Otherwise the option rule's keys: fewest extra units, then the earliest finish, then catalog order
       (min() keeps the first of equal keys). Before, this was the quickest branch: for a CS Artificial
       Intelligence and Machine Learning student MATH 2621 ("MATH 241, DATA/MATH 1265, or MATH 2263") pulled
       in MATH 1264 + MATH 1265 (8 units) instead of MATH 2263 (3 units, after the planned MATH 1262)."""
    met = [a for a in args if used(a) <= have]
    if met:
        return min(met, key=steps)
    return min(args, key=lambda a: (extra(a), finish(a)))
