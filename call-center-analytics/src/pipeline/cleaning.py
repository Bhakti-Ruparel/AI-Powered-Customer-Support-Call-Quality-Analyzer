"""
cleaning.py
Cleaning stage of the ETL pipeline.
Handles type casting, deduplication, text normalisation, and dropping
columns with excessive missing values.
"""

import re
import pandas as pd

# ── Column groups ─────────────────────────────────────────────────────────────
BOOL_COLS = [
    "abandoned", "isActive", "isLogged", "isOutbound",
    "isRefused", "isShortAbandon", "isTakeover", "isWarehoused",
    "c1_greeting_pass", "c2_authentication_pass", "c3_offer_assistance_pass",
]

DATETIME_COLS = [
    "contactStart", "dateACWWarehoused", "dateContactWarehoused", "lastUpdateTime",
]

NUMERIC_COLS = [
    "abandonSeconds", "ACWSeconds", "agentSeconds", "confSeconds",
    "holdSeconds", "inQueueSeconds", "postQueueSeconds", "preQueueSeconds",
    "releaseSeconds", "totalDurationSeconds", "holdCount", "quality_score",
]

TEXT_COLS = ["agent_conversation", "customer_conversation", "full_conversation"]


# ── Individual cleaners ───────────────────────────────────────────────────────

def cast_booleans(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce boolean-like columns to proper bool dtype."""
    for col in BOOL_COLS:
        if col in df.columns:
            df[col] = df[col].map(
                lambda x: True if str(x).strip().lower() in ("true", "1", "yes") else False
            ).astype(bool)
    return df


def cast_datetimes(df: pd.DataFrame) -> pd.DataFrame:
    """Parse ISO datetime strings to UTC-aware Timestamps."""
    for col in DATETIME_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], utc=True, errors="coerce")
    return df


def cast_numerics(df: pd.DataFrame) -> pd.DataFrame:
    """Force numeric columns to float, coercing errors to NaN."""
    for col in NUMERIC_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def clean_text(text: str) -> str:
    """Strip control characters and collapse whitespace."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_text_columns(df: pd.DataFrame) -> pd.DataFrame:
    for col in TEXT_COLS:
        if col in df.columns:
            df[col] = df[col].apply(clean_text)
    return df


def drop_duplicates(df: pd.DataFrame, subset: str = "contactId") -> pd.DataFrame:
    before = len(df)
    df = df.drop_duplicates(subset=subset, keep="last")
    print(f"[cleaning] Removed {before - len(df)} duplicate rows on '{subset}'")
    return df


def drop_high_missing(df: pd.DataFrame, threshold: float = 0.9) -> pd.DataFrame:
    """Drop columns where > threshold fraction of values are missing."""
    missing_frac = df.isna().mean()
    to_drop = [
        c for c in missing_frac[missing_frac > threshold].index
        if c not in TEXT_COLS
    ]
    if to_drop:
        print(f"[cleaning] Dropping {len(to_drop)} high-missing columns: {to_drop}")
        df = df.drop(columns=to_drop)
    return df


# ── Orchestrator ──────────────────────────────────────────────────────────────

def run(df: pd.DataFrame) -> pd.DataFrame:
    """Full cleaning pipeline."""
    df = cast_booleans(df)
    df = cast_datetimes(df)
    df = cast_numerics(df)
    df = drop_duplicates(df)
    df = clean_text_columns(df)
    df = drop_high_missing(df)
    print(f"[cleaning] Done. Shape: {df.shape}")
    return df
