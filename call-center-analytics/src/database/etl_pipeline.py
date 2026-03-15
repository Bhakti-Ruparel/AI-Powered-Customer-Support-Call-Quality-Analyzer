"""
etl_pipeline.py
3-stage pipeline:
  1. load_raw()        — CSV → raw_calls  (all columns, no transforms)
  2. clean_and_store() — raw_calls → clean_calls (typed, deduped, nulls handled)
  3. run()             — orchestrates both steps
"""

import re
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv(Path(__file__).parents[2] / ".env")
sys.path.insert(0, str(Path(__file__).parents[2]))

from src.database.db_connection import engine, execute_sql_file

RAW_CSV  = Path(__file__).parents[2] / "data" / "raw" / "call_center_labelled_2500.csv"
SQL_FILE = Path(__file__).parent / "create_tables.sql"

# ── CSV column → raw_calls column mapping ─────────────────────────────────────
# Only the original source columns — nothing computed or labelled
COL_MAP = {
    "contactId":             "contact_id",
    "agent_conversation":    "agent_conversation",
    "customer_conversation": "customer_conversation",
    "full_conversation":     "full_conversation",
    "contactStart":          "contact_start",
    "dateACWWarehoused":     "date_acw_warehoused",
    "dateContactWarehoused": "date_contact_warehoused",
    "lastUpdateTime":        "last_update_time",
    "abandonSeconds":        "abandon_seconds",
    "ACWSeconds":            "acw_seconds",
    "agentSeconds":          "agent_seconds",
    "confSeconds":           "conf_seconds",
    "holdSeconds":           "hold_seconds",
    "inQueueSeconds":        "in_queue_seconds",
    "postQueueSeconds":      "post_queue_seconds",
    "preQueueSeconds":       "pre_queue_seconds",
    "releaseSeconds":        "release_seconds",
    "totalDurationSeconds":  "total_duration_seconds",
    "holdCount":             "hold_count",
    "routingTime":           "routing_time",
    "agentId":               "agent_id",
    "businessUnitId":        "business_unit_id",
    "campaignId":            "campaign_id",
    "masterContactId":       "master_contact_id",
    "pointOfContactId":      "point_of_contact_id",
    "skillId":               "skill_id",
    "teamId":                "team_id",
    "abandoned":             "abandoned",
    "isActive":              "is_active",
    "isLogged":              "is_logged",
    "isOutbound":            "is_outbound",
    "isRefused":             "is_refused",
    "isShortAbandon":        "is_short_abandon",
    "isTakeover":            "is_takeover",
    "isWarehoused":          "is_warehoused",
    "campaignName":          "campaign_name",
    "firstName":             "first_name",
    "lastName":              "last_name",
    "mediaTypeName":         "media_type_name",
    "pointOfContactName":    "point_of_contact_name",
    "skillName":             "skill_name",
    "state":                 "state",
    "teamName":              "team_name",
    "callbackTime":          "callback_time",
    "digitalContactState":   "digital_contact_state",
    "digitalContactStateId": "digital_contact_state_id",
    "dispositionNotes":      "disposition_notes",
    "fromAddr":              "from_addr",
    "mediaSubTypeId":        "media_sub_type_id",
    "mediaSubTypeName":      "media_sub_type_name",
    "mediaType":             "media_type",
    "primaryDispositionId":  "primary_disposition_id",
    "refuseReason":          "refuse_reason",
    "refuseTime":            "refuse_time",
    "secondaryDispositionId":"secondary_disposition_id",
    "serviceLevelFlag":      "service_level_flag",
    "stateId":               "state_id",
    "toAddr":                "to_addr",
    "transferIndicatorId":   "transfer_indicator_id",
    "transferIndicatorName": "transfer_indicator_name",
}

# Columns that are 100% missing in the dataset — kept in raw but not carried to clean
# (they'll be NULL in clean_calls naturally)
_ALWAYS_NULL_IN_SOURCE = {
    "digital_contact_state", "disposition_notes",
    "media_sub_type_name", "refuse_reason",
    "refuse_time", "transfer_indicator_name",
}

