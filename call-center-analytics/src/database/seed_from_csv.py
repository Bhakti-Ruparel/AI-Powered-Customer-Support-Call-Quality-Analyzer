"""
seed_from_csv.py
One-time script to load call_center_labelled_2500.csv into PostgreSQL.

Usage:
    python -m src.database.seed_from_csv
"""

import os, sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv(Path(__file__).parents[2] / ".env")

sys.path.insert(0, str(Path(__file__).parents[2]))

from src.database.db_connection import engine, execute_sql_file
from sqlalchemy import text

RAW_CSV      = Path(__file__).parents[2] / "data" / "raw" / "call_center_labelled_2500.csv"
INSIGHTS_CSV = Path(__file__).parents[2] / "data" / "processed" / "customer_insights.csv"
SQL_FILE     = Path(__file__).parent / "create_tables.sql"


def _safe_bool(val) -> bool:
    return str(val).lower() in ("true", "1", "yes")


def _safe_float(val, default=None):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default=None):
    try:
        v = int(float(val))
        return v
    except (TypeError, ValueError):
        return default


def seed():
    print("[seed] Creating tables...")
    execute_sql_file(str(SQL_FILE))

    print(f"[seed] Reading {RAW_CSV}...")
    df = pd.read_csv(RAW_CSV, low_memory=False)

    num_cols = ["totalDurationSeconds", "agentSeconds", "holdSeconds",
                "ACWSeconds", "inQueueSeconds", "quality_score", "holdCount"]
    for c in num_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "contactStart" in df.columns:
        df["contactStart"] = pd.to_datetime(df["contactStart"], utc=True, errors="coerce")

    inserted = 0
    skipped  = 0

    with engine.begin() as conn:
        for _, row in df.iterrows():
            cid = _safe_int(row.get("contactId"))
            if cid is None:
                skipped += 1
                continue

            conn.execute(text("""
                INSERT INTO calls (
                    contact_id, contact_start, skill_name, team_name, agent_id,
                    total_duration_sec, agent_seconds, hold_seconds, hold_count,
                    acw_seconds, in_queue_seconds, abandoned, is_outbound, is_live
                ) VALUES (
                    :cid, :cs, :skill, :team, :agent,
                    :dur, :agt, :hold, :hcnt,
                    :acw, :queue, :aband, :out, FALSE
                )
                ON CONFLICT (contact_id) DO NOTHING
            """), {
                "cid":   cid,
                "cs":    row.get("contactStart"),
                "skill": row.get("skillName"),
                "team":  row.get("teamName"),
                "agent": _safe_int(row.get("agentId")),
                "dur":   _safe_float(row.get("totalDurationSeconds")),
                "agt":   _safe_float(row.get("agentSeconds")),
                "hold":  _safe_float(row.get("holdSeconds")),
                "hcnt":  _safe_int(row.get("holdCount"), 0),
                "acw":   _safe_float(row.get("ACWSeconds")),
                "queue": _safe_float(row.get("inQueueSeconds")),
                "aband": _safe_bool(row.get("abandoned", False)),
                "out":   _safe_bool(row.get("is_outbound", False)),
            })

            conn.execute(text("""
                INSERT INTO call_quality (
                    contact_id, quality_label, quality_score,
                    c1_greeting_pass, c2_authentication_pass, c3_offer_assistance_pass
                ) VALUES (:cid, :label, :score, :c1, :c2, :c3)
                ON CONFLICT (contact_id) DO NOTHING
            """), {
                "cid":   cid,
                "label": str(row.get("quality_label", "")).upper() or None,
                "score": _safe_float(row.get("quality_score")),
                "c1":    _safe_bool(row.get("c1_greeting_pass", False)),
                "c2":    _safe_bool(row.get("c2_authentication_pass", False)),
                "c3":    _safe_bool(row.get("c3_offer_assistance_pass", False)),
            })

            conn.execute(text("""
                INSERT INTO call_features (
                    contact_id, agent_word_count, customer_word_count, talk_ratio,
                    has_greeting, has_closing, has_authentication,
                    silence_count, hold_ratio, acw_ratio, queue_total,
                    hour_of_day, day_of_week, is_weekend
                ) VALUES (
                    :cid, :awc, :cwc, :tr,
                    :hg, :hcl, :ha,
                    :sc, :hr, :ar, :qt,
                    :hod, :dow, :iw
                )
                ON CONFLICT (contact_id) DO NOTHING
            """), {
                "cid": cid,
                "awc": _safe_int(row.get("agent_word_count"), 0),
                "cwc": _safe_int(row.get("customer_word_count"), 0),
                "tr":  _safe_float(row.get("talk_ratio")),
                "hg":  _safe_int(row.get("has_greeting"), 0),
                "hcl": _safe_int(row.get("has_closing"), 0),
                "ha":  _safe_int(row.get("has_authentication"), 0),
                "sc":  _safe_int(row.get("silence_count"), 0),
                "hr":  _safe_float(row.get("hold_ratio")),
                "ar":  _safe_float(row.get("acw_ratio")),
                "qt":  _safe_float(row.get("queue_total")),
                "hod": _safe_int(row.get("hour_of_day")),
                "dow": _safe_int(row.get("day_of_week")),
                "iw":  _safe_int(row.get("is_weekend"), 0),
            })

            inserted += 1

    print(f"[seed] Done. Inserted: {inserted}, Skipped: {skipped}")

    # ── Seed customer insights if the enriched CSV exists ─────────────────────
    if INSIGHTS_CSV.exists():
        print(f"[seed] Loading customer insights from {INSIGHTS_CSV}...")
        ins_df = pd.read_csv(INSIGHTS_CSV, low_memory=False)
        # handle both column name variants
        if "contactId" in ins_df.columns and "contact_id" not in ins_df.columns:
            ins_df = ins_df.rename(columns={"contactId": "contact_id"})
        ins_inserted = 0
        with engine.begin() as conn:
            for _, row in ins_df.iterrows():
                cid = _safe_int(row.get("contact_id"))
                if cid is None:
                    continue
                conn.execute(text("""
                    INSERT INTO customer_insights (
                        contact_id, primary_issue, sentiment, sentiment_score,
                        emotion_angry, emotion_upset, emotion_frustrated, emotion_confused,
                        emotion_anxious, emotion_impatient, emotion_satisfied,
                        escalation_request, repeat_contact, resolution_signal, urgency_signal,
                        cust_word_count, cust_question_count, cust_talk_ratio,
                        cust_interruption, cust_profanity, ces_proxy
                    ) VALUES (
                        :cid, :issue, :sent, :score,
                        :e_ang, :e_ups, :e_fru, :e_con,
                        :e_anx, :e_imp, :e_sat,
                        :esc, :rep, :res, :urg,
                        :wc, :qc, :tr, :intr, :prof, :ces
                    )
                    ON CONFLICT (contact_id) DO NOTHING
                """), {
                    "cid":   cid,
                    "issue": row.get("primary_issue"),
                    "sent":  row.get("sentiment"),
                    "score": _safe_float(row.get("sentiment_score")),
                    "e_ang": _safe_int(row.get("emotion_angry"), 0),
                    "e_ups": _safe_int(row.get("emotion_upset"), 0),
                    "e_fru": _safe_int(row.get("emotion_frustrated"), 0),
                    "e_con": _safe_int(row.get("emotion_confused"), 0),
                    "e_anx": _safe_int(row.get("emotion_anxious"), 0),
                    "e_imp": _safe_int(row.get("emotion_impatient"), 0),
                    "e_sat": _safe_int(row.get("emotion_satisfied"), 0),
                    "esc":   _safe_int(row.get("escalation_request"), 0),
                    "rep":   _safe_int(row.get("repeat_contact"), 0),
                    "res":   _safe_int(row.get("resolution_signal"), 0),
                    "urg":   _safe_int(row.get("urgency_signal"), 0),
                    "wc":    _safe_int(row.get("cust_word_count")),
                    "qc":    _safe_int(row.get("cust_question_count")),
                    "tr":    _safe_float(row.get("cust_talk_ratio")),
                    "intr":  _safe_int(row.get("cust_interruption"), 0),
                    "prof":  _safe_int(row.get("cust_profanity"), 0),
                    "ces":   _safe_int(row.get("ces_proxy"), 0),
                })
                ins_inserted += 1
        print(f"[seed] Customer insights inserted: {ins_inserted}")
    else:
        print(f"[seed] No insights CSV found at {INSIGHTS_CSV} — run eda_customer_insights.ipynb first.")


if __name__ == "__main__":
    seed()
