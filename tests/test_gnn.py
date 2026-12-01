"""Tests for the GNN comparison: the subgraph, the network, and the decision rule."""
import json
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from prereq.analysis.gnn import GNN, adjacency, compare, conclusion, course_nodes, verdict  # noqa: E402

PASS = {"mean": 0.02, "wins": 30, "pairs": 40, "p": 0.01}
NULL = {"mean": 0.0, "wins": 20, "pairs": 40, "p": 0.9}


def test_verdict_follows_the_decision_rule():
    assert verdict(PASS) == "the GNN passes the rule against boosted trees"
    assert verdict({**PASS, "mean": 0.005}).startswith("the GNN does not")   # gain too small
    assert verdict({**PASS, "wins": 20}).startswith("the GNN does not")      # not consistent
    assert verdict({**PASS, "p": 0.2}).startswith("the GNN does not")        # not significant


def test_conclusion_needs_the_edges_to_matter():
    # Beats boosted trees, but no better than without edges: negative.
    assert conclusion({"D - B": {"auc": PASS}, "D - E": {"auc": NULL}, "D - F": {"auc": NULL}}).startswith("negative")
    # Beats boosted trees and the edges help: the graph earns its place.
    assert conclusion({"D - B": {"auc": PASS}, "D - E": {"auc": PASS}, "D - F": {"auc": PASS}}) == "the graph earns its place"


def test_compare_counts_wins_both_ways():
    res = {"X": {"D": [{"auc": 0.8, "mae": 1.0}, {"auc": 0.7, "mae": 1.3}],
                 "B": [{"auc": 0.7, "mae": 1.1}, {"auc": 0.75, "mae": 1.2}]}}
    c = compare(res, "D", "B", "auc", True)
    assert (c["wins"], c["pairs"]) == (1, 2) and abs(c["mean"] - 0.025) < 1e-9
    assert compare(res, "D", "B", "mae", False)["wins"] == 1


def test_network_without_edges_ignores_the_graph():
    rng = np.random.default_rng(0)
    fwd = rng.random((5, 5)).astype(np.float32)
    X, tab = torch.rand(3, 5, 4), torch.rand(3, 2)
    torch.manual_seed(0)
    a = GNN(4, 2, fwd, fwd.T.copy(), edges=False)
    torch.manual_seed(0)
    b = GNN(4, 2, np.zeros_like(fwd), np.zeros_like(fwd), edges=False)
    assert torch.allclose(a(X, tab)[0], b(X, tab)[0])
    torch.manual_seed(0)
    c = GNN(4, 2, fwd, fwd.T.copy(), edges=True)
    assert not torch.allclose(a(X, tab)[0], c(X, tab)[0])
    lg, tm = c(X, tab)
    assert lg.shape == (3,) and tm.shape == (3,)


@pytest.mark.skipif(not Path("data/processed/graph.json").exists(), reason="needs the built graph")
def test_cs_subgraph():
    from prereq.analysis.q2s import transition_only
    from prereq.analysis.simulate import Curriculum
    graph = json.loads(Path("data/processed/graph.json").read_text(encoding="utf-8"))
    programs = json.loads(Path("data/processed/programs.json").read_text(encoding="utf-8"))
    cur = Curriculum(graph, programs["CS"], transition_only(graph))
    nodes, required = course_nodes(cur)
    assert "CSC 3100" in nodes and "CSC 2001" in nodes and required <= set(nodes)
    fwd, bwd, n_edges = adjacency(cur, nodes)
    assert n_edges > 0
    rows = fwd.sum(1)
    assert np.all((np.abs(rows - 1) < 1e-6) | (rows == 0))      # each course averages over its prerequisites
    i, j = nodes.index("CSC 3100"), nodes.index("CSC 2001")
    assert fwd[i, j] > 0 and bwd[j, i] > 0                      # CSC 2001 -> CSC 3100
