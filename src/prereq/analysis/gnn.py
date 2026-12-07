"""Does the graph earn its place? A graph neural network over per-student subgraphs against gradient
boosting on hand-crafted structural features.

Question
  The hand-crafted features (remaining float, critical courses done, dominator depth, downstream blocked)
  come from analysing the prerequisite graph with CPM and dominance. A graph neural network (GNN) could
  instead learn its own features from the raw graph and the student's course statuses. If the GNN
  predicts late graduation better, the graph carries information the hand-crafted features miss. If it
  does not, the four features already capture what matters, at a fraction of the cost.

Decision rule (fixed before running)
  The GNN "earns its place" only if, against boosted trees on tabular + hand-crafted structure, it
  (1) improves mean AUC by at least MIN_GAIN = 0.01, and
  (2) wins in at least two thirds of the (major x fold) pairs, with a Wilcoxon signed-rank p < 0.05.
  Anything else is reported as a negative result.

Data
  The simulated cohorts of prereq.analysis.simulate (same seed and cohort size, so the same students as
  predict.py), re-run here to keep each student's state at the start of semester SNAPSHOT: which
  courses are passed, which were failed and not yet retaken, and the standing level.

The per-student subgraph
  Nodes: every course in the major's required groups (all options) plus their prerequisites, catalog
  courses only. Edges: prerequisite edges between those courses. The graph is the same for every
  student of a major; the node features are the student's own:
    passed, failed and not yet retaken, required by the degree, units / 4, seasons offered / 3,
    prerequisites satisfied now, offered next term.
  No CPM or dominance output is given to the network: it has to find structure from the edges.
  "Prerequisites satisfied now" reads the AND/OR tree, which a plain edge list cannot represent.

Models (all evaluated on the same 5 stratified folds per major as predict.py)
  A  boosted trees, tabular                                   (baseline)
  B  boosted trees, tabular + hand-crafted structure          (the incumbent)
  C  boosted trees, tabular + course status vector            (no graph: which courses are passed/failed)
  D  GNN over the subgraph + tabular                          (the challenger)
  E  the same network with the edges removed + tabular        (does the network need the edges?)
  F  logistic / ridge regression, tabular + hand-crafted structure
     (added after the first majors had run: B turned out weaker than the linear models of predict.py,
     so F is needed to tell a better model class apart from a better use of the graph. The decision
     rule above is unchanged and still compares D with B.)
  The GNN: LAYERS rounds of message passing in both directions along prerequisite edges (from
  prerequisites to the course and back), mean and max pooling, the tabular features joined after
  pooling, and two heads trained together: late (logistic) and terms to degree (standardized, Huber).
  Hyperparameters are fixed in advance (below), not tuned on the test folds; each fold holds out
  VAL of its training students for early stopping, and SEEDS networks are averaged.

Run from the repo root (needs PyTorch: pip install torch):
    PYTHONPATH=src python -m prereq.analysis.gnn          # snapshot at semester 3
    PYTHONPATH=src python -m prereq.analysis.gnn 5        # snapshot at semester 5

Writes: data/processed/gnn.json, docs/analysis/gnn.md
"""
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from scipy.stats import wilcoxon
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.metrics import brier_score_loss, mean_absolute_error, roc_auc_score
from sklearn.model_selection import train_test_split

from prereq.analysis.choice import load_graph
from prereq.analysis.predict import SEED, folds_for, models
from prereq.analysis.q2s import transition_only
from prereq.analysis.simulate import (FEATURE_NAMES, GRAPH, MAX_TERMS, NOMINAL_TERMS, PASS_RATES, PROGRAMS,
                                      TABULAR_NAMES, Curriculum, State, critical_set, default_opts,
                                      seasons_of, simulate_student, units_of)

OUT_JSON = Path("data/processed/gnn{}.json")
OUT_MD = Path("docs/analysis/gnn{}.md")
SNAPSHOT = 3
COHORT = 1000                  # the cohort size the features were generated with (simulate 1000)
MIN_GAIN = 0.01
HIDDEN = 32
LAYERS = 3
EPOCHS = 120
PATIENCE = 15
BATCH = 64
LR = 3e-3
WEIGHT_DECAY = 1e-4
VAL = 0.15
SEEDS = 3
NODE_FEATURES = ["passed", "failed_pending", "required", "units", "seasons", "ready", "offered_next"]
MODELS = {"A": "boosted trees, tabular",
          "B": "boosted trees, tabular + hand-crafted structure",
          "C": "boosted trees, tabular + course status",
          "D": "GNN + tabular",
          "E": "GNN without edges + tabular",
          "F": "logistic / ridge, tabular + hand-crafted structure"}


