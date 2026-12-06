"""The web planner's choices (web/index.html), shared by the simulation and the CPM analyses.

  is_elective      a group the plan leaves to the student: the "elective" flag written into the
                   requirement data by prereq.graph.requirements.mark_electives (a structural rule).
  extra_units      units of the prerequisites an option pulls in that the degree does not require
                   and the student has not done (the option's own units are not counted); an either/or
                   prerequisite costs nothing when a required or done course meets it, else its
                   cheapest branch counts. As extraUnits.
  choose_option    the option a student takes in a choose-one group: fewest extra units, then fewest
                   terms; catalog order is the final tie-break (the first listed wins). As chosenOption.
  pick_branch      the branch of an either/or prerequisite the plan uses: the quickest branch whose
                   courses are all on the plan or done, if there is one, else the quickest. As usedCourses.

The functions take the caller's own tree, usability, catalog and unit lookups, so each analysis keeps
its rules for which courses a student can use (bridge courses, retired courses, consent).
"""
import re


def is_elective(g):
    return bool(g.get("elective"))


def units_of(node):
    m = re.search(r"(\d+)", (node or {}).get("units") or "")
    return int(m.group(1)) if m else 3


def required_courses(groups):
    """Courses every plan of the degree takes: the options of its required groups."""
    return {c for g in groups if g["kind"] == "required" for o in g["options"] for c in o}


def extra_units(opt, *, tree, args, catalog, units, free):
    """tree(code) -> prerequisite tree or None; args(t) -> the usable arguments of an AND/OR node;
    catalog(code) -> True if we have its data; units(code) -> its units; free(code) -> True if the
    degree requires it or the student has done it."""
    def pulled(t, path):                 # the courses a tree pulls in, or None if none can be taken
        if "leaf" in t:
            code = t.get("code")
            if t["leaf"] != "COURSE" or code in opt or free(code):
                return set()
            if not catalog(code) or code in path:
                return None
            out = {code}
            sub = tree(code)
            if sub:
                out |= pulled(sub, path | {code}) or set()
            return out
        parts = [pulled(a, path) for a in args(t)]
        if t["op"] == "AND":
            return set().union(*(p for p in parts if p is not None))
        takeable = [p for p in parts if p is not None]
        return min(takeable, key=lambda p: sum(units(c) for c in p)) if takeable else None

    every = set()
    for code in opt:
        t = tree(code)
        if t:
            every |= pulled(t, {code}) or set()
    return sum(units(c) for c in every)


def choose_option(options, *, extra, terms):
    """min() keeps the first of equal keys, so catalog order breaks the last tie."""
    return min(options, key=lambda o: (extra(o), terms(o)))


def pick_branch(args, *, used, steps, have):
    """used(a) -> the courses branch a uses; steps(a) -> terms until it is met; have -> courses on the
    plan or done. A branch that uses no course (a placement, a standing) counts as met."""
    met = [a for a in args if used(a) <= have]
    return min(met or args, key=steps)