BOOL_COLS = [
    "abandoned", "is_active", "is_logged", "is_outbound",
    "is_refused", "is_short_abandon", "is_takeover", "is_warehoused",
    "c1_greeting_pass", "c2_authentication_pass", "c3_offer_assistance_pass",
]

DATETIME_COLS = [
    "contact_start", "date_acw_warehoused",
    "date_contact_warehoused", "last_update_time",
]

FLOAT_COLS = [
    "abandon_seconds", "acw_seconds", "agent_seconds", "conf_seconds",
    "hold_seconds", "in_queue_seconds", "post_queue_seconds",
    "pre_queue_seconds", "release_seconds", "total_duration_seconds",
    "quality_score",
]

INT_COLS = [
    "agent_id", "business_unit_id", "campaign_id", "master_contact_id",
    "point_of_contact_id", "skill_id", "team_id", "hold_count",
    "routing_time", "callback_time", "digital_contact_state_id",
    "from_addr", "media_sub_type_id", "media_type", "primary_disposition_id",
    "secondary_disposition_id", "service_level_flag", "state_id",
    "to_addr", "transfer_indicator_id", "agent_word_count", "customer_word_count",
]

TEXT_COLS = [
    "agent_conversation", "customer_conversation", "full_conversation",
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _clean_text(val) -> str:
    if not isinstance(val, str):
        return ""
    val = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", val)
    return re.sub(r"\s+", " ", val).strip()


def _to_bool(val) -> bool:
    return str(val).strip().lower() in ("true", "1", "yes")


# ── Stage 1: Load raw CSV → raw_calls ─────────────────────────────────────────

# Label columns that exist in the labelled CSV but are NOT stored in raw_calls.
# They are read separately and injected during clean_and_store().
LABEL_COLS_CSV = {
    "quality_label":            "quality_label",
    "quality_score":            "quality_score",
    "c1_greeting_pass":         "c1_greeting_pass",
    "c2_authentication_pass":   "c2_authentication_pass",
    "c3_offer_assistance_pass": "c3_offer_assistance_pass",
}

def load_raw(csv_path: Path = RAW_CSV) -> None:
    print(f"[ETL] Stage 1 — loading raw CSV: {csv_path}")
    df = pd.read_csv(csv_path, low_memory=False)
    print(f"[ETL] Read {len(df)} rows, {df.shape[1]} columns")

    # Rename to snake_case DB columns
    df = df.rename(columns={k: v for k, v in COL_MAP.items() if k in df.columns})

    # Keep only mapped columns, cast everything to string for raw storage
    keep = [v for v in COL_MAP.values() if v in df.columns]
    df = df[keep].copy()
    df = df.astype(object).where(df.notna(), other=None)

    inserted = skipped = 0
    with engine.begin() as conn:
        for _, row in df.iterrows():
            cid = row.get("contact_id")
            if cid is None:
                skipped += 1
                continue
            try:
                cid = int(float(cid))
            except (TypeError, ValueError):
                skipped += 1
                continue

            data = {col: (str(row[col]) if row[col] is not None else None)
                    for col in keep if col != "contact_id"}
            data["contact_id"] = cid

            cols = ", ".join(data.keys())
            placeholders = ", ".join(f":{k}" for k in data.keys())
            conn.execute(text(f"""
                INSERT INTO raw_calls ({cols})
                VALUES ({placeholders})
                ON CONFLICT (contact_id) DO NOTHING
            """), data)
            inserted += 1

    print(f"[ETL] Stage 1 done — inserted: {inserted}, skipped: {skipped}")


# ── Stage 2: raw_calls → clean_calls ─────────────────────────────────────────

def clean_and_store() -> None:
    import re as _re
    import numpy as np

    GREET_RE = _re.compile(
        r"^(?:thank you for (?:calling|contacting|reaching)|good (?:morning|afternoon|evening)|hello)",
        _re.IGNORECASE)
    CLOSE_RE = _re.compile(
        r"(?:have a (?:great|good)|thank you for (?:calling|contacting)|bye|take care)",
        _re.IGNORECASE)
    AUTH_RE = _re.compile(
        r"(?:verif|authenticat|security purposes|date of birth|last four|employee id|network id)",
        _re.IGNORECASE)

    print("[ETL] Stage 2 — reading from raw_calls...")
    with engine.connect() as conn:
        df = pd.read_sql(text("SELECT * FROM raw_calls"), conn)

    print(f"[ETL] Pulled {len(df)} rows from raw_calls")

    # Deduplicate
    before = len(df)
    df = df.drop_duplicates(subset="contact_id", keep="last")
    print(f"[ETL] Removed {before - len(df)} duplicates")

    # Cast booleans
    for col in BOOL_COLS:
        if col in df.columns:
            df[col] = df[col].apply(_to_bool)

    # Cast datetimes
    for col in DATETIME_COLS:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], utc=True, errors="coerce")

    # Cast floats
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Cast ints (nullable)
    for col in INT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
            df[col] = df[col].where(df[col].notna(), other=None)

    # Clean text
    for col in TEXT_COLS:
        if col in df.columns:
            df[col] = df[col].apply(_clean_text)

    # ── Compute text features ─────────────────────────────────────────────────
    agent = df["agent_conversation"].fillna("") if "agent_conversation" in df.columns else pd.Series([""] * len(df))
    cust  = df["customer_conversation"].fillna("") if "customer_conversation" in df.columns else pd.Series([""] * len(df))

    df["agent_word_count"]    = agent.apply(lambda x: len(x.split()))
    df["customer_word_count"] = cust.apply(lambda x: len(x.split()))
    total_words = df["agent_word_count"] + df["customer_word_count"]
    df["talk_ratio"]          = np.where(total_words > 0, df["agent_word_count"] / total_words, 0.0)
    df["has_greeting"]        = agent.apply(lambda x: int(bool(GREET_RE.match(x)))).astype("Int64")
    df["has_closing"]         = agent.apply(lambda x: int(bool(CLOSE_RE.search(x)))).astype("Int64")
    df["has_authentication"]  = agent.apply(lambda x: int(bool(AUTH_RE.search(x)))).astype("Int64")
    df["silence_count"]       = agent.str.count(r"(?i)\bsilence\b")

    # ── Compute duration features ─────────────────────────────────────────────
    df["hold_ratio"] = np.where(
        df.get("agent_seconds", pd.Series([0]*len(df))) > 0,
        df.get("hold_seconds", pd.Series([0]*len(df))) / df["agent_seconds"], 0.0)
    df["acw_ratio"] = np.where(
        df.get("total_duration_seconds", pd.Series([0]*len(df))) > 0,
        df.get("acw_seconds", pd.Series([0]*len(df))) / df["total_duration_seconds"], 0.0)
    queue_cols = [c for c in ["in_queue_seconds", "pre_queue_seconds", "post_queue_seconds"] if c in df.columns]
    df["queue_total"] = df[queue_cols].apply(pd.to_numeric, errors="coerce").sum(axis=1) if queue_cols else 0.0

    # ── Compute temporal features ─────────────────────────────────────────────
    if "contact_start" in df.columns:
        ts = df["contact_start"]
        df["hour_of_day"] = ts.dt.hour.astype("Int64")
        df["day_of_week"] = ts.dt.dayofweek.astype("Int64")
        df["is_weekend"]  = (ts.dt.dayofweek >= 5).astype("Int64")

    # ── Quality labels — join from original CSV (not stored in raw_calls) ────
    label_csv_cols = list(LABEL_COLS_CSV.keys()) + ["contactId"]
    csv_df = pd.read_csv(RAW_CSV, usecols=[c for c in label_csv_cols if c in
                         pd.read_csv(RAW_CSV, nrows=0).columns], low_memory=False)
    csv_df = csv_df.rename(columns={"contactId": "contact_id"})
    for col in ["quality_score"]:
        if col in csv_df.columns:
            csv_df[col] = pd.to_numeric(csv_df[col], errors="coerce")
    for col in ["c1_greeting_pass", "c2_authentication_pass", "c3_offer_assistance_pass"]:
        if col in csv_df.columns:
            csv_df[col] = csv_df[col].apply(_to_bool)
    df = df.merge(csv_df, on="contact_id", how="left")

    # criteria_pass_rate
    crit_cols = [c for c in ["c1_greeting_pass", "c2_authentication_pass", "c3_offer_assistance_pass"]
                 if c in df.columns]
    if crit_cols:
        df["criteria_pass_rate"] = df[crit_cols].apply(
            lambda row: sum(bool(v) for v in row) / len(crit_cols), axis=1)
    else:
        df["criteria_pass_rate"] = None

    df["is_live"] = False

    # ── Build insert list ─────────────────────────────────────────────────────
    clean_cols = [
        "contact_id", "agent_conversation", "customer_conversation", "full_conversation",
        "contact_start", "date_acw_warehoused", "date_contact_warehoused", "last_update_time",
        "abandon_seconds", "acw_seconds", "agent_seconds", "conf_seconds", "hold_seconds",
        "in_queue_seconds", "post_queue_seconds", "pre_queue_seconds", "release_seconds",
        "total_duration_seconds", "hold_count", "routing_time",
        "agent_id", "business_unit_id", "campaign_id", "master_contact_id",
        "point_of_contact_id", "skill_id", "team_id",
        "abandoned", "is_active", "is_logged", "is_outbound", "is_refused",
        "is_short_abandon", "is_takeover", "is_warehoused",
        "campaign_name", "first_name", "last_name", "media_type_name",
        "point_of_contact_name", "skill_name", "state", "team_name",
        "callback_time", "digital_contact_state_id", "from_addr", "media_sub_type_id",
        "media_type", "primary_disposition_id", "secondary_disposition_id",
        "service_level_flag", "state_id", "to_addr", "transfer_indicator_id",
        # computed
        "quality_label", "quality_score", "c1_greeting_pass", "c2_authentication_pass",
        "c3_offer_assistance_pass", "criteria_pass_rate",
        "agent_word_count", "customer_word_count", "talk_ratio",
        "has_greeting", "has_closing", "has_authentication", "silence_count",
        "hold_ratio", "acw_ratio", "queue_total",
        "hour_of_day", "day_of_week", "is_weekend", "is_live",
    ]
    present = [c for c in clean_cols if c in df.columns]
    df = df[present]

    inserted = skipped = 0
    with engine.begin() as conn:
        for _, row in df.iterrows():
            data = {}
            for col in present:
                val = row[col]
                try:
                    is_na = pd.isna(val)
                except Exception:
                    is_na = False
                if is_na:
                    data[col] = None
                elif hasattr(val, "isoformat"):
                    data[col] = val.isoformat()
                elif isinstance(val, (bool, np.bool_)):
                    data[col] = bool(val)
                elif isinstance(val, (np.integer,)):
                    data[col] = int(val)
                elif isinstance(val, (np.floating,)):
                    data[col] = float(val)
                else:
                    data[col] = val

            if data.get("contact_id") is None:
                skipped += 1
                continue

            cols_str = ", ".join(data.keys())
            placeholders = ", ".join(f":{k}" for k in data.keys())
            conn.execute(text(f"""
                INSERT INTO clean_calls ({cols_str})
                VALUES ({placeholders})
                ON CONFLICT (contact_id) DO NOTHING
            """), data)
            inserted += 1

    print(f"[ETL] Stage 2 done — inserted: {inserted} into clean_calls, skipped: {skipped}")


# ── Orchestrator ──────────────────────────────────────────────────────────────

def run(csv_path: Path = RAW_CSV) -> None:
    print("[ETL] Creating tables if not exist...")
    execute_sql_file(str(SQL_FILE))
    load_raw(csv_path)
    clean_and_store()
    print("[ETL] Pipeline complete.")


if __name__ == "__main__":
    run()
