"""The confidence cut-off (notebook 15): the app must apply exactly the rule that was scored."""
import json

import numpy as np
import pytest
from sklearn.metrics import f1_score

from ml import config
from ml.predict import ModelStore, apply_cutoff
from ml.training import LABELS

NONE = config.CLASS_TO_ID["none"]
FEAT = config.PROCESSED / "09_features"
METRICS = json.loads((config.MODELS / "metrics.json").read_text()) if (config.MODELS / "metrics.json").exists() else None


def test_low_confidence_damage_becomes_none():
    probs = np.array([[0.15, 0.1, 0.1, 0.1, 0.55],   # D00 at 0.15 < 0.2 -> none
                      [0.5, 0.1, 0.1, 0.1, 0.2],     # D00 at 0.5 stays
                      [0.1, 0.1, 0.1, 0.1, 0.6]])    # none stays none
    idx = np.array([0, 0, NONE])
    assert apply_cutoff(idx, probs, 0.2, NONE).tolist() == [NONE, 0, NONE]


def test_zero_cutoff_changes_nothing():
    rng = np.random.default_rng(0)
    probs = rng.dirichlet(np.ones(5), size=100)
    idx = rng.integers(0, 5, size=100)
    assert np.array_equal(apply_cutoff(idx, probs, 0.0, NONE), idx)


@pytest.mark.skipif(METRICS is None, reason="needs models/metrics.json")
def test_store_reads_the_cutoffs():
    store = ModelStore(verify=False)
    for name, card in METRICS["models"].items():
        assert store.cutoffs[name] == card.get("cutoff", {}).get("t", 0.0)


@pytest.mark.skipif(METRICS is None or not (FEAT / "X_v2.npy").exists() or METRICS.get("features_version") != 2,
                    reason="needs data/processed and the v2 models")
def test_app_reproduces_notebook_15_on_validation():
    """The app's own code path (ModelStore.label) on all validation squares == the cut-off's scored macro F1."""
    store = ModelStore()
    meta = np.load(FEAT / "meta.npz", allow_pickle=True)
    va = np.flatnonzero(meta["split"] == "val")
    X, y = np.asarray(np.load(FEAT / "X_v2.npy", mmap_mode="r")[va]), meta["y"][va]
    for name, card in METRICS["models"].items():
        if "cutoff" not in card:
            continue
        idx, _ = store.label(name, X)
        got = round(float(f1_score(y, idx, labels=LABELS, average="macro", zero_division=0)), 4)
        assert got == card["cutoff"]["validation"]["macro_f1"], name
