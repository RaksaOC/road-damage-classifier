"""The CNN of notebook 11_4_cnn, as the app runs it: models/cnn/cnn.onnx with ONNX Runtime on the CPU.

The notebook trains the network with PyTorch (optional `dl` dependency group), exports it to ONNX and checks that
this file gives the same answers. The app only needs onnxruntime, so the server image stays small.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ml import config

FOLDER = config.MODELS / "cnn"


def to_input(squares: np.ndarray) -> np.ndarray:
    """(N, 80, 80, 3) uint8 squares -> (N, 3, 80, 80) float32 in 0-1: the notebook's input step (no augmentation)."""
    return np.ascontiguousarray(squares.transpose(0, 3, 1, 2), dtype=np.float32) / 255.0


def softmax(logits: np.ndarray) -> np.ndarray:
    e = np.exp(logits - logits.max(1, keepdims=True))
    return e / e.sum(1, keepdims=True)


class CnnModel:
    """models/cnn/: the exported network and its card (metrics.json), checked by SHA-256 and loaded once."""

    def __init__(self, folder: Path = FOLDER, verify: bool = True):
        import onnxruntime as ort

        meta = json.loads((folder / "metrics.json").read_text())
        assert meta["classes"] == config.CLASSES
        self.card = meta["model"]
        path = folder / self.card["file"]
        if verify and hashlib.sha256(path.read_bytes()).hexdigest() != self.card["sha256"]:
            raise RuntimeError(f"{path.name} is not the file tested in notebook 11_4_cnn (SHA-256 differs)")
        self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def predict_proba_array(self, squares: np.ndarray) -> np.ndarray:
        """(N, 80, 80, 3) uint8 -> (N, 5) class probabilities, in config.CLASSES order."""
        return softmax(self.session.run(None, {self.input_name: to_input(squares)})[0])

    def predict_proba(self, squares: list[Image.Image]) -> np.ndarray:
        """The 40 squares of one frame -> (40, 5) class probabilities."""
        return self.predict_proba_array(np.stack([np.asarray(s.convert("RGB"), dtype=np.uint8) for s in squares]))
