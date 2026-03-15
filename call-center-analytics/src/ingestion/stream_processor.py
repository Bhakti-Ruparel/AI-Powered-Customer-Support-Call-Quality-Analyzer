"""
stream_processor.py
Real-time ingestion pipeline.

Flow
----
new record (dict / DataFrame row)
  → cleaning.run()
  → preprocessing.run()
  → feature_engineering.run()
  → ML quality prediction
  → framework scoring
  → persist to PostgreSQL (is_live=True)
  → broadcast SSE event
"""

import sys, threading
from pathlib import Path
from typing import Callable

import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[2]))

from src.pipeline import cleaning, preprocessing, feature_engineering
from src.quality_framework.framework_engine import load_framework, score_call
from src.database.db_connection import engine
from sqlalchemy import text

LOCK = threading.Lock()

SYNTHETIC_CSV = Path(__file__).parents[2] / "data" / "processed" / "live_calls.csv"

_subscribers: list[Callable] = []


def subscribe(callback: Callable):
    _subscribers.append(callback)


def unsubscribe(callback: Callable):
    _subscribers.remove(callback)


def _broadcast(event: dict):
    dead = []
    for cb in _subscribers:
        try:
            cb(event)
        except Exception:
            dead.append(cb)
    for cb in dead:
        _subscribers.remove(cb)


def _run_pipeline(df: pd.DataFrame) -> pd.DataFrame:
    df = cleaning.run(df)
    df = preprocessing.run(df, is_labelled="quality_label" in df.columns)
    df = feature_engineering.run(df, is_labelled="quality_label" in df.columns)
    return df


def _predict(df: pd.DataFrame) -> pd.DataFrame:
    try:
        from src.ml.predict import load_model
        return load_model().predict_batch(df)
    except Exception as e:
        print(f"[stream] ML predict skipped: {e}")
        df["predicted_label"] = "UNKNOWN"
        df["predicted_score"] = 0.0
        df["confidence"]      = 0.0
        return df


def _score_framework(df: pd.DataFrame) -> pd.DataFrame:
    try:
        fw = load_framework()
        df["framework_score"] = [
            score_call(row.to_dict(), fw)["total_score"] for _, row in df.iterrows()
        ]
    except Exception as e:
        print(f"[stream] Framework scoring skipped: {e}")
        df["framework_score"] = 0.0
    return df


def _safe_float(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val, default=None):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_bool(val):
    return str(val).lower() in ("true", "1", "yes")


def _append_to_csv(df: pd.DataFrame):
    """Append each simulated/ingested batch to synthetic/live_calls.csv."""
    SYNTHETIC_CSV.parent.mkdir(parents=True, exist_ok=True)
    write_header = not SYNTHETIC_CSV.exists() or SYNTHETIC_CSV.stat().st_size == 0
    df.to_csv(SYNTHETIC_CSV, mode="a", header=write_header, index=False)


def _persist_raw(df_raw: pd.DataFrame):
    """Store the original unprocessed live record into raw_calls."""
    from src.database.etl_pipeline import COL_MAP
    with engine.begin() as conn:
        for _, row in df_raw.iterrows():
            cid = _safe_int(row.get("contactId"))
            if cid is None:
                continue
            data = {"contact_id": cid}
            for csv_col, db_col in COL_MAP.items():
                if db_col == "contact_id":
                    continue
                val = row.get(csv_col)
                data[db_col] = str(val) if val is not None and str(val) != "nan" else None
            cols = ", ".join(data.keys())
            placeholders = ", ".join(f":{k}" for k in data.keys())
            conn.execute(text(f"""
                INSERT INTO raw_calls ({cols}) VALUES ({placeholders})
                ON CONFLICT (contact_id) DO NOTHING
            """), data)


def _persist_clean(df: pd.DataFrame):
    """Store the cleaned/processed live record into clean_calls."""
    with engine.begin() as conn:
        for _, row in df.iterrows():
            cid = _safe_int(row.get("contactId"))
            if cid is None:
                continue

            def _val(key, default=None):
                v = row.get(key, default)
                try:
                    return None if pd.isna(v) else v
                except Exception:
                    return v

            conn.execute(text("""
                INSERT INTO clean_calls (
                    contact_id, agent_conversation, customer_conversation, full_conversation,
                    quality_label, quality_score, c1_greeting_pass, c2_authentication_pass,
                    c3_offer_assistance_pass, contact_start, acw_seconds, agent_seconds,
                    hold_seconds, in_queue_seconds, total_duration_seconds, hold_count,
                    abandoned, is_outbound, skill_name, team_name, agent_id,
                    agent_word_count, customer_word_count
                ) VALUES (
                    :cid, :ac, :cc, :fc,
                    :ql, :qs, :c1, :c2, :c3,
                    :cs, :acw, :agt, :hold, :queue, :dur, :hcnt,
                    :aband, :out, :skill, :team, :agent,
                    :awc, :cwc
                )
                ON CONFLICT (contact_id) DO UPDATE SET
                    quality_label = EXCLUDED.quality_label,
                    quality_score = EXCLUDED.quality_score
            """), {
                "cid":   cid,
                "ac":    _val("agent_conversation"),
                "cc":    _val("customer_conversation"),
                "fc":    _val("full_conversation"),
                "ql":    str(_val("quality_label", "UNKNOWN")),
                "qs":    _safe_float(_val("quality_score")),
                "c1":    _safe_bool(_val("c1_greeting_pass", False)),
                "c2":    _safe_bool(_val("c2_authentication_pass", False)),
                "c3":    _safe_bool(_val("c3_offer_assistance_pass", False)),
                "cs":    _val("contactStart"),
                "acw":   _safe_float(_val("ACWSeconds")),
                "agt":   _safe_float(_val("agentSeconds")),
                "hold":  _safe_float(_val("holdSeconds")),
                "queue": _safe_float(_val("inQueueSeconds")),
                "dur":   _safe_float(_val("totalDurationSeconds")),
                "hcnt":  _safe_int(_val("holdCount"), 0),
                "aband": _safe_bool(_val("abandoned", False)),
                "out":   _safe_bool(_val("is_outbound", False)),
                "skill": _val("skillName"),
                "team":  _val("teamName"),
                "agent": _safe_int(_val("agentId")),
                "awc":   _safe_int(_val("agent_word_count"), 0),
                "cwc":   _safe_int(_val("customer_word_count"), 0),
            })