# ---------------------------------------------------------------- data

def course_nodes(cur):
    """Required courses (every option) and their catalog prerequisites, in a fixed order."""
    preds = {}
    for s, ts in cur.out.items():
        for t in ts:
            preds.setdefault(t, set()).add(s)
    start = {c for g in cur.groups for o in g["options"] for c in o if cur.catalog(c)}
    seen, stack = set(start), list(start)
    while stack:
        for p in preds.get(stack.pop(), ()):
            if p not in seen and cur.catalog(p) and p not in cur.excluded:
                seen.add(p)
                stack.append(p)
    return sorted(seen), start


def adjacency(cur, nodes):
    """Row-normalized message matrices: forward (prerequisite -> course) and backward."""
    idx = {c: i for i, c in enumerate(nodes)}
    A = np.zeros((len(nodes), len(nodes)), dtype=np.float32)       # A[t, s] = 1 when s is a prerequisite of t
    for s in nodes:
        for t in cur.out.get(s, ()):
            if t in idx:
                A[idx[t], idx[s]] = 1.0
    fwd = A / np.maximum(A.sum(1, keepdims=True), 1)
    bwd = A.T / np.maximum(A.T.sum(1, keepdims=True), 1)
    return fwd, bwd, int(A.sum())


def node_matrix(cur, nodes, required, state, next_season):
    s = State(cur, state["done"], state["level"])
    X = np.zeros((len(nodes), len(NODE_FEATURES)), dtype=np.float32)
    for i, c in enumerate(nodes):
        node = cur.byid.get(c)
        t = cur.tree(c)
        seas = seasons_of(node)
        X[i] = [c in state["done"], c in state["failed_open"], c in required, units_of(node) / 4,
                len(seas) / 3, c not in state["done"] and (not t or s.satisfied(t)), next_season in seas]
    return X


def build_major(graph, key, program, rates, snapshot):
    """Re-run the simulator (same seed, same students as predict.py) and keep each student's state."""
    excluded = transition_only(graph)
    cur = Curriculum(graph, program, excluded)
    crit = critical_set(cur)
    opts = default_opts(cohort=COHORT)
    rng = random.Random(f"{opts['seed']}-{key}-{opts['base_pass']}")
    nodes, required = course_nodes(cur)
    fwd, bwd, n_edges = adjacency(cur, nodes)
    seasons = ["SP", "F"]
    rows, nodex, status = [], [], []
    for i in range(opts["cohort"]):
        states = []
        r = simulate_student(cur, crit, rates, rng, opts, None, i, states)
        if len(r["rows"]) < snapshot:
            continue
        row, st = r["rows"][snapshot - 1], states[snapshot - 1]
        rows.append(row)
        nodex.append(node_matrix(cur, nodes, required, st, row["season"]))
        status.append(np.concatenate([[c in st["done"] for c in nodes], [c in st["failed_open"] for c in nodes]]))
    tab = np.array([[r[c] for c in TABULAR_NAMES] for r in rows], dtype=np.float32)
    struct = np.array([[r[c] for c in FEATURE_NAMES] for r in rows], dtype=np.float32)
    y_late = np.array([r["late"] for r in rows])
    y_terms = np.array([float(r["terms_to_degree"]) if r["terms_to_degree"] != "" else MAX_TERMS + 1
                        for r in rows], dtype=np.float32)
    return {"nodes": nodes, "edges": n_edges, "fwd": fwd, "bwd": bwd, "X": np.stack(nodex), "tab": tab,
            "struct": struct, "status": np.array(status, dtype=np.float32), "y_late": y_late, "y_terms": y_terms}


# ---------------------------------------------------------------- the network

