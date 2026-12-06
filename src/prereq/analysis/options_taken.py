"""Which option of each choose-one group the simulated students took.

The simulation (prereq.analysis.simulate) does not save each student's courses, so this re-runs the same
cohorts (same seed, cohort size and pass rate, so the same students) and records, for every choose-one
group the plan schedules, which option each student had completed when they finished. The time-to-degree
distribution is saved next to the counts, so a reader can check that the students are the ones in
simulation.json.

It reads the simulator it is run with, so the same file gives the counts for older code: put that code's
src/ first on PYTHONPATH and run this file by its path.

Each output records a check: whether every major's time-to-degree distribution equals the one in the
simulation.json next to it (the same folder), i.e. whether these are the same students.

It also re-runs the senior-project sensitivity (simulate.SENIOR_SENSITIVITY: the same cohort with each option
forced) and records which option of that group the students completed, with a check that the mean time to
degree equals the one in simulation.json's senior_project_sensitivity.

Run from the repo root (after simulate):
  PYTHONPATH=src python -m prereq.analysis.options_taken [cohort] [out.json] [--from-commit=<hash>]
  default: 1000 students per major, data/processed/options_taken.json
--from-commit records that the counts were reconstructed later with that commit's simulator (on PYTHONPATH).
The counts before the fixes were made this way, after the fixes, since the outputs committed before them
do not record options:
  git archive 4b2b83d src | tar -x -C /tmp/old
  PYTHONPATH=/tmp/old/src python src/prereq/analysis/options_taken.py 1000 \
      data/processed/before-fixes/options_taken.json --from-commit=4b2b83d
"""
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

import prereq.analysis.simulate as S

OUT = Path("data/processed/options_taken.json")


def option_name(opt):
    return " + ".join(opt)


def run(key, program, graph, rates, opts, forced=None):
    cur = S.Curriculum(graph, program, S.transition_only(graph), forced)
    crit = S.critical_set(cur)
    rng = random.Random(f"{opts['seed']}-{key}-{opts['base_pass']}")      # as run_major
    last = {}
    base = S.State

    class Recording(base):                       # the simulator builds a State from the final course set last
        def __init__(self, c, done, level, *args, **kw):
            super().__init__(c, done, level, *args, **kw)
            last["done"] = set(done)

    S.State = Recording
    try:
        results = []
        for i in range(opts["cohort"]):
            r = S.simulate_student(cur, crit, rates, rng, opts, None, i)
            results.append((r["terms"], last["done"]))
    finally:
        S.State = base

    groups = {}
    for g in cur.groups:
        if g["kind"] != "choose":
            continue
        counts = Counter()
        for _, done in results:
            taken = [option_name(o) for o in g["options"] if set(o) <= done]
            counts[" | ".join(taken) if taken else "none completed"] += 1
        groups[g["id"]] = {"label": g["label"], "counts": dict(counts.most_common())}
    dist = Counter(t if t is not None else f">{S.MAX_TERMS}" for t, _ in results)
    return {"name": cur.name, "cohort": len(results),
            "distribution": {str(k): v for k, v in sorted(dist.items(), key=lambda kv: str(kv[0]).zfill(3))},
            "groups": groups}


def senior_sensitivity(graph, programs, rates, opts):
    """The forced-option runs of simulate.senior_project_sensitivity, with the options students completed."""
    key, label, forced_options = S.SENIOR_SENSITIVITY
    g = next(g for g in programs[key]["groups"] if g["label"] == label and g["kind"] == "choose")
    runs = []
    for o in forced_options:
        r = run(key, programs[key], graph, rates, opts, forced={g["id"]: o})
        done = [int(t) for t, n in r["distribution"].items() if t.isdigit() for _ in range(n)]
        runs.append({"forced": o, "mean_terms": round(sum(done) / len(done), 2) if done else None,
                     "counts": r["groups"][g["id"]]["counts"]})
    return {"major": key, "group": g["id"], "label": g["label"], "runs": runs}


def main():
    args = sys.argv[1:]
    sizes = [int(a) for a in args if a.isdigit()]
    paths = [a for a in args if a.endswith(".json")]
    commit = next((a.split("=", 1)[1] for a in args if a.startswith("--from-commit=")), None)
    out = Path(paths[0]) if paths else OUT
    load = getattr(S, "load_graph", None)        # an older simulator (--from-commit) has no consent assumption
    graph = load(S.GRAPH) if load else json.loads(S.GRAPH.read_text(encoding="utf-8"))
    programs = json.loads(S.PROGRAMS.read_text(encoding="utf-8"))
    rates = json.loads(S.PASS_RATES.read_text(encoding="utf-8")) if S.PASS_RATES.exists() else {}
    opts = S.default_opts(cohort=sizes[0] if sizes else S.COHORT)
    res = {k: run(k, p, graph, rates, opts) for k, p in programs.items()}
    sens = senior_sensitivity(graph, programs, rates, opts) if not commit else None
    out.parent.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256(Path(S.__file__).read_bytes()).hexdigest()[:12]      # which simulator made the counts
    sim_path = out.parent / "simulation.json"
    sim = json.loads(sim_path.read_text(encoding="utf-8"))["results"] if sim_path.exists() else {}
    match = [k for k in res if k in sim and {str(t): n for t, n in sim[k]["distribution"].items()}
             == res[k]["distribution"]]
    head = {"options": opts, "simulator_sha256": sha}
    if commit:
        head["source_commit"] = commit
        head["note"] = (f"Reconstructed after the fixes by rerunning the simulator of commit {commit} with the same "
                        f"seed and cohort size; the outputs committed before the fixes do not record which option "
                        f"each student took.")
    head["check"] = {"against": str(sim_path), "majors": len(res), "distributions_match": len(match)}
    if sens is not None and sim_path.exists():
        recorded = {tuple(r["option"]): r["mean_terms"] for r in
                    json.loads(sim_path.read_text(encoding="utf-8")).get("senior_project_sensitivity", {}).get("options", [])}
        for r in sens["runs"]:
            r["mean_matches_simulation"] = recorded.get(tuple(r["forced"])) == r["mean_terms"]
    body = {**head, "results": res}
    if sens is not None:
        body["senior_project_sensitivity"] = sens
    out.write_text(json.dumps(body, indent=2), encoding="utf-8")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