def _persist_to_db(df: pd.DataFrame):
    """Upsert processed live call records into PostgreSQL with is_live=True."""
    with LOCK:
        with engine.begin() as conn:
            for _, row in df.iterrows():
                cid = _safe_int(row.get("contactId"))
                if cid is None:
                    continue

                conn.execute(text("""
                    INSERT INTO calls (
                        contact_id, contact_start, skill_name, team_name, agent_id,
                        total_duration_sec, agent_seconds, hold_seconds, hold_count,
                        acw_seconds, in_queue_seconds, abandoned, is_outbound, is_live
                    ) VALUES (
                        :cid, :cs, :skill, :team, :agent,
                        :dur, :agt, :hold, :hcnt,
                        :acw, :queue, :aband, :out, TRUE
                    )
                    ON CONFLICT (contact_id) DO UPDATE SET
                        total_duration_sec = EXCLUDED.total_duration_sec,
                        is_live            = TRUE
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
                    ) VALUES (
                        :cid, :label, :score, :c1, :c2, :c3
                    )
                    ON CONFLICT (contact_id) DO UPDATE SET
                        quality_label  = EXCLUDED.quality_label,
                        quality_score  = EXCLUDED.quality_score
                """), {
                    "cid":   cid,
                    "label": str(row.get("predicted_label", row.get("quality_label", "UNKNOWN"))),
                    "score": _safe_float(row.get("predicted_score", row.get("quality_score", 0))),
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


def ingest(records: list[dict]) -> list[dict]:
    """Ingest raw call records through the full pipeline and persist to DB."""
    df_raw = pd.DataFrame(records)

    # Stage 1 — store raw record as-is
    try:
        _persist_raw(df_raw)
    except Exception as e:
        print(f"[stream] raw_calls persist failed: {e}")

    # Run pipeline
    df = _run_pipeline(df_raw.copy())
    df = _predict(df)
    df = _score_framework(df)

    # Stage 2 — store cleaned record
    try:
        _persist_clean(df)
    except Exception as e:
        print(f"[stream] clean_calls persist failed: {e}")

    # Append to synthetic/live_calls.csv
    try:
        _append_to_csv(df)
    except Exception as e:
        print(f"[stream] CSV append failed: {e}")

    try:
        _persist_to_db(df)
        print(f"[stream] Ingested {len(df)} records → PostgreSQL (raw + clean + calls)")
    except Exception as e:
        print(f"[stream] DB persist failed: {e}")

    results = []
    for _, row in df.iterrows():
        event = {
            "contactId":       str(row.get("contactId", "")),
            "contactStart":    str(row.get("contactStart", "")),
            "skillName":       str(row.get("skillName", "")),
            "quality_label":   str(row.get("quality_label", "")),
            "predicted_label": str(row.get("predicted_label", "")),
            "predicted_score": float(row.get("predicted_score", 0)),
            "framework_score": float(row.get("framework_score", 0)),
            "confidence":      float(row.get("confidence", 0)),
        }
        results.append(event)
        _broadcast(event)

    return results


def get_live_stats() -> dict:
    """Return aggregate stats for live-ingested calls from PostgreSQL."""
    try:
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT
                    COUNT(*)                    AS total,
                    AVG(cq.quality_score)       AS avg_score,
                    AVG(p.predicted_score)      AS avg_predicted_score
                FROM calls c
                LEFT JOIN call_quality cq ON c.contact_id = cq.contact_id
                LEFT JOIN ml_predictions p ON c.contact_id = p.contact_id
                WHERE c.is_live = TRUE
            """)).mappings().fetchone()

            label_rows = conn.execute(text("""
                SELECT cq.quality_label, COUNT(*) AS cnt
                FROM calls c
                JOIN call_quality cq ON c.contact_id = cq.contact_id
                WHERE c.is_live = TRUE
                GROUP BY cq.quality_label
            """)).mappings().fetchall()

        total = int(row["total"] or 0)
        if total == 0:
            return {"total": 0, "message": "No live data yet. Run a simulation first."}

        stats = {
            "total":               total,
            "avg_predicted_score": round(float(row["avg_predicted_score"] or 0), 1),
            "label_counts":        {r["quality_label"]: int(r["cnt"]) for r in label_rows},
        }
        return stats
    except Exception as e:
        return {"total": 0, "message": f"DB error: {e}"}