class GNN(torch.nn.Module):
    def __init__(self, n_node_feat, n_tab, fwd, bwd, edges=True, hidden=HIDDEN, layers=LAYERS):
        super().__init__()
        z = torch.zeros_like(torch.as_tensor(fwd))
        self.register_buffer("fwd", torch.as_tensor(fwd) if edges else z)
        self.register_buffer("bwd", torch.as_tensor(bwd) if edges else z)
        self.inp = torch.nn.Linear(n_node_feat, hidden)
        self.self_w = torch.nn.ModuleList(torch.nn.Linear(hidden, hidden) for _ in range(layers))
        self.fwd_w = torch.nn.ModuleList(torch.nn.Linear(hidden, hidden, bias=False) for _ in range(layers))
        self.bwd_w = torch.nn.ModuleList(torch.nn.Linear(hidden, hidden, bias=False) for _ in range(layers))
        self.head = torch.nn.Sequential(torch.nn.Linear(2 * hidden + n_tab, hidden), torch.nn.ReLU(),
                                        torch.nn.Linear(hidden, 2))

    def forward(self, X, tab):
        h = torch.relu(self.inp(X))                                   # (batch, nodes, hidden)
        for s, f, b in zip(self.self_w, self.fwd_w, self.bwd_w):
            msg = s(h) + f(torch.matmul(self.fwd, h)) + b(torch.matmul(self.bwd, h))
            h = h + torch.relu(msg)                                   # residual: deep chains need several rounds
        pooled = torch.cat([h.mean(1), h.max(1).values, tab], dim=1)
        out = self.head(pooled)
        return out[:, 0], out[:, 1]                                   # late logit, standardized terms


