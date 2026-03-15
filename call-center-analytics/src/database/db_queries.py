"""
db_queries.py
Reusable query helpers that return pandas DataFrames from PostgreSQL.
All dashboard/API data sourcing goes through here.
"""

import pandas as pd
from sqlalchemy import text
from .db_connection import engine


# ── Core loader ───────────────────────────────────────────────────────────────

def load_calls_df(label: str = None, page: int = None, page_size: int = None) -> pd.DataFrame:
    """
    Load calls joined with quality data from the database.
    Optionally filter by quality_label and paginate.
    """
    where = "WHERE cq.quality_label = :label" if label else ""
    limit_clause = ""
    if page is not None and page_size is not None:
        offset = (page - 1) * page_size
        limit_clause = f"LIMIT {page_size} OFFSET {offset}"

    sql = f"""
        SELECT
            c.contact_id        AS "contactId",
            c.contact_start     AS "contactStart",
            c.skill_name        AS "skillName",
            c.team_name         AS "teamName",
            c.agent_id          AS "agentId",
            c.total_duration_sec AS "totalDurationSeconds",
            c.agent_seconds     AS "agentSeconds",
            c.hold_seconds      AS "holdSeconds",
            c.hold_count        AS "holdCount",
            c.acw_seconds       AS "ACWSeconds",
            c.in_queue_seconds  AS "inQueueSeconds",
            c.abandoned,
            c.is_outbound,
            c.is_live,
            cq.quality_label,
            cq.quality_score,
            cq.c1_greeting_pass,
            cq.c2_authentication_pass,
            cq.c3_offer_assistance_pass,
            cq.criteria_pass_rate,
            cf.agent_word_count,
            cf.customer_word_count,
            cf.talk_ratio,
            cf.has_greeting,
            cf.has_closing,
            cf.has_authentication,
            cf.hour_of_day,
            cf.day_of_week,
            cf.is_weekend
        FROM calls c
        LEFT JOIN call_quality cq ON c.contact_id = cq.contact_id
        LEFT JOIN call_features cf ON c.contact_id = cf.contact_id
        {where}
        ORDER BY c.contact_start DESC
        {limit_clause}
    """
    params = {"label": label.upper()} if label else {}
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn, params=params)

    # Type coercions
    num_cols = ["totalDurationSeconds", "agentSeconds", "holdSeconds",
                "ACWSeconds", "inQueueSeconds", "quality_score", "holdCount"]
    for c in num_cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "contactStart" in df.columns:
        df["contactStart"] = pd.to_datetime(df["contactStart"], utc=True, errors="coerce")
    return df


def count_calls(label: str = None) -> int:
    where = "WHERE cq.quality_label = :label" if label else ""
    sql = f"""
        SELECT COUNT(*) FROM calls c
        LEFT JOIN call_quality cq ON c.contact_id = cq.contact_id
        {where}
    """
    params = {"label": label.upper()} if label else {}
    with engine.connect() as conn:
        result = conn.execute(text(sql), params)
        return result.scalar() or 0


def load_single_call(contact_id: int) -> dict | None:
    """Load a single call row as a dict (for framework scoring)."""
    sql = """
        SELECT
            c.contact_id        AS "contactId",
            c.contact_start     AS "contactStart",
            c.skill_name        AS "skillName",
            c.team_name         AS "teamName",
            c.agent_id          AS "agentId",
            c.total_duration_sec AS "totalDurationSeconds",
            c.agent_seconds     AS "agentSeconds",
            c.hold_seconds      AS "holdSeconds",
            c.hold_count        AS "holdCount",
            c.acw_seconds       AS "ACWSeconds",
            c.in_queue_seconds  AS "inQueueSeconds",
            c.abandoned,
            c.is_live,
            cq.quality_label,
            cq.quality_score,
            cq.c1_greeting_pass,
            cq.c2_authentication_pass,
            cq.c3_offer_assistance_pass,
            cf.agent_word_count,
            cf.customer_word_count,
            cf.talk_ratio,
            cf.has_greeting,
            cf.has_closing,
            cf.has_authentication,
            cf.hour_of_day,
            cf.day_of_week,
            cf.is_weekend
        FROM calls c
        LEFT JOIN call_quality cq ON c.contact_id = cq.contact_id
        LEFT JOIN call_features cf ON c.contact_id = cf.contact_id
        WHERE c.contact_id = :cid
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn, params={"cid": contact_id})
    if df.empty:
        return None
    return df.iloc[0].to_dict()


# ── Stats queries ─────────────────────────────────────────────────────────────

def get_quality_counts() -> dict:
    sql = """
        SELECT quality_label, COUNT(*) AS cnt
        FROM call_quality
        GROUP BY quality_label
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    counts = dict(zip(df["quality_label"], df["cnt"]))
    total = int(df["cnt"].sum())
    return {
        "GOOD":    int(counts.get("GOOD", 0)),
        "PARTIAL": int(counts.get("PARTIAL", 0)),
        "BAD":     int(counts.get("BAD", 0)),
        "total":   total,
    }


