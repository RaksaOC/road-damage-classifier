"""The only place the app touches the models: photo -> 40 squares -> features -> every frozen model,
plus the CNN (models/cnn/, notebook 11_4_cnn), which reads the 40 squares themselves.

Loads models/*.joblib once (they were frozen and tested in notebook 13) and checks them against
metrics.json, so the app can't silently run a model that differs from the tested one.
"""
import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import joblib
import numpy as np
import sklearn
from PIL import Image
from sklearn.svm import SVC

from ml import config, features, features_v2, photo

log = logging.getLogger("rdc")

N_FEATURES = {1: features.N_FEATURES, 2: features_v2.N_FEATURES}


def frame_features(frame: Image.Image, version: int) -> np.ndarray:
    """640 x 400 frame -> (40, n) features, row by row, with the feature code of the given version.

    v1 (ml/features.py): each square on its own, with the photo's average brightness.
    v2 (ml/features_v2.py): extract_photo(), which also uses the photo's average colour and each square's position.
    """
    if version == 2:
        return features_v2.extract_photo(frame)
    if not isinstance(frame, Image.Image):
        frame = Image.fromarray(np.asarray(frame, dtype=np.uint8))
    mean = features.photo_brightness(frame)
    return np.stack([features.extract(sq, mean) for sq in photo.squares(frame)])


def apply_cutoff(idx: np.ndarray, probs: np.ndarray, t: float, none: int) -> np.ndarray:
    """Notebook 15's rule: a damage label whose probability is below t becomes 'none' (t = 0 changes nothing)."""
    conf = probs[np.arange(len(idx)), idx]
    return np.where((idx != none) & (conf < t), none, idx)


@dataclass(frozen=True)
class ModelPrediction:
    """One model's answer for the 40 squares, in square order (row by row)."""
    labels: list[str]  # class name per square
    confidence: list[float]  # probability of the chosen class
    probs: list[list[float]]  # 5 probabilities per square, in config.CLASSES order
    ms: float


@dataclass(frozen=True)
class PhotoPrediction:
    frame: Image.Image  # the 640 x 400 frame the models saw
    original_size: tuple[int, int]
    models: dict[str, ModelPrediction]
    timings_ms: dict[str, float] = field(default_factory=dict)  # crop, resize, squares, features, models


class ModelStore:
    """The frozen models in models/, loaded once."""

    def __init__(self, models_dir: Path = config.MODELS, verify: bool = True):
        self.dir = models_dir
        meta_path = models_dir / "metrics.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"{meta_path} is missing: run notebook 13_final_test.ipynb first")
        self.metrics = json.loads(meta_path.read_text())
        trained = self.metrics["versions"]["scikit-learn"]
        if trained != sklearn.__version__:
            raise RuntimeError(f"models were saved with scikit-learn {trained}, this is {sklearn.__version__}: "
                               "run `uv sync` so both match")
        self.pipes = {}
        for name, card in self.metrics["models"].items():
            path = models_dir / card["file"]
            if verify and hashlib.sha256(path.read_bytes()).hexdigest() != card["sha256"]:
                raise RuntimeError(f"{path.name} is not the file tested in notebook 13 (SHA-256 differs)")
            self.pipes[name] = joblib.load(path)
        self.classes = self.metrics["classes"]
        assert self.classes == config.CLASSES
        self.none = self.classes.index("none")
        # confidence cut-off per model (metrics.json "cutoff", picked in notebook 15); 0 = none
        self.cutoffs = {name: float(card.get("cutoff", {}).get("t", 0.0)) for name, card in self.metrics["models"].items()}
        n = N_FEATURES[self.features_version]
        if self.metrics["input"]["features"] != n:
            raise RuntimeError(f"metrics.json says {self.metrics['input']['features']} features, "
                               f"features v{self.features_version} makes {n}")

        # The CNN (models/cnn/): optional, so the feature models still run if its folder or onnxruntime is missing.
        self.cnn, self.cnn_error = None, None
        if (models_dir / "cnn" / "metrics.json").exists():
            try:
                from ml.cnn import CnnModel
                self.cnn = CnnModel(models_dir / "cnn", verify)
            except Exception as e:
                self.cnn_error = f"models/cnn/ not loaded: {e}"
                log.warning(self.cnn_error)

    @property
    def names(self) -> list[str]:
        return list(self.pipes) + (["cnn"] if self.cnn else [])

    @property
    def cards(self) -> dict[str, dict]:
        """Every loaded model's card: the feature models' from metrics.json, the CNN's from models/cnn/."""
        return self.metrics["models"] | ({"cnn": self.cnn.card} if self.cnn else {})

    @property
    def features_version(self) -> int:
        """Which feature code the frozen models were trained on (metrics.json; v1 files have no field)."""
        return self.metrics.get("features_version", 1)

    def features(self, frame: Image.Image) -> np.ndarray:
        """(40, n): the same feature code as training, picked by metrics.json's features_version."""
        return frame_features(frame, self.features_version)

    def label(self, name: str, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """One model on (n, features): class index per row (after its cut-off) and (n, 5) probabilities."""
        pipe = self.pipes[name]
        # predict_proba's columns follow pipe.classes_ (integers 0-4); map them back to CLASSES order
        probs = np.zeros((len(X), len(self.classes)))
        probs[:, pipe.classes_] = pipe.predict_proba(X)
        if isinstance(pipe[-1], SVC):
            # SVC: predict() uses the decision function, predict_proba() a calibrated estimate that can
            # disagree with it. The label must be the one notebook 13 tested, so it comes from predict().
            idx = np.asarray(pipe.predict(X))
        else:
            idx = probs.argmax(1)
        return apply_cutoff(idx, probs, self.cutoffs[name], self.none), probs

    def predict(self, img: Image.Image) -> PhotoPrediction:
        t, timings = time.perf_counter(), {}

        def lap(name):
            nonlocal t
            now = time.perf_counter()
            timings[name] = round((now - t) * 1000, 2)
            t = now

        cropped = photo.crop(img); lap("crop")
        frame = photo.resize(cropped); lap("resize")
        squares = photo.squares(frame); lap("squares")  # the CNN reads these; features() cuts its own
        X = self.features(frame); lap("features")  # v1 or v2, from metrics.json

        out = {}
        for name in self.pipes:
            idx, probs = self.label(name, X)
            lap(f"model_{name}")
            out[name] = ModelPrediction(labels=[self.classes[i] for i in idx],
                                        confidence=[round(float(probs[k, i]), 4) for k, i in enumerate(idx)],
                                        probs=np.round(probs, 4).tolist(), ms=timings[f"model_{name}"])
        if self.cnn:  # no features: the network reads the 40 colour squares
            probs = self.cnn.predict_proba(squares)
            idx = probs.argmax(1)
            lap("model_cnn")
            out["cnn"] = ModelPrediction(labels=[self.classes[i] for i in idx],
                                         confidence=[round(float(probs[k, i]), 4) for k, i in enumerate(idx)],
                                         probs=np.round(probs, 4).tolist(), ms=timings["model_cnn"])
        return PhotoPrediction(frame=frame, original_size=img.size, models=out, timings_ms=timings)
