"""Switch the app's frozen models between feature versions: v1 (notebook 13) and v2 (notebook 14b).

run:  uv run python -m ml.scripts.use_features status | v2 | v1

v2  copies the release from data/processed/14b_v2_release/models/ into models/, after keeping a copy of the
    current v1 files in data/processed/14b_v2_release/models_v1/. predict.py reads features_version from
    metrics.json and runs the matching feature code, so nothing else changes. Commit models/ afterwards:
    models/ is what the API serves and is in git.
v1  copies the kept v1 files back (or use git: git checkout <commit> -- backend/models).

Every copy is checked: each .joblib must match its SHA-256 in metrics.json, and the app's ModelStore must load it.
"""
import hashlib
import json
import shutil
import sys

from ml import config

RELEASE = config.PROCESSED / "14b_v2_release"
SOURCES = {"v2": RELEASE / "models", "v1": RELEASE / "models_v1"}


def version_of(folder):
    return json.loads((folder / "metrics.json").read_text()).get("features_version", 1)


def check(folder):
    """Every model file in folder matches metrics.json's SHA-256."""
    metrics = json.loads((folder / "metrics.json").read_text())
    for name, card in metrics["models"].items():
        f = folder / card["file"]
        if not f.exists() or hashlib.sha256(f.read_bytes()).hexdigest() != card["sha256"]:
            raise SystemExit(f"{f} is missing or not the file metrics.json describes")
    return metrics


def status():
    m = check(config.MODELS)
    print(f"models/: features v{m.get('features_version', 1)}, {m['input']['features']} numbers per square")
    for name, card in m["models"].items():
        print(f"  {name:8s} val F1 {card['validation']['macro_f1']:.4f} | test F1 {card['test']['macro_f1']:.4f} | {card['status']}")
    for v, src in SOURCES.items():
        print(f"{v} copy: {src if (src / 'metrics.json').exists() else 'not available'}")


def use(target):
    src = SOURCES[target]
    if not (src / "metrics.json").exists():
        hint = ("run notebook 14b_v2_release.ipynb first" if target == "v2"
                else "no kept copy: restore v1 with git (git checkout <commit> -- backend/models)")
        raise SystemExit(f"{src} not found: {hint}")
    want = 2 if target == "v2" else 1
    if version_of(src) != want:
        raise SystemExit(f"{src} holds features v{version_of(src)}, not {target}")
    if version_of(config.MODELS) == want:
        print(f"models/ already uses {target}")
        return status()
    metrics = check(src)
    if version_of(config.MODELS) == 1 and not (SOURCES["v1"] / "metrics.json").exists():
        check(config.MODELS)
        SOURCES["v1"].mkdir(parents=True, exist_ok=True)
        for f in config.MODELS.glob("*.*"):
            shutil.copy2(f, SOURCES["v1"] / f.name)
        print("kept the v1 models in", SOURCES["v1"])
    for card in metrics["models"].values():
        shutil.copy2(src / card["file"], config.MODELS / card["file"])
    shutil.copy2(src / "metrics.json", config.MODELS / "metrics.json")

    from ml.predict import ModelStore  # the app's own loader: SHA-256, scikit-learn version, feature count
    store = ModelStore()
    assert store.features_version == want
    print(f"models/ now uses {target}: {', '.join(store.names)} loaded by the app's ModelStore")
    status()
    print("next: run the tests, then commit backend/models/")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "status"
    if arg == "status":
        status()
    elif arg in SOURCES:
        use(arg)
    else:
        raise SystemExit("usage: python -m ml.scripts.use_features status | v2 | v1")