def get_overview_stats() -> dict:
    sql = """
        SELECT
            COUNT(*)                        AS total_calls,
            AVG(c.total_duration_sec) / 60  AS avg_duration_min,
            AVG(cq.quality_score)           AS avg_quality_score,
            SUM(CASE WHEN cq.quality_label = 'GOOD' THEN 1 ELSE 0 END)::float
                / NULLIF(COUNT(*), 0) * 100 AS good_calls_pct,
            SUM(CASE WHEN c.hold_seconds > 0 THEN 1 ELSE 0 END) AS calls_with_hold
        FROM calls c
        LEFT JOIN call_quality cq ON c.contact_id = cq.contact_id
    """
    with engine.connect() as conn:
        row = conn.execute(text(sql)).mappings().fetchone()
    return {
        "total_calls":       int(row["total_calls"] or 0),
        "avg_duration_min":  round(float(row["avg_duration_min"] or 0), 1),
        "avg_quality_score": round(float(row["avg_quality_score"] or 0), 1),
        "good_calls_pct":    round(float(row["good_calls_pct"] or 0), 1),
        "calls_with_hold":   int(row["calls_with_hold"] or 0),
    }


def get_skill_stats() -> dict:
    sql = """
        SELECT c.skill_name, AVG(cq.quality_score) AS avg_score
        FROM calls c
        JOIN call_quality cq ON c.contact_id = cq.contact_id
        GROUP BY c.skill_name
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return {row["skill_name"].split(".")[0]: round(float(row["avg_score"]), 2)
            for _, row in df.iterrows()}


def get_criteria_stats() -> dict:
    sql = """
        SELECT
            AVG(CASE WHEN c1_greeting_pass        THEN 1.0 ELSE 0.0 END) * 100 AS greeting,
            AVG(CASE WHEN c2_authentication_pass  THEN 1.0 ELSE 0.0 END) * 100 AS auth,
            AVG(CASE WHEN c3_offer_assistance_pass THEN 1.0 ELSE 0.0 END) * 100 AS offer
        FROM call_quality
    """
    with engine.connect() as conn:
        row = conn.execute(text(sql)).mappings().fetchone()
    return {
        "Greeting":          round(float(row["greeting"] or 0), 1),
        "Authentication":    round(float(row["auth"] or 0), 1),
        "Offer Assistance":  round(float(row["offer"] or 0), 1),
    }


def get_hourly_stats() -> dict:
    sql = """
        SELECT EXTRACT(HOUR FROM contact_start)::int AS hour, COUNT(*) AS cnt
        FROM calls
        WHERE contact_start IS NOT NULL
        GROUP BY hour
        ORDER BY hour
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return dict(zip(df["hour"].astype(int), df["cnt"].astype(int)))


def get_daily_stats() -> dict:
    sql = """
        SELECT contact_start::date AS date, COUNT(*) AS cnt
        FROM calls
        WHERE contact_start IS NOT NULL
        GROUP BY date
        ORDER BY date
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return {str(row["date"]): int(row["cnt"]) for _, row in df.iterrows()}


def get_duration_stats() -> dict:
    sql = """
        SELECT
            CASE
                WHEN total_duration_sec < 600  THEN '<10 min'
                WHEN total_duration_sec < 1200 THEN '10-20 min'
                WHEN total_duration_sec < 1800 THEN '20-30 min'
                ELSE '>30 min'
            END AS bucket,
            COUNT(*) AS cnt
        FROM calls
        GROUP BY bucket
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    order = ["<10 min", "10-20 min", "20-30 min", ">30 min"]
    result = {b: 0 for b in order}
    for _, row in df.iterrows():
        result[row["bucket"]] = int(row["cnt"])
    return result


def get_framework_scores_data() -> pd.DataFrame:
    """
    Load all calls needed for framework scoring.
    Includes both historical and live calls (is_live flag).
    """
    return load_calls_df()


