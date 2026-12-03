"""Train and evaluate the Hemo Sense anemia classifier.

Usage:
    python -m ml.train                       # uses ml/data/anemia.csv
    python -m ml.train --csv path/to/file.csv

Steps: clean -> split (80/20, stratified) -> compare 4 algorithms with
5-fold cross-validation -> evaluate the best on the test set -> save the
model, metrics, figures and a Markdown report for the project document.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report,
                             confusion_matrix, f1_score)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

try:  # allow both "python -m ml.train" and "python ml/train.py"
    from ml.common import (ARTIFACTS_DIR, CLASSES, DATA_DIR, EXCLUDED_CLASSES,
                           FEATURES, METRICS_PATH, MODEL_PATH, PLAUSIBLE, TARGET,
                           consistency_issues)
except ImportError:  # pragma: no cover
    from common import (ARTIFACTS_DIR, CLASSES, DATA_DIR, EXCLUDED_CLASSES,
                        FEATURES, METRICS_PATH, MODEL_PATH, PLAUSIBLE, TARGET,
                        consistency_issues)

SEED = 42


def load(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path, sep=None, engine="python")  # detects "," or ";"
    df.columns = [c.strip() for c in df.columns]
    missing = [c for c in FEATURES + [TARGET] if c not in df.columns]
    if missing:
        raise SystemExit(f"Missing columns in CSV: {missing}")
    df[TARGET] = df[TARGET].astype(str).str.strip()
    return df[FEATURES + [TARGET]]


def find_imputed(df: pd.DataFrame) -> dict:
    """Detect values that were filled in for missing data (mean imputation).

    A single non-round value (3+ decimals) repeated in over 20% of rows is not
    a real measurement: it is a placeholder for a missing one.
    """
    found = {}
    for f in FEATURES:
        vc = df[f].value_counts()
        if vc.empty:
            continue
        v, n = vc.index[0], vc.iloc[0]
        decimals = len(repr(float(v)).split(".")[1].rstrip("0"))
        if n / len(df) > 0.20 and decimals >= 3:
            found[f] = {"value": float(v), "rows": int(n), "share": float(n / len(df))}
    return found


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict, list]:
    log = {"rows_raw": int(len(df)),
           "class_counts_raw": df[TARGET].value_counts().to_dict()}

    for f in FEATURES:
        df[f] = pd.to_numeric(df[f], errors="coerce")

    # 1) Placeholder values -> missing.
    imputed = find_imputed(df)
    log["imputed_values"] = imputed
    for f, info in imputed.items():
        df.loc[np.isclose(df[f], info["value"]), f] = np.nan
    # 2) HCT can be rebuilt exactly from its definition: HCT = MCV x RBC / 10.
    hct_missing = df["HCT"].isna()
    df.loc[hct_missing, "HCT"] = (df.loc[hct_missing, "MCV"] * df.loc[hct_missing, "RBC"] / 10).round(1)
    log["hct_recomputed"] = int(hct_missing.sum())
    # 3) Features still missing in over 30% of rows are left out of the model.
    model_features = [f for f in FEATURES if df[f].isna().mean() <= 0.30]
    log["excluded_features"] = [f for f in FEATURES if f not in model_features]
    log["model_features"] = model_features

    n = len(df)
    df = df.dropna(subset=model_features)
    log["dropped_missing"] = n - len(df)

    n = len(df)
    df = df.drop_duplicates(subset=model_features + [TARGET])
    log["dropped_duplicates"] = n - len(df)

    n = len(df)
    df = df[df[TARGET].isin(CLASSES)]
    log["dropped_excluded_classes"] = n - len(df)
    unknown = sorted(set(log["class_counts_raw"]) - set(CLASSES) - set(EXCLUDED_CLASSES))
    log["unknown_labels"] = unknown

    n = len(df)
    ok = np.ones(len(df), dtype=bool)
    for f in model_features:
        lo, hi = PLAUSIBLE[f]
        ok &= df[f].between(lo, hi).to_numpy()
    df = df[ok]
    log["dropped_implausible"] = n - len(df)

    n = len(df)
    mask = df.apply(lambda r: not consistency_issues(r.to_dict()), axis=1)
    log["inconsistent_examples"] = df[~mask].head(10).to_dict(orient="records")
    df = df[mask]
    log["dropped_inconsistent"] = n - len(df)

    log["rows_clean"] = int(len(df))
    log["class_counts_clean"] = df[TARGET].value_counts().to_dict()
    return df.reset_index(drop=True), log, model_features


def candidates() -> dict:
    return {
        "Decision Tree": DecisionTreeClassifier(class_weight="balanced", random_state=SEED),
        "Random Forest": RandomForestClassifier(n_estimators=300, class_weight="balanced",
                                                random_state=SEED, n_jobs=-1),
        "Gradient Boosting": HistGradientBoostingClassifier(class_weight="balanced",
                                                            random_state=SEED),
        "Logistic Regression": make_pipeline(
            StandardScaler(),
            LogisticRegression(max_iter=3000, class_weight="balanced")),
    }


def save_figures(cm: np.ndarray, labels: list[str], counts: dict, out: Path) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    files = []
    fig, ax = plt.subplots(figsize=(8, 6.5))
    ax.imshow(cm, cmap="Blues")
    short = [l.replace(" anemia", "") for l in labels]
    ax.set_xticks(range(len(labels)), short, rotation=35, ha="right")
    ax.set_yticks(range(len(labels)), short)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, cm[i, j], ha="center", va="center",
                    color="white" if cm[i, j] > cm.max() / 2 else "black")
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Actual")
    ax.set_title("Confusion matrix (test set)")
    fig.tight_layout()
    fig.savefig(out / "confusion_matrix.png", dpi=150)
    plt.close(fig)
    files.append("confusion_matrix.png")

    fig, ax = plt.subplots(figsize=(8, 4))
    names = [c for c in CLASSES if c in counts]
    ax.barh([n.replace(" anemia", "") for n in names], [counts[n] for n in names], color="#2f6fb3")
    ax.invert_yaxis()
    ax.set_xlabel("Records after cleaning")
    ax.set_title("Class distribution")
    fig.tight_layout()
    fig.savefig(out / "class_distribution.png", dpi=150)
    plt.close(fig)
    files.append("class_distribution.png")
    return files


def write_report(m: dict, out: Path) -> None:
    c = m["cleaning"]
    lines = [
        "# Hemo Sense — Model training report",
        "",
        f"Trained: {m['trained_at']}  ·  Selected model: **{m['algorithm']}**",
        "",
        "## Placeholder (imputed) values found",
        "",
        "| Feature | Repeated value | Rows | Share |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| {f} | {i['value']} | {i['rows']} | {i['share']:.1%} |"
              for f, i in c.get("imputed_values", {}).items()]
    lines += [
        "",
        f"HCT rebuilt from MCV × RBC ÷ 10 in {c.get('hct_recomputed', 0)} rows.",
        f"Features used by the model ({len(c['model_features'])}): {', '.join(c['model_features'])}.",
        f"Left out (missing in over 30% of rows): {', '.join(c['excluded_features']) or 'none'}.",
        "",
        "## Data cleaning",
        "",
        "| Step | Rows removed |",
        "| --- | --- |",
        f"| Missing values | {c['dropped_missing']} |",
        f"| Duplicate rows | {c['dropped_duplicates']} |",
        f"| Classes outside the six (Thrombocytopenia, Leukemia, ...) | {c['dropped_excluded_classes']} |",
        f"| Implausible values | {c['dropped_implausible']} |",
        f"| Inconsistent indices (MCHC / MCH / MCV) | {c['dropped_inconsistent']} |",
        "",
        f"Rows: {c['rows_raw']} raw → {c['rows_clean']} clean.",
        "",
        "| Class | Records (clean) |",
        "| --- | --- |",
    ]
    lines += [f"| {k} | {c['class_counts_clean'].get(k, 0)} |" for k in CLASSES]
    lines += ["", "## Model comparison (5-fold CV on training set)", "",
              "| Algorithm | CV macro-F1 (mean ± sd) |", "| --- | --- |"]
    for name, s in m["cv"].items():
        lines.append(f"| {name} | {s['mean']:.3f} ± {s['std']:.3f} |")
    lines += ["", "## Test-set results (selected model)", "",
              f"Accuracy: **{m['accuracy']:.3f}**  ·  Macro-F1: **{m['macro_f1']:.3f}**", "",
              "| Class | Precision | Recall | F1 | Support |", "| --- | --- | --- | --- | --- |"]
    for k in m["labels"]:
        r = m["report"][k]
        lines.append(f"| {k} | {r['precision']:.2f} | {r['recall']:.2f} | {r['f1-score']:.2f} | {int(r['support'])} |")
    lines += ["", "## Most important features (permutation importance)", "",
              "| Feature | Importance |", "| --- | --- |"]
    for f, v in sorted(m["feature_importance"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {f} | {v:.3f} |")
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def train(csv_path: Path, out: Path = ARTIFACTS_DIR) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    df, log, feats = clean(load(csv_path))
    counts = df[TARGET].value_counts()
    too_small = counts[counts < 10]
    if len(too_small):
        print(f"WARNING: very few records for {too_small.to_dict()} — results for these classes are unreliable.")
    labels = [c for c in CLASSES if c in counts.index]

    X, y = df[feats], df[TARGET]
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)

    n_splits = int(min(5, y_tr.value_counts().min()))
    cv = StratifiedKFold(n_splits=max(n_splits, 2), shuffle=True, random_state=SEED)
    cv_scores = {}
    for name, model in candidates().items():
        s = cross_val_score(model, X_tr, y_tr, cv=cv, scoring="f1_macro", n_jobs=-1)
        cv_scores[name] = {"mean": float(s.mean()), "std": float(s.std())}
        print(f"{name:20s} CV macro-F1 = {s.mean():.3f} ± {s.std():.3f}")

    best = max(cv_scores, key=lambda k: cv_scores[k]["mean"])
    model = candidates()[best].fit(X_tr, y_tr)
    pred = model.predict(X_te)
    cm = confusion_matrix(y_te, pred, labels=labels)
    perm = permutation_importance(model, X_te, y_te, scoring="f1_macro",
                                  n_repeats=10, random_state=SEED, n_jobs=-1)

    version = datetime.now().strftime("v%Y%m%d-%H%M%S")
    metrics = {
        "version": version,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "algorithm": best,
        "csv": Path(csv_path).name,
        "labels": labels,
        "cleaning": log,
        "cv": cv_scores,
        "accuracy": float(accuracy_score(y_te, pred)),
        "macro_f1": float(f1_score(y_te, pred, average="macro")),
        "report": classification_report(y_te, pred, labels=labels, output_dict=True, zero_division=0),
        "confusion_matrix": cm.tolist(),
        "feature_importance": {f: float(v) for f, v in zip(feats, perm.importances_mean)},
        "model_features": feats,
        "n_train": int(len(X_tr)), "n_test": int(len(X_te)),
    }
    metrics["figures"] = save_figures(cm, labels, log["class_counts_clean"], out)

    # Refit on all clean data for the deployed model; keep medians for explanations.
    final = candidates()[best].fit(X, y)
    bundle = {
        "model": final, "features": feats, "classes": list(final.classes_),
        "medians_by_class": df.groupby(TARGET)[feats].median().to_dict(orient="index"),
        "healthy_medians": df[df[TARGET] == "Healthy"][feats].median().to_dict()
        if "Healthy" in counts.index else df[feats].median().to_dict(),
        "version": version, "algorithm": best, "macro_f1": metrics["macro_f1"],
        "accuracy": metrics["accuracy"],
    }
    joblib.dump(bundle, out / MODEL_PATH.name)
    if best == "Decision Tree":  # the whole model as readable rules, for the report
        from sklearn.tree import export_text
        (out / "tree_rules.txt").write_text(export_text(final, feature_names=feats), encoding="utf-8")
    (out / METRICS_PATH.name).write_text(json.dumps(metrics, indent=2, ensure_ascii=False,
                                                    default=str), encoding="utf-8")
    write_report(metrics, out)
    print(f"\nSelected: {best}  |  test accuracy {metrics['accuracy']:.3f}  |  macro-F1 {metrics['macro_f1']:.3f}")
    print(f"Saved to {out}")
    return metrics


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=DATA_DIR / "anemia.csv")
    args = ap.parse_args()
    if not args.csv.exists():
        raise SystemExit(f"CSV not found: {args.csv}\nPut the Kaggle file at ml/data/anemia.csv or pass --csv.")
    train(args.csv)
