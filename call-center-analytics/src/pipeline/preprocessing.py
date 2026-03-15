"""
preprocessing.py
Preprocessing stage: imputation, label encoding, and normalisation.
"""

import pandas as pd
import numpy as np
from .cleaning import NUMERIC_COLS, TEXT_COLS

LABEL_MAP = {"GOOD": 2, "PARTIAL": 1, "BAD": 0}


def impute_numeric(df: pd.DataFrame, strategy: str = "median") -> pd.DataFrame:
    """Fill missing numeric values. strategy: 'median' | 'mean' | 'zero'"""
    for col in df.select_dtypes(include="number").columns:
        if df[col].isna().any():
            fill_val = 0.0 if strategy == "zero" else getattr(df[col], strategy)()
            df[col] = df[col].fillna(fill_val)
    return df


def impute_categorical(df: pd.DataFrame, fill: str = "Unknown") -> pd.DataFrame:
    """Fill missing object/category columns with a placeholder."""
    cat_cols = [
        c for c in df.select_dtypes(include=["object", "category"]).columns
        if c not in TEXT_COLS
    ]
    df[cat_cols] = df[cat_cols].fillna(fill)
    return df


def encode_label(df: pd.DataFrame, col: str = "quality_label") -> pd.DataFrame:
    """Encode quality_label → integer (GOOD=2, PARTIAL=1, BAD=0)."""
    if col in df.columns:
        df["quality_label_enc"] = df[col].str.upper().map(LABEL_MAP)
    return df


def normalise_seconds(df: pd.DataFrame) -> pd.DataFrame:
    """Min-max normalise duration columns into [0, 1], adding '_norm' suffix."""
    for col in NUMERIC_COLS:
        if col in df.columns:
            col_min, col_max = df[col].min(), df[col].max()
            df[col + "_norm"] = (
                (df[col] - col_min) / (col_max - col_min)
                if col_max > col_min else 0.0
            )
    return df


def run(df: pd.DataFrame, is_labelled: bool = True) -> pd.DataFrame:
    """Full preprocessing pipeline."""
    df = impute_numeric(df)
    df = impute_categorical(df)
    if is_labelled:
        df = encode_label(df)
    df = normalise_seconds(df)
    print(f"[preprocessing] Done. Shape: {df.shape}")
    return df
