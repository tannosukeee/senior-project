"""Tests for the predictive-model helpers (no simulation needed)."""
import numpy as np

from prereq.analysis.predict import feature_sets, folds_for, paired, summary
from prereq.analysis.simulate import FEATURE_NAMES, TABULAR_NAMES


def test_feature_sets_keep_structure_out_of_baselines():
    sets, ablation = feature_sets()
    for name in ("units only", "GPA only", "tabular"):
        assert not set(sets[name]) & set(FEATURE_NAMES)
    assert sets["tabular + structure"] == list(TABULAR_NAMES) + list(FEATURE_NAMES)
    assert len(ablation) == 2 * len(FEATURE_NAMES)


def test_folds_are_stratified_when_possible():
    y = np.array([1] * 10 + [0] * 90)
    for _, test in folds_for(y):
        assert y[test].sum() == 2                       # every fold gets its share of late students
    y_rare = np.array([1, 1] + [0] * 98)                # too few late students: plain folds
    assert len(folds_for(y_rare)) == 5


def test_paired_and_summary():
    a = {"X": [{"auc": 0.8, "mae": 1.0}, {"auc": 0.7, "mae": 1.2}]}
    b = {"X": [{"auc": 0.7, "mae": 1.1}, {"auc": 0.7, "mae": 1.0}]}
    mean, sd, wins, n = paired(a, b, "auc", True)
    assert (mean, wins, n) == (0.05, 1, 2)
    assert paired(a, b, "mae", False)[2] == 1          # lower MAE counts as a win
    assert summary(a)["auc"][0] == 0.75