def train_gnn(data, train, test, edges, seed):
    torch.manual_seed(seed)
    np.random.seed(seed)
    X = torch.as_tensor(data["X"])
    tab_mu, tab_sd = data["tab"][train].mean(0), data["tab"][train].std(0) + 1e-6
    tab = torch.as_tensor((data["tab"] - tab_mu) / tab_sd)
    t_mu, t_sd = data["y_terms"][train].mean(), data["y_terms"][train].std() + 1e-6
    y_late = torch.as_tensor(data["y_late"], dtype=torch.float32)
    y_terms = torch.as_tensor((data["y_terms"] - t_mu) / t_sd)
    strat = data["y_late"][train] if min(np.bincount(data["y_late"][train], minlength=2)) >= 2 else None
    tr, va = train_test_split(train, test_size=VAL, random_state=seed, stratify=strat)
    net = GNN(X.shape[2], tab.shape[1], data["fwd"], data["bwd"], edges)
    opt = torch.optim.Adam(net.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    bce, huber = torch.nn.BCEWithLogitsLoss(), torch.nn.SmoothL1Loss()

    def loss_on(idx):
        lg, tm = net(X[idx], tab[idx])
        return bce(lg, y_late[idx]) + 0.5 * huber(tm, y_terms[idx])

    best, best_state, wait = float("inf"), None, 0
    gen = np.random.default_rng(seed)
    for _ in range(EPOCHS):
        net.train()
        order = gen.permutation(tr)
        for k in range(0, len(order), BATCH):
            opt.zero_grad()
            loss_on(order[k:k + BATCH]).backward()
            opt.step()
        net.eval()
        with torch.no_grad():
            v = float(loss_on(va))
        if v < best - 1e-4:
            best, best_state, wait = v, {k: t.clone() for k, t in net.state_dict().items()}, 0
        else:
            wait += 1
            if wait >= PATIENCE:
                break
    net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        lg, tm = net(X[test], tab[test])
    return torch.sigmoid(lg).numpy(), tm.numpy() * t_sd + t_mu


def n_params(data, edges=True):
    net = GNN(data["X"].shape[2], data["tab"].shape[1], data["fwd"], data["bwd"], edges)
    return sum(p.numel() for p in net.parameters())


# ---------------------------------------------------------------- evaluation

def scores(y_late, y_terms, prob, terms):
    two = len(set(y_late)) == 2
    return {"auc": roc_auc_score(y_late, prob) if two else float("nan"),
            "brier": brier_score_loss(y_late, prob), "mae": mean_absolute_error(y_terms, terms)}


def gbm(A, data, train, test):
    yl, yt = data["y_late"], data["y_terms"]
    if len(set(yl[train])) == 2:
        prob = HistGradientBoostingClassifier(random_state=SEED).fit(A[train], yl[train]).predict_proba(A[test])[:, 1]
    else:
        prob = np.full(len(test), yl[train].mean())
    terms = HistGradientBoostingRegressor(random_state=SEED).fit(A[train], yt[train]).predict(A[test])
    return prob, terms


def linear(A, data, train, test):
    mk_reg, mk_cls = models()["linear"]
    yl, yt = data["y_late"], data["y_terms"]
    prob = (mk_cls().fit(A[train], yl[train]).predict_proba(A[test])[:, 1] if len(set(yl[train])) == 2
            else np.full(len(test), yl[train].mean()))
    return prob, mk_reg().fit(A[train], yt[train]).predict(A[test])


def compare(res, a, b, key, higher_better):
    """a - b over every (major, fold) pair where the metric is defined: mean, sd, wins, pairs, Wilcoxon p."""
    d = np.array([x[key] - y[key] for m in res for x, y in zip(res[m][a], res[m][b])])
    d = d[~np.isnan(d)]
    wins = int(np.sum(d > 0) if higher_better else np.sum(d < 0))
    p = float(wilcoxon(d).pvalue) if len(d) > 0 and np.any(d != 0) else 1.0
    return {"mean": round(float(d.mean()), 4), "sd": round(float(d.std()), 4), "wins": wins, "pairs": int(len(d)),
            "p": round(p, 4)}


def attribution(comps):
    """What the controls say about where any gain comes from (reported next to the verdict)."""
    de, df = comps["D - E"]["auc"], comps["D - F"]["auc"]
    edges = de["mean"] >= MIN_GAIN and de["p"] < 0.05
    cls = df["mean"] >= MIN_GAIN and df["p"] < 0.05
    if edges and cls:
        return "the edges help the network, and the GNN also beats the best hand-crafted model"
    if edges:
        return ("the edges help the network, but the GNN does not beat logistic regression on the "
                "hand-crafted features")
    if cls:
        return ("the GNN beats logistic regression on the hand-crafted features, but the same network without "
                "edges does as well, so the gain comes from the network, not the graph")
    return ("removing the edges does not hurt the network, and logistic regression on the four hand-crafted "
            "features does as well as the GNN: any gain over boosted trees comes from the model class, not the graph")


def verdict(c):
    """The decision rule from the module docstring, applied to compare(D, B, 'auc')."""
    earns = c["mean"] >= MIN_GAIN and c["wins"] >= 2 * c["pairs"] / 3 and c["p"] < 0.05
    return ("the GNN passes the rule against boosted trees" if earns
            else "the GNN does not pass the rule against boosted trees")


def conclusion(comps):
    """The finding: the graph earns its place only if the GNN passes the rule AND the controls credit the edges."""
    de, df = comps["D - E"]["auc"], comps["D - F"]["auc"]
    graph_helps = de["mean"] >= MIN_GAIN and de["p"] < 0.05 and df["mean"] >= 0
    if verdict(comps["D - B"]["auc"]).startswith("the GNN passes") and graph_helps:
        return "the graph earns its place"
    return "negative result: the graph does not earn its place"


def run(snapshot):
    graph = load_graph(GRAPH)
    programs = json.loads(PROGRAMS.read_text(encoding="utf-8"))
    rates = json.loads(PASS_RATES.read_text(encoding="utf-8")) if PASS_RATES.exists() else {}
    torch.set_num_threads(max(1, torch.get_num_threads()))
    res, info, timing = {}, {}, {k: 0.0 for k in MODELS}
    for key, program in programs.items():
        t0 = time.time()
        data = build_major(graph, key, program, rates, snapshot)
        info[key] = {"students": int(len(data["y_late"])), "late_rate": round(float(data["y_late"].mean()), 3),
                     "nodes": len(data["nodes"]), "edges": data["edges"]}
        inputs = {"A": data["tab"], "B": np.hstack([data["tab"], data["struct"]]),
                  "C": np.hstack([data["tab"], data["status"]])}
        res[key] = {k: [] for k in MODELS}
        for fold, (train, test) in enumerate(folds_for(data["y_late"])):
            yl, yt = data["y_late"][test], data["y_terms"][test]
            for k, A in inputs.items():
                t = time.time()
                res[key][k].append(scores(yl, yt, *gbm(A, data, train, test)))
                timing[k] += time.time() - t
            t = time.time()
            res[key]["F"].append(scores(yl, yt, *linear(inputs["B"], data, train, test)))
            timing["F"] += time.time() - t
            for k, edges in (("D", True), ("E", False)):
                t = time.time()
                outs = [train_gnn(data, train, test, edges, SEED + 97 * fold + s) for s in range(SEEDS)]
                prob = np.mean([o[0] for o in outs], axis=0)
                terms = np.mean([o[1] for o in outs], axis=0)
                res[key][k].append(scores(yl, yt, prob, terms))
                timing[k] += time.time() - t
        info[key]["gnn_params"] = n_params(data)
        auc = {k: np.nanmean([f["auc"] for f in res[key][k]]) for k in MODELS}
        print(f"{key:5} nodes {len(data['nodes']):3}  " + "  ".join(f"{k} {v:.3f}" for k, v in auc.items())
              + f"  ({time.time() - t0:.0f}s)")
    summary = {k: {m: [round(float(np.mean([np.nanmean([f[m] for f in res[mj][k]]) for mj in res])), 4)]
                   for m in ("auc", "brier", "mae")} for k in MODELS}
    comps = {}
    for a, b in (("D", "B"), ("D", "F"), ("D", "E"), ("D", "C"), ("F", "B"), ("B", "A"), ("C", "A")):
        comps[f"{a} - {b}"] = {"auc": compare(res, a, b, "auc", True), "brier": compare(res, a, b, "brier", False),
                               "mae": compare(res, a, b, "mae", False)}
    out = {"snapshot": snapshot, "cohort": COHORT, "decision_rule": {"min_gain": MIN_GAIN, "wins": "2/3", "p": 0.05},
           "hyperparameters": {"hidden": HIDDEN, "layers": LAYERS, "epochs": EPOCHS, "patience": PATIENCE,
                               "batch": BATCH, "lr": LR, "weight_decay": WEIGHT_DECAY, "val": VAL, "seeds": SEEDS},
           "node_features": NODE_FEATURES, "majors": info, "models": MODELS, "summary": summary,
           "per_major_auc": {mj: {k: round(float(np.nanmean([f["auc"] for f in res[mj][k]])), 3) for k in MODELS}
                             for mj in res},
           "comparisons": comps, "seconds": {k: round(v, 1) for k, v in timing.items()},
           "verdict": verdict(comps["D - B"]["auc"]), "attribution": attribution(comps),
           "conclusion": conclusion(comps)}
    print("D - B AUC:", comps["D - B"]["auc"], "->", out["verdict"])
    print("controls:", out["attribution"])
    print("conclusion:", out["conclusion"])
    return out


# ---------------------------------------------------------------- report

def fmt_p(p):
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def write_report(out, suffix):
    c = out["comparisons"]
    L = [f"# Does the graph earn its place? (snapshot: start of semester {out['snapshot']})", "",
         "Generated by `prereq.analysis.gnn` from the simulated cohorts. Numbers describe the simulator, not real "
         "Cal Poly students.", "",
         f"## Conclusion: {out['conclusion']}", "",
         f"- Decision rule (fixed before running): {out['verdict']}.",
         f"- Controls: {out['attribution']}.", ""]
    if c["F - B"]["auc"]["mean"] >= MIN_GAIN:
        L += [
         "The rule as written compared the GNN only with boosted trees (B). Boosted trees with default settings turn "
         "out to be a weak baseline on these data, so a network passes the rule just by being a smoother model. The "
         "two controls, the same network without edges (E) and logistic regression on the same four hand-crafted "
         "features (F), test what the rule was meant to test. Both are reported, and the conclusion follows the "
         "controls. A lesson for the method: a model comparison needs an architecture control, not only a baseline.",
         ""]
    m = c["D - F"]["mae"]
    if m["mean"] < 0 and m["wins"] >= 2 * m["pairs"] / 3:
        L += [f"One small, consistent difference: for terms to degree the GNN's error is lower than ridge regression's "
              f"by {-m['mean']:.3f} terms on average ({m['wins']}/{m['pairs']} pairs), a few days over a whole degree "
              f"at most, far too small to matter for advising.", ""]
    L += [
         f"Decision rule, fixed before running: the GNN earns its place only if, against boosted trees on tabular + "
         f"hand-crafted structure (B), it improves mean AUC by at least {MIN_GAIN}, wins in at least two thirds of "
         f"the (major x fold) pairs, and the Wilcoxon signed-rank p is below 0.05.", "",
         "## Models", "", "| | model | AUC | Brier | MAE (terms) | training time (s) |", "|---|---|---|---|---|---|"]
    for k, name in out["models"].items():
        s = out["summary"][k]
        L.append(f"| {k} | {name} | {s['auc'][0]:.3f} | {s['brier'][0]:.4f} | {s['mae'][0]:.3f} | {out['seconds'][k]} |")
    L += ["", "Means over majors of each major's 5-fold mean.", "",
          "## Paired comparisons", "",
          "Every (major x fold) pair is one comparison. Positive AUC and negative Brier or MAE mean the first model "
          "is better. Wins count pairs where the first model is better; p is the Wilcoxon signed-rank test.", "",
          "| comparison | AUC diff | sd | wins | p | Brier diff | MAE diff | MAE wins |", "|---|---|---|---|---|---|---|---|"]
    labels = {"D - B": "GNN vs boosted trees on hand-crafted (the question)",
              "D - F": "GNN vs logistic on hand-crafted", "F - B": "logistic vs boosted trees, same features",
              "D - C": "GNN vs course status, no graph",
              "D - E": "GNN vs GNN without edges", "B - A": "hand-crafted vs tabular only",
              "C - A": "course status vs tabular only"}
    for name, v in c.items():
        a, b, m = v["auc"], v["brier"], v["mae"]
        L.append(f"| {labels[name]} ({name}) | {a['mean']:+.4f} | {a['sd']:.4f} | {a['wins']}/{a['pairs']} | {fmt_p(a['p'])} | "
                 f"{b['mean']:+.4f} | {m['mean']:+.4f} | {m['wins']}/{m['pairs']} |")
    L += ["", "## By major (AUC)", "", "| major | students | late | nodes | edges | " + " | ".join(out["models"]) + " |",
          "|---" * (5 + len(out["models"])) + "|"]
    for mj, a in out["per_major_auc"].items():
        i = out["majors"][mj]
        L.append(f"| {mj} | {i['students']} | {i['late_rate']:.0%} | {i['nodes']} | {i['edges']} | "
                 + " | ".join("n/a" if np.isnan(a[k]) else f"{a[k]:.3f}" for k in out["models"]) + " |")
    h = out["hyperparameters"]
    L += ["", "## Setup", "",
          f"- Per-student subgraph: the major's required courses (all options) and their catalog prerequisites; "
          f"prerequisite edges. Node features: {', '.join(out['node_features'])}.",
          f"- GNN: {h['layers']} rounds of message passing (prerequisite to course and back, residual), hidden size "
          f"{h['hidden']}, mean and max pooling, tabular features joined after pooling, two heads (late, terms). "
          f"Adam, learning rate {h['lr']}, weight decay {h['weight_decay']}, batch {h['batch']}, up to {h['epochs']} "
          f"epochs with early stopping (patience {h['patience']}) on {h['val']:.0%} of each training fold, "
          f"{h['seeds']} networks averaged. Fixed in advance, not tuned on the test folds.",
          "- Boosted trees: scikit-learn HistGradientBoosting with default settings, as in predict.md.",
          "- Folds: the same 5 stratified folds per major as predict.md.", "",
          "## How to read this", "",
          "- D - B is the question. A gain below the threshold, or one that is not consistent across majors and "
          "folds, means the GNN does not justify its cost: more parameters, PyTorch, and much longer training "
          "for the same predictions.",
          "- D - F and F - B separate the model class from the features: boosted trees with default settings are "
          "weaker than logistic regression on these smooth simulated data, so beating B alone does not show "
          "that the graph helps.",
          "- D - E separates the network from the graph: if the GNN without edges does as well, the network is "
          "using which courses are passed or failed, not how they are connected.",
          "- C - A asks whether the raw course statuses alone (no graph, no CPM) already add what the hand-crafted "
          "features add (B - A).",
          "- A negative result is a finding: four interpretable features computed by CPM and dominance capture "
          "what a learned graph model can find in these data.", "",
          "## Limits", "",
          "- The students are simulated, and the simulator itself decides with the planner's CPM rule which "
          "courses to take. That favours features built from the same CPM, so the hand-crafted features have "
          "a home advantage here; real transcripts could behave differently.",
          "- One GNN design with fixed hyperparameters. A different architecture or more tuning could change "
          "the numbers; the comparison is between reasonable defaults on both sides, not the best possible model.",
          "- In majors where almost every simulated student is late (CPE, EE, ME), AUC is computed on very few "
          "on-time students and is noisy for every model."]
    OUT_MD.with_name(OUT_MD.name.format(suffix)).write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    snapshot = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else SNAPSHOT
    suffix = "" if snapshot == SNAPSHOT else f"_s{snapshot}"
    out = run(snapshot)
    path = OUT_JSON.with_name(OUT_JSON.name.format(suffix))
    path.write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    write_report(out, suffix)
    print(f"-> {path}, {OUT_MD.with_name(OUT_MD.name.format(suffix))}")


if __name__ == "__main__":
    main()
