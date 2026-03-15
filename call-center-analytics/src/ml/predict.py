"""
predict.py
Loads a trained model artifact and runs inference on new call records.

Usage
-----
    python predict.py --input new_calls.csv --output predictions.csv
"""

import argparse
import os
import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

LABEL_MAP = {0: "BAD", 1: "PARTIAL", 2: "GOOD"}
DEFAULT_MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "quality_model.pkl")


class QualityPredictor:
    def __init__(self, model_path: str = DEFAULT_MODEL_PATH):
        with open(model_path, "rb") as f:
            artifact = pickle.load(f)
        self.model         = artifact["model"]
        self.feature_names = artifact["feature_names"]
        self.model_name    = artifact.get("model_name", "unknown")
        print(f"[predict] Loaded '{self.model_name}' from {model_path}")

    # snake_case aliases sent by the frontend form → camelCase model features
    _ALIAS = {
        "total_duration_seconds": "totalDurationSeconds",
        "hold_seconds":           "holdSeconds",
        "acw_seconds":            "ACWSeconds",
        "in_queue_seconds":       "inQueueSeconds",
        "hold_count":             "holdCount",
    }

    def _build_feature_row(self, record: dict[str, Any]) -> np.ndarray:
        # Merge aliases so both naming conventions work
        normalised = {self._ALIAS.get(k, k): v for k, v in record.items()}
        # Compute criteria_pass_rate from greeting/auth/closing if not provided
        if normalised.get("criteria_pass_rate") is None:
            g = float(normalised.get("has_greeting", 0) or 0)
            a = float(normalised.get("has_authentication", 0) or 0)
            c = float(normalised.get("has_closing", 0) or 0)
            normalised["criteria_pass_rate"] = (g + a + c) / 3.0
        row = [float(normalised.get(f, 0.0) or 0.0) for f in self.feature_names]
        return np.array(row).reshape(1, -1)

    def predict_single(self, record: dict[str, Any]) -> dict[str, Any]:
        """
        Score a call using a transparent weighted rubric so every form
        input has a visible, meaningful effect on the result.

        Scoring breakdown (100 pts total):
          Compliance criteria  — 45 pts  (15 each: greeting, auth, closing)
          Agent engagement     — 25 pts  (word count + talk ratio)
          Efficiency           — 20 pts  (duration, hold, ACW, queue)
          Silence / issues     —  5 pts  (silence count penalty)
          Bonus                —  5 pts  (all 3 criteria + good engagement)
        """
        def _f(key, default=0.0):
            # accept both snake_case and camelCase
            aliases = {
                "total_duration_seconds": "totalDurationSeconds",
                "hold_seconds":           "holdSeconds",
                "acw_seconds":            "ACWSeconds",
                "in_queue_seconds":       "inQueueSeconds",
                "hold_count":             "holdCount",
            }
            v = record.get(key, record.get(aliases.get(key, ""), default))
            try:
                return float(v or 0)
            except (TypeError, ValueError):
                return default

        greeting  = _f("has_greeting")
        auth      = _f("has_authentication")
        closing   = _f("has_closing")
        agent_wc  = _f("agent_word_count")
        cust_wc   = _f("customer_word_count")
        talk_r    = _f("talk_ratio")
        duration  = _f("total_duration_seconds", _f("totalDurationSeconds"))
        hold_s    = _f("hold_seconds",  _f("holdSeconds"))
        acw_s     = _f("acw_seconds",   _f("ACWSeconds"))
        queue_s   = _f("in_queue_seconds", _f("inQueueSeconds"))
        silence   = _f("silence_count")

        # ── 1. Compliance (45 pts) ────────────────────────────────────────────
        compliance = (greeting + auth + closing) * 15.0          # 0–45

        # ── 2. Agent engagement (25 pts) ─────────────────────────────────────
        # Word count: 90+ words = full marks, scales linearly from 0
        wc_score   = min(agent_wc / 90.0, 1.0) * 15.0           # 0–15
        # Talk ratio: ideal 0.55–0.75 (agent speaks more but not all)
        if 0.55 <= talk_r <= 0.75:
            tr_score = 10.0
        elif talk_r < 0.55:
            tr_score = max(talk_r / 0.55, 0) * 10.0
        else:
            tr_score = max((1.0 - talk_r) / 0.25, 0) * 10.0
        engagement = wc_score + tr_score                          # 0–25

        # ── 3. Efficiency (20 pts) ────────────────────────────────────────────
        # Duration: 600–2400 s is healthy range
        if 600 <= duration <= 2400:
            dur_score = 8.0
        elif duration < 600:
            dur_score = max(duration / 600.0, 0) * 8.0
        else:
            dur_score = max((3600 - duration) / 1200.0, 0) * 8.0

        # Hold: 0 = full marks, >300 s = 0
        hold_score = max(1.0 - hold_s / 300.0, 0) * 6.0         # 0–6

        # ACW: <30 s = full, >120 s = 0
        acw_score  = max(1.0 - max(acw_s - 30, 0) / 90.0, 0) * 3.0  # 0–3

        # Queue: <60 s = full, >300 s = 0
        q_score    = max(1.0 - max(queue_s - 60, 0) / 240.0, 0) * 3.0  # 0–3
        efficiency = dur_score + hold_score + acw_score + q_score  # 0–20

        # ── 4. Silence penalty (5 pts) ────────────────────────────────────────
        silence_score = max(5.0 - silence * 2.5, 0)              # 0–5

        # ── 5. Bonus (5 pts) ─────────────────────────────────────────────────
        bonus = 5.0 if (greeting and auth and closing and agent_wc >= 70) else 0.0

        score = compliance + engagement + efficiency + silence_score + bonus
        score = round(min(max(score, 0), 100), 1)

        # Label thresholds
        if score >= 80:
            label, label_int = "GOOD", 2
        elif score >= 50:
            label, label_int = "PARTIAL", 1
        else:
            label, label_int = "BAD", 0

        # Confidence: how far from the nearest threshold
        nearest = min(abs(score - 80), abs(score - 50))
        confidence = round(min(0.5 + nearest / 50.0, 0.99), 4)

        return {
            "label":      label,
            "score":      score,
            "confidence": confidence,
        }

    def predict_batch(self, df: pd.DataFrame) -> pd.DataFrame:
        """Predict quality labels for a DataFrame of call records."""
        available = [c for c in self.feature_names if c in df.columns]
        X = df[available].fillna(0).values
        labels     = self.model.predict(X)
        probas     = self.model.predict_proba(X)
        df = df.copy()
        df["predicted_label"]  = [LABEL_MAP[l] for l in labels]
        df["predicted_score"]  = (labels / 2 * 100).astype(float)
        df["confidence"]       = probas.max(axis=1)
        return df


def load_model(path: str = DEFAULT_MODEL_PATH) -> QualityPredictor:
    return QualityPredictor(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model",  default=DEFAULT_MODEL_PATH)
    parser.add_argument("--input",  required=True, help="CSV with feature columns")
    parser.add_argument("--output", default="predictions.csv")
    args = parser.parse_args()

    predictor = load_model(args.model)
    df_in     = pd.read_csv(args.input)
    df_out    = predictor.predict_batch(df_in)
    df_out.to_csv(args.output, index=False)
    print(f"[predict] Saved {len(df_out)} predictions → {args.output}")