# ── Customer Insights queries ─────────────────────────────────────────────────

def get_issue_distribution() -> dict:
    sql = """
        SELECT primary_issue, COUNT(*) AS cnt
        FROM customer_insights
        GROUP BY primary_issue
        ORDER BY cnt DESC
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return dict(zip(df["primary_issue"], df["cnt"].astype(int)))


def get_sentiment_distribution() -> dict:
    sql = """
        SELECT sentiment, COUNT(*) AS cnt,
               ROUND(AVG(sentiment_score)::numeric, 3) AS avg_score
        FROM customer_insights
        GROUP BY sentiment
    """
    with engine.connect() as conn:
        df = pd.read_sql(text(sql), conn)
    return df.set_index("sentiment")[["cnt","avg_score"]].to_dict(orient="index")


def get_emotion_stats() -> dict:
    sql = """
        SELECT
            SUM(emotion_angry)      AS angry,
            SUM(emotion_upset)      AS upset,
            SUM(emotion_frustrated) AS frustrated,
            SUM(emotion_confused)   AS confused,
            SUM(emotion_anxious)    AS anxious,
            SUM(emotion_impatient)  AS impatient,
            SUM(emotion_satisfied)  AS satisfied,
            COUNT(*)                AS total
        FROM customer_insights
    """
    with engine.connect() as conn:
        row = conn.execute(text(sql)).mappings().fetchone()
    total = int(row["total"] or 1)
    return {
        k: {"count": int(row[k] or 0), "pct": round(int(row[k] or 0) / total * 100, 1)}
        for k in ["angry","upset","frustrated","confused","anxious","impatient","satisfied"]
    }


def get_signal_stats() -> dict:
    sql = """
        SELECT
            SUM(escalation_request) AS escalation,
            SUM(repeat_contact)     AS repeat_contact,
            SUM(resolution_signal)  AS resolution,
            SUM(urgency_signal)     AS urgency,
            COUNT(*)                AS total
        FROM customer_insights
    """
    with engine.connect() as conn:
        row = conn.execute(text(sql)).mappings().fetchone()
    total = int(row["total"] or 1)
    return {
        k: {"count": int(row[k] or 0), "pct": round(int(row[k] or 0) / total * 100, 1)}
        for k in ["escalation","repeat_contact","resolution","urgency"]
    }


def get_calls_by_issue(issue: str = None, sentiment: str = None, page: int = 1, page_size: int = 20) -> dict:
    """Return paginated calls filtered by issue and/or sentiment."""
    offset = (page - 1) * page_size
    conditions = []
    params: dict = {"lim": page_size, "off": offset}

    if issue:
        conditions.append("ci.primary_issue = :issue")
        params["issue"] = issue
    if sentiment:
        conditions.append("ci.sentiment = :sentiment")
        params["sentiment"] = sentiment

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    count_sql = f"""
        SELECT COUNT(*) FROM customer_insights ci
        JOIN calls c ON ci.contact_id = c.contact_id
        {where}
    """
    sql = f"""
        SELECT
            c.contact_id        AS "contactId",
            c.contact_start     AS "contactStart",
            c.skill_name        AS "skillName",
            c.team_name         AS "teamName",
            cq.quality_label,
            cq.quality_score,
            ci.primary_issue,
            ci.sentiment,
            ci.sentiment_score,
            ci.emotion_angry, ci.emotion_frustrated, ci.emotion_upset,
            ci.emotion_confused, ci.emotion_anxious, ci.emotion_satisfied,
            ci.escalation_request, ci.repeat_contact, ci.urgency_signal,
            ci.resolution_signal, ci.ces_proxy,
            ci.cust_word_count, ci.cust_question_count
        FROM customer_insights ci
        JOIN calls c  ON ci.contact_id = c.contact_id
        LEFT JOIN call_quality cq ON ci.contact_id = cq.contact_id
        {where}
        ORDER BY c.contact_start DESC
        LIMIT :lim OFFSET :off
    """
    with engine.connect() as conn:
        total = conn.execute(text(count_sql), params).scalar() or 0
        df = pd.read_sql(text(sql), conn, params=params)
    if "contactStart" in df.columns:
        df["contactStart"] = df["contactStart"].astype(str)
    return {
        "total": total, "page": page, "page_size": page_size,
        "data": df.fillna("").to_dict(orient="records")
    }
