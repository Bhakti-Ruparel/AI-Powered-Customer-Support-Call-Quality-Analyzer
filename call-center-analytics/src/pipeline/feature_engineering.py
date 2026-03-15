"""
feature_engineering.py
Feature engineering stage: temporal, duration, text, and categorical features.
"""

import re
import pandas as pd
import numpy as np

GREET_RE = re.compile(
    r"^(?:thank you for (?:calling|contacting|reaching)|good (?:morning|afternoon|evening)|hello)",
    re.IGNORECASE,
)
CLOSE_RE = re.compile(
    r"(?:have a (?:great|good)|thank you for (?:calling|contacting)|bye|take care)",
    re.IGNORECASE,
)
AUTH_RE = re.compile(
    r"(?:verif|authenticat|security purposes|date of birth|last four|employee id|network id)",
    re.IGNORECASE,
)


def add_temporal_features(df: pd.DataFrame, ts_col: str = "contactStart") -> pd.DataFrame:
    if ts_col not in df.columns:
        return df
    ts = df[ts_col]
    df["hour_of_day"] = ts.dt.hour
    df["day_of_week"] = ts.dt.dayofweek
    df["is_weekend"]  = (ts.dt.dayofweek >= 5).astype(int)
    df["month"]       = ts.dt.month
    return df


def add_duration_features(df: pd.DataFrame) -> pd.DataFrame:
    if "agentSeconds" in df.columns and "holdSeconds" in df.columns:
        df["hold_ratio"] = np.where(
            df["agentSeconds"] > 0,
            df["holdSeconds"] / df["agentSeconds"], 0.0
        )
        df["talk_time"] = (df["agentSeconds"] - df["holdSeconds"]).clip(lower=0)

    if "ACWSeconds" in df.columns and "totalDurationSeconds" in df.columns:
        df["acw_ratio"] = np.where(
            df["totalDurationSeconds"] > 0,
            df["ACWSeconds"] / df["totalDurationSeconds"], 0.0
        )

    queue_cols = [c for c in ["inQueueSeconds", "preQueueSeconds", "postQueueSeconds"] if c in df.columns]
    if queue_cols:
        df["queue_total"] = df[queue_cols].sum(axis=1)

    return df


def add_text_features(df: pd.DataFrame) -> pd.DataFrame:
    if "agent_conversation" in df.columns:
        agent = df["agent_conversation"].fillna("")
        df["agent_word_count"]     = agent.apply(lambda x: len(x.split()))
        df["agent_sentence_count"] = agent.apply(lambda x: len(re.split(r"[.!?]+", x)))
        df["silence_count"]        = agent.str.count(r"(?i)\bsilence\b")
        df["has_greeting"]         = agent.apply(lambda x: bool(GREET_RE.match(x))).astype(int)
        df["has_closing"]          = agent.apply(lambda x: bool(CLOSE_RE.search(x))).astype(int)
        df["has_authentication"]   = agent.apply(lambda x: bool(AUTH_RE.search(x))).astype(int)

    if "customer_conversation" in df.columns:
        df["customer_word_count"] = df["customer_conversation"].fillna("").apply(lambda x: len(x.split()))

    if "agent_word_count" in df.columns and "customer_word_count" in df.columns:
        total = df["agent_word_count"] + df["customer_word_count"]
        df["talk_ratio"] = np.where(total > 0, df["agent_word_count"] / total, 0.0)

    return df


def add_quality_criteria_features(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate c1/c2/c3 pass columns into a composite score."""
    criteria_cols = [c for c in df.columns if re.match(r"c\d+_.*_pass", c)]
    if criteria_cols:
        bool_cols = [c + "_b" for c in criteria_cols if c + "_b" in df.columns] or criteria_cols
        df["criteria_passed_count"] = df[bool_cols].sum(axis=1)
        df["criteria_pass_rate"]    = df["criteria_passed_count"] / len(bool_cols)
    return df


def encode_categoricals(df: pd.DataFrame, max_cardinality: int = 50) -> pd.DataFrame:
    from .cleaning import TEXT_COLS
    exclude = TEXT_COLS + ["contactId", "call_date", "quality_label"]
    cat_cols = [
        c for c in df.select_dtypes(include=["object", "category"]).columns
        if c not in exclude and df[c].nunique() <= max_cardinality
    ]
    if cat_cols:
        df = pd.get_dummies(df, columns=cat_cols, drop_first=False, dtype=int)
    return df


def run(df: pd.DataFrame, is_labelled: bool = True) -> pd.DataFrame:
    """Full feature engineering pipeline."""
    df = add_temporal_features(df)
    df = add_duration_features(df)
    df = add_text_features(df)
    if is_labelled:
        df = add_quality_criteria_features(df)
    df = encode_categoricals(df)
    print(f"[feature_engineering] Done. Shape: {df.shape}")
    return df
