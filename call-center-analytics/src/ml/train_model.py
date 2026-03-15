"""
train_model.py
Trains a call quality classification model (GOOD / PARTIAL / BAD).

Usage
-----
    python train_model.py --data ../../data/processed/call_center_labelled_processed.csv
"""

import argparse
import os
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import classification_report

# ── Feature columns used for training ────────────────────────────────────────
# Only core features that are always available (including for simulated/live records).
# Deliberately excludes one-hot encoded columns (skillName_*, campaignName_*, etc.)
# so the model works equally well on real and synthetic data.
FEATURE_COLS = [
    "totalDurationSeconds",
    "holdSeconds",
    "ACWSeconds",
    "inQueueSeconds",
    "holdCount",
    "agent_word_count",
    "customer_word_count",
    "talk_ratio",
    "has_greeting",
    "has_closing",
    "has_authentication",
    "silence_count",
    "hold_ratio",
    "acw_ratio",
    "queue_total",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "criteria_pass_rate",
]

# Map from snake_case (API/form input) → camelCase (CSV/model feature names)
ALIAS_MAP = {
    "total_duration_seconds": "totalDurationSeconds",
    "hold_seconds":           "holdSeconds",
    "acw_seconds":            "ACWSeconds",
    "in_queue_seconds":       "inQueueSeconds",
    "hold_count":             "holdCount",
}

TARGET_COL = "quality_label"   # encoded to 0=BAD, 1=PARTIAL, 2=GOOD in load_data

MODELS = {
    "logistic_regression": Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(max_iter=500, class_weight="balanced")),
    ]),
    "random_forest": RandomForestClassifier(
        n_estimators=200, class_weight="balanced", random_state=42, n_jobs=-1
    ),
    "gradient_boosting": GradientBoostingClassifier(
        n_estimators=200, learning_rate=0.05, max_depth=4, random_state=42
    ),
}


def load_data(path: str) -> tuple[np.ndarray, np.ndarray]:
    df = pd.read_csv(path)

    # Encode label
    label_map = {"BAD": 0, "PARTIAL": 1, "GOOD": 2}
    df["_label_enc"] = df[TARGET_COL].str.upper().map(label_map).fillna(1).astype(int)

    available = [c for c in FEATURE_COLS if c in df.columns]
    missing   = [c for c in FEATURE_COLS if c not in df.columns]
    if missing:
        print(f"[train] Warning: missing features {missing} — they will be skipped.")

    # Drop constant columns — they add no signal and confuse the model
    constant = [c for c in available if df[c].nunique() <= 1]
    if constant:
        print(f"[train] Dropping constant features (no variance): {constant}")
        available = [c for c in available if c not in constant]

    X = df[available].fillna(0).values
    y = df["_label_enc"].values
    print(f"[train] Loaded {len(X)} samples, {len(available)} features.")
    return X, y, available


def evaluate(model, X: np.ndarray, y: np.ndarray, name: str) -> float:
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(model, X, y, cv=cv, scoring="f1_macro")
    print(f"[train] {name} — CV F1-macro: {scores.mean():.3f} ± {scores.std():.3f}")
    return scores.mean()


def train_and_save(data_path: str, out_dir: str = "models") -> None:
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import accuracy_score

    X, y, feature_names = load_data(data_path)
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    # 80/20 stratified split — held-out test set never seen during training
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    print(f"[train] Train: {len(X_train)} samples | Test: {len(X_test)} samples")

    best_score, best_name, best_model = 0, None, None

    for name, model in MODELS.items():
        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        scores = cross_val_score(model, X_train, y_train, cv=cv, scoring="f1_macro")
        print(f"[train] {name} — CV F1-macro: {scores.mean():.3f} ± {scores.std():.3f}")
        if scores.mean() > best_score:
            best_score, best_name, best_model = scores.mean(), name, model

    print(f"\n[train] Best model: {best_name} (CV F1={best_score:.3f})")

    # Train on full training set
    best_model.fit(X_train, y_train)

    # Evaluate on held-out test set
    y_pred = best_model.predict(X_test)
    test_acc = accuracy_score(y_test, y_pred)
    print(f"\n[train] ── Held-out Test Set Results ──")
    print(f"[train] Test Accuracy : {test_acc:.4f} ({test_acc*100:.1f}%)")
    print(classification_report(y_test, y_pred, target_names=["BAD", "PARTIAL", "GOOD"]))

    # Save model + metadata
    artifact = {
        "model":         best_model,
        "feature_names": feature_names,
        "model_name":    best_name,
        "f1_macro_cv":   best_score,
        "test_accuracy": test_acc,
    }
    out_path = os.path.join(out_dir, "quality_model.pkl")
    with open(out_path, "wb") as f:
        pickle.dump(artifact, f)
    print(f"[train] Model saved → {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True, help="Path to processed CSV")
    parser.add_argument("--out",  default="models", help="Output directory for model artifact")
    args = parser.parse_args()
    train_and_save(args.data, args.out)
