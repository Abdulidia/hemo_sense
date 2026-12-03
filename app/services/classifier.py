"""Prediction service: loads the trained model (or falls back to rules)."""
from __future__ import annotations

import threading

import joblib
import pandas as pd

from ml.common import CLASSES, FEATURES, MODEL_PATH, rule_based

_lock = threading.Lock()
_bundle = None
_loaded_mtime = None


def _load():
    """Load the model bundle; reload automatically after retraining."""
    global _bundle, _loaded_mtime
    with _lock:
        if not MODEL_PATH.exists():
            _bundle, _loaded_mtime = None, None
            return None
        mtime = MODEL_PATH.stat().st_mtime
        if _bundle is None or mtime != _loaded_mtime:
            _bundle = joblib.load(MODEL_PATH)
            _loaded_mtime = mtime
        return _bundle


def model_info() -> dict | None:
    b = _load()
    if not b:
        return None
    info = {k: b[k] for k in ("version", "algorithm", "macro_f1", "accuracy")}
    info["features"] = b["features"]
    return info


def predict(values: dict, sex: str | None = None) -> dict:
    """Return the predicted class, per-class probabilities and an explanation.

    Explanation for the ML model is local: each feature in turn is replaced by
    the median of healthy records, and the drop in the predicted class's
    probability measures how much that value pushed the decision.
    """
    row = {f: (float(values[f]) if values.get(f) is not None else None) for f in FEATURES}
    b = _load()
    if b is None:
        label, reasons = rule_based(row, sex)
        return {
            "label": label, "rule_label": label, "confidence": None,
            "probabilities": {}, "method": "rules", "model_version": "rules-v1",
            "contributions": [], "reasons": reasons, "tree_path": [],
        }

    model = b["model"]
    feats = b["features"]  # the subset the model was trained on
    X = pd.DataFrame([row], columns=feats)
    proba = model.predict_proba(X)[0]
    classes = list(model.classes_)
    i = int(proba.argmax())
    label = classes[i]

    base = b["healthy_medians"]
    variants = []
    for f in feats:
        r = {k: row[k] for k in feats}
        r[f] = base[f]
        variants.append(r)
    pv = model.predict_proba(pd.DataFrame(variants, columns=feats))[:, i]
    contrib = sorted(
        ({"feature": f, "value": row[f], "impact": float(proba[i] - p)} for f, p in zip(feats, pv)),
        key=lambda d: -d["impact"],
    )
    rule_label, reasons = rule_based(row, sex)
    path = tree_path(model, feats, X)
    return {
        "tree_path": path,
        "rule_label": rule_label,
        "label": label,
        "confidence": float(proba[i]),
        "probabilities": {c: float(p) for c, p in sorted(zip(classes, proba), key=lambda t: -t[1])},
        "method": "ml",
        "model_version": b["version"],
        "contributions": [c for c in contrib if c["impact"] > 0.01][:5],
        "reasons": reasons,
    }


def tree_path(model, feats, X) -> list[str]:
    """For a decision tree: the exact conditions this sample passed through."""
    from sklearn.tree import DecisionTreeClassifier
    if not isinstance(model, DecisionTreeClassifier):
        return []
    t = model.tree_
    nodes = model.decision_path(X).indices
    steps = []
    for n in nodes:
        if t.children_left[n] == t.children_right[n]:  # leaf
            continue
        f = feats[t.feature[n]]
        thr = t.threshold[n]
        v = float(X.iloc[0][f])
        steps.append(f"{f} = {v:g} {'≤' if v <= thr else '>'} {thr:.2f}")
    return steps


__all__ = ["predict", "model_info", "CLASSES"]
