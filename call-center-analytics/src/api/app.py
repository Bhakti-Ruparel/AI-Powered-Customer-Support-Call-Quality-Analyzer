"""
app.py  —  FastAPI backend for the Call Center Analytics platform.

Endpoints
---------
GET  /health
GET  /stats/quality          label distribution
GET  /stats/skills           avg quality score per skill queue
GET  /stats/overview         KPI summary card data
GET  /stats/hourly           call volume by hour
GET  /stats/daily            call volume by date
GET  /stats/criteria         c1/c2/c3 pass rates
GET  /stats/duration         duration bucket distribution
GET  /calls                  paginated call list
POST /predict                quality prediction
POST /chat                   RAG chatbot answer
"""

import os, sys
import pandas as pd
import numpy as np
import asyncio
import json
from pathlib import Path
from dotenv import load_dotenv

# Load .env before any DB imports so DATABASE_URL is set
load_dotenv(Path(__file__).parents[2] / ".env")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from typing import Optional, List

sys.path.append(os.path.join(os.path.dirname(__file__), "..", ".."))

app = FastAPI(title="Call Center Analytics API", version="1.0.0")

# Allow the HTML frontend to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the frontend static files
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
if os.path.exists(FRONTEND_DIR):
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

# ── Data source: PostgreSQL ───────────────────────────────────────────────────

from src.database.db_queries import (
    load_calls_df, count_calls, load_single_call,
    get_quality_counts, get_overview_stats, get_skill_stats,
    get_criteria_stats, get_hourly_stats, get_daily_stats,
    get_duration_stats, get_framework_scores_data,
    get_issue_distribution, get_sentiment_distribution,
    get_emotion_stats, get_signal_stats, get_calls_by_issue,
)

# CSV fallback paths (used only for framework scoring when DB is unavailable)
RAW_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "raw",
    "call_center_labelled_2500.csv"
)

def _load_df() -> pd.DataFrame:
    """Load calls from PostgreSQL. Falls back to CSV if DB is unreachable."""
    try:
        return load_calls_df()
    except Exception as e:
        print(f"[app] DB unavailable ({e}), falling back to CSV.")
        if not os.path.exists(RAW_PATH):
            raise HTTPException(status_code=503, detail="Database unavailable and no CSV fallback found.")
        df = pd.read_csv(RAW_PATH, low_memory=False)
        num = ["totalDurationSeconds","agentSeconds","holdSeconds","ACWSeconds",
               "inQueueSeconds","quality_score","holdCount"]
        for c in num:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        if "contactStart" in df.columns:
            df["contactStart"] = pd.to_datetime(df["contactStart"], utc=True, errors="coerce")
        return df

# ── Schemas ───────────────────────────────────────────────────────────────────

class CallRecord(BaseModel):
    contact_id: int
    agent_conversation: str = ""
    customer_conversation: str = ""
    total_duration_seconds: float = 0.0
    agent_seconds: float = 0.0
    hold_seconds: float = 0.0
    acw_seconds: float = 0.0
    in_queue_seconds: float = 0.0
    hold_count: float = 0.0
    skill_name: Optional[str] = None
    # feature fields
    agent_word_count: float = 0.0
    customer_word_count: float = 0.0
    talk_ratio: float = 0.0
    has_greeting: float = 0.0
    has_closing: float = 0.0
    has_authentication: float = 0.0
    silence_count: float = 0.0
    hold_ratio: float = 0.0
    acw_ratio: float = 0.0
    queue_total: float = 0.0
    hour_of_day: float = 0.0
    day_of_week: float = 0.0
    is_weekend: float = 0.0
    criteria_pass_rate: Optional[float] = None

class ChatRequest(BaseModel):
    question: str

# ── Lazy singletons ───────────────────────────────────────────────────────────

_model = None
_chat_chain = None

def get_model():
    global _model
    # Always reload — picks up retrained model without server restart
    from src.ml.predict import load_model
    _model = load_model()
    return _model

def get_chain():
    global _chat_chain
    if _chat_chain is None:
        try:
            from src.genai.chatbot import load_chain
            _chat_chain = load_chain()
            print("[app] RAG chain loaded successfully.")
        except Exception as e:
            print(f"[app] RAG chain unavailable ({e}). Falling back to rule-based answers.")
    return _chat_chain

# ══════════════════════════════════════════════════════════════════════════════
# Routes — serve frontend pages
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/framework-page")
def serve_framework():
    return FileResponse(os.path.join(FRONTEND_DIR, "framework.html"))

@app.get("/")
def serve_index():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

@app.get("/dashboard")
def serve_dashboard():
    return FileResponse(os.path.join(FRONTEND_DIR, "dashboard.html"))

@app.get("/predict-page")
def serve_predict():
    return FileResponse(os.path.join(FRONTEND_DIR, "predict.html"))

# ══════════════════════════════════════════════════════════════════════════════
# Routes — API
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stats/personas")
def persona_stats():
    """Return persona-specific KPIs for all 6 personas."""
    df = _load_df()
    total = len(df)

    def pct(n): return round(n / total * 100, 1)
    def safe_mean(col): return round(float(df[col].mean()), 1) if col in df.columns else 0

    # ── Manager ───────────────────────────────────────────────────────────────
    good_n = int((df["quality_label"] == "GOOD").sum()) if "quality_label" in df.columns else 0
    manager = {
        "total_calls":       total,
        "good_pct":          pct(good_n),
        "bad_pct":           pct(int((df["quality_label"] == "BAD").sum())) if "quality_label" in df.columns else 0,
        "avg_quality_score": safe_mean("quality_score"),
        "avg_duration_min":  round(float(df["totalDurationSeconds"].mean() / 60), 1) if "totalDurationSeconds" in df.columns else 0,
    }

    # ── Operations ────────────────────────────────────────────────────────────
    peak_hour = int(df["contactStart"].dt.hour.value_counts().idxmax()) if "contactStart" in df.columns else 0
    operations = {
        "peak_hour":         f"{peak_hour:02d}:00",
        "avg_handle_min":    round(float(df["totalDurationSeconds"].mean() / 60), 1) if "totalDurationSeconds" in df.columns else 0,
        "avg_acw_sec":       safe_mean("ACWSeconds"),
        "avg_queue_sec":     safe_mean("inQueueSeconds"),
        "calls_with_hold":   pct(int((df["holdSeconds"] > 0).sum())) if "holdSeconds" in df.columns else 0,
    }

    # ── CX Manager ────────────────────────────────────────────────────────────
    cx = {}
    for col, name in [("c1_greeting_pass","greeting"), ("c2_authentication_pass","auth"), ("c3_offer_assistance_pass","offer")]:
        if col in df.columns:
            cx[name + "_pct"] = round(df[col].map(lambda x: str(x).lower() == "true").mean() * 100, 1)
    p95 = float(df["totalDurationSeconds"].quantile(0.95)) if "totalDurationSeconds" in df.columns else 0
    cx["long_calls_pct"] = pct(int((df["totalDurationSeconds"] >= p95).sum())) if "totalDurationSeconds" in df.columns else 0

    # ── Agent ─────────────────────────────────────────────────────────────────
    try:
        from src.database.db_queries import engine as _eng
        from sqlalchemy import text as _text
        with _eng.connect() as _conn:
            _agent_row = _conn.execute(_text("""
                SELECT COUNT(DISTINCT c.agent_id)          AS n_agents,
                       COUNT(*)                            AS total_calls,
                       AVG(c.hold_seconds)                 AS avg_hold,
                       AVG(cf.agent_word_count)            AS avg_words
                FROM calls c
                LEFT JOIN call_features cf ON c.contact_id = cf.contact_id
            """)).mappings().fetchone()
        n_agents        = int(_agent_row["n_agents"] or 0)
        calls_per_agent = round(int(_agent_row["total_calls"] or 0) / max(n_agents, 1), 1)
        avg_hold        = round(float(_agent_row["avg_hold"] or 0), 1)
        avg_words       = round(float(_agent_row["avg_words"] or 0), 1)
    except Exception:
        n_agents        = int(df["agentId"].nunique()) if "agentId" in df.columns else 0
        calls_per_agent = round(total / n_agents, 1) if n_agents > 0 else 0
        avg_hold        = safe_mean("holdSeconds")
        avg_words       = safe_mean("agent_word_count") if "agent_word_count" in df.columns else 0

    agent = {
        "unique_agents":     n_agents,
        "calls_per_agent":   calls_per_agent,
        "avg_hold_sec":      avg_hold,
        "avg_agent_words":   avg_words,
    }

    # ── Product ───────────────────────────────────────────────────────────────
    product = {}
    if "skillName" in df.columns and "quality_label" in df.columns:
        bad_by_skill = df[df["quality_label"] == "BAD"]["skillName"].value_counts().head(3)
        product["top_problem_queues"] = [k.split(".")[0] for k in bad_by_skill.index.tolist()]
        product["bad_call_count"]     = int((df["quality_label"] == "BAD").sum())

    # ── Data Science ──────────────────────────────────────────────────────────
    ds = {
        "model_accuracy":   82.0,
        "features_used":    18,
        "training_samples": 2000,
        "test_samples":     500,
        "f1_macro":         82.7,
    }

    return {
        "manager":    manager,
        "operations": operations,
        "cx":         cx,
        "agent":      agent,
        "product":    product,
        "datascience": ds,
    }


@app.get("/stats/overview")
def overview_stats():
    try:
        return get_overview_stats()
    except Exception:
        df = _load_df()
        good = int((df["quality_label"] == "GOOD").sum()) if "quality_label" in df.columns else 0
        return {
            "total_calls":       int(len(df)),
            "avg_duration_min":  round(float(df["totalDurationSeconds"].mean() / 60), 1),
            "avg_quality_score": round(float(df["quality_score"].mean()), 1),
            "good_calls_pct":    round(good / len(df) * 100, 1),
            "calls_with_hold":   int((df["holdSeconds"] > 0).sum()),
        }


@app.get("/stats/quality")
def quality_stats():
    try:
        return get_quality_counts()
    except Exception:
        df = _load_df()
        counts = df["quality_label"].value_counts().to_dict()
        return {"GOOD": counts.get("GOOD", 0), "PARTIAL": counts.get("PARTIAL", 0),
                "BAD": counts.get("BAD", 0), "total": int(len(df))}


@app.get("/stats/skills")
def skill_stats():
    try:
        return get_skill_stats()
    except Exception:
        df = _load_df()
        result = df.groupby("skillName")["quality_score"].mean().round(2)
        return {k.split(".")[0]: float(v) for k, v in result.items()}


@app.get("/stats/criteria")
def criteria_stats():
    try:
        return get_criteria_stats()
    except Exception:
        df = _load_df()
        out = {}
        for col, label in [("c1_greeting_pass","Greeting"),
                            ("c2_authentication_pass","Authentication"),
                            ("c3_offer_assistance_pass","Offer Assistance")]:
            if col in df.columns:
                rate = df[col].map(lambda x: str(x).lower() == "true").mean()
                out[label] = round(float(rate) * 100, 1)
        return out


@app.get("/stats/hourly")
def hourly_stats():
    try:
        return get_hourly_stats()
    except Exception:
        df = _load_df()
        if "contactStart" not in df.columns:
            return {}
        df["hour"] = df["contactStart"].dt.hour
        return df.groupby("hour").size().to_dict()


@app.get("/stats/daily")
def daily_stats():
    try:
        return get_daily_stats()
    except Exception:
        df = _load_df()
        if "contactStart" not in df.columns:
            return {}
        df["date"] = df["contactStart"].dt.strftime("%Y-%m-%d")
        return df.groupby("date").size().sort_index().to_dict()


@app.get("/stats/duration")
def duration_stats():
    try:
        return get_duration_stats()
    except Exception:
        df = _load_df()
        bins   = [0, 600, 1200, 1800, 2400]
        labels = ["<10 min", "10-20 min", "20-30 min", ">30 min"]
        df["bucket"] = pd.cut(df["totalDurationSeconds"], bins=bins, labels=labels)
        return df["bucket"].value_counts().reindex(labels).fillna(0).astype(int).to_dict()


@app.get("/calls")
def list_calls(page: int = 1, page_size: int = 20, label: Optional[str] = None):
    try:
        total = count_calls(label)
        df = load_calls_df(label=label, page=page, page_size=page_size)
        cols = ["contactId","quality_label","quality_score","skillName",
                "teamName","totalDurationSeconds","contactStart"]
        cols = [c for c in cols if c in df.columns]
        df = df[cols].copy()
        if "contactStart" in df.columns:
            df["contactStart"] = df["contactStart"].astype(str)
        return {"total": total, "page": page, "page_size": page_size,
                "data": df.fillna("").to_dict(orient="records")}
    except Exception:
        df = _load_df()
        cols = ["contactId","quality_label","quality_score","skillName",
                "teamName","totalDurationSeconds","contactStart"]
        cols = [c for c in cols if c in df.columns]
        df = df[cols].copy()
        if label:
            df = df[df["quality_label"].str.upper() == label.upper()]
        if "contactStart" in df.columns:
            df["contactStart"] = df["contactStart"].astype(str)
        total = len(df)
        start = (page - 1) * page_size
        page_df = df.iloc[start: start + page_size]
        return {"total": total, "page": page, "page_size": page_size,
                "data": page_df.fillna("").to_dict(orient="records")}


@app.post("/predict")
def predict(record: CallRecord):
    model = get_model()
    data = record.model_dump()
    print(f"[predict] incoming: {data}")
    result = model.predict_single(data)
    print(f"[predict] result: {result}")
    return {
        "contact_id":       record.contact_id,
        "predicted_label":  result["label"],
        "predicted_score":  result["score"],
        "confidence":       result["confidence"],
    }


# ══════════════════════════════════════════════════════════════════════════════
# Routes — Quality Framework
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/framework")
def get_framework():
    from src.quality_framework.framework_engine import load_framework
    return load_framework()


@app.put("/framework")
def update_framework(body: dict):
    global _fw_scores_cache, _fw_scores_ts
    from src.quality_framework.framework_engine import save_framework
    save_framework(body)
    _fw_scores_cache = None  # invalidate cache
    _fw_scores_ts    = 0.0
    return {"status": "saved"}


@app.post("/framework/score")
def score_single_call(contact_id: int):
    """Score a specific call using the current framework — checks DB first, then CSV fallback."""
    from src.quality_framework.framework_engine import load_framework, score_call

    # Try DB first
    try:
        row = load_single_call(contact_id)
    except Exception:
        row = None

    # CSV fallback (raw + live)
    if row is None:
        df = _load_df()
        row_df = df[df["contactId"] == contact_id]
        if row_df.empty:
            raise HTTPException(status_code=404, detail=f"Call {contact_id} not found.")
        row = row_df.iloc[0].to_dict()

    fw = load_framework()
    return {"contact_id": contact_id, **score_call(row, fw)}


_fw_scores_cache = None
_fw_scores_ts    = 0.0

@app.get("/framework/scores")
def framework_scores_overview():
    """Score all calls with the current framework — cached for 60 s."""
    import time
    global _fw_scores_cache, _fw_scores_ts
    if _fw_scores_cache and (time.time() - _fw_scores_ts) < 60:
        return _fw_scores_cache

    from src.quality_framework.framework_engine import load_framework, score_call

    # Load from DB (includes both historical and live calls via is_live flag)
    try:
        df = get_framework_scores_data()
    except Exception:
        df = _load_df()

    fw     = load_framework()
    scores = [score_call(row.to_dict(), fw)["total_score"] for _, row in df.iterrows()]
    arr    = np.array(scores)
    _fw_scores_cache = {
        "mean":        round(float(arr.mean()), 1),
        "median":      round(float(np.median(arr)), 1),
        "min":         round(float(arr.min()), 1),
        "max":         round(float(arr.max()), 1),
        "good_pct":    round(float((arr >= 80).mean() * 100), 1),
        "partial_pct": round(float(((arr >= 50) & (arr < 80)).mean() * 100), 1),
        "bad_pct":     round(float((arr < 50).mean() * 100), 1),
        "total_calls": len(scores),
    }
    _fw_scores_ts = time.time()
    return _fw_scores_cache


# ══════════════════════════════════════════════════════════════════════════════
# Routes — Customer Insights
# ══════════════════════════════════════════════════════════════════════════════

@app.get("/insights/issues")
def insight_issues():
    """Issue category distribution across all calls."""
    return get_issue_distribution()


@app.get("/insights/sentiment")
def insight_sentiment():
    """Sentiment distribution and average scores."""
    return get_sentiment_distribution()


@app.get("/insights/emotions")
def insight_emotions():
    """Emotion flag counts and percentages."""
    return get_emotion_stats()


@app.get("/insights/signals")
def insight_signals():
    """Escalation, repeat contact, resolution and urgency signal rates."""
    return get_signal_stats()


@app.get("/insights/calls")
def insight_calls_by_issue(issue: Optional[str] = None, sentiment: Optional[str] = None, page: int = 1, page_size: int = 20):
    """Paginated call list filtered by issue and/or sentiment — for transcript browsing."""
    return get_calls_by_issue(issue=issue, sentiment=sentiment, page=page, page_size=page_size)


@app.post("/chat")
def chat(req: ChatRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    chain = get_chain()
    if chain is not None:
        try:
            from src.genai.chatbot import ask
            return {"answer": ask(req.question, chain)}
        except Exception as e:
            print(f"[app] RAG chain error: {e} — falling back to rule-based.")
    return {"answer": _rule_based_answer(req.question)}


def _rule_based_answer(question: str) -> str:
    """Answer analytical questions directly from the dataset."""
    q = question.lower().strip()
    try:
        df    = _load_df()
        total = len(df)

        # ── Specific labels / features FIRST (before generic "how many") ──────
        if "good" in q:
            n = int((df["quality_label"] == "GOOD").sum())
            return f"{n:,} calls ({n/total:.1%}) are rated GOOD."

        if "bad" in q:
            n = int((df["quality_label"] == "BAD").sum())
            return f"{n:,} calls ({n/total:.1%}) are rated BAD."

        if "partial" in q:
            n = int((df["quality_label"] == "PARTIAL").sum())
            return f"{n:,} calls ({n/total:.1%}) are rated PARTIAL."

        if "hold" in q and "holdSeconds" in df.columns:
            n   = int((df["holdSeconds"] > 0).sum())
            avg = df[df["holdSeconds"] > 0]["holdSeconds"].mean()
            return (f"{n:,} calls ({n/total:.1%}) involved at least one hold. "
                    f"Average hold duration: {avg:.0f} seconds.")

        # ── Generic volume ────────────────────────────────────────────────────
        if any(w in q for w in ["total", "how many", "count", "number of call"]):
            return f"The dataset contains {total:,} calls in total."

        # ── Distribution ──────────────────────────────────────────────────────
        if any(w in q for w in ["distribution", "breakdown", "split", "label"]):
            counts = df["quality_label"].value_counts()
            lines  = [f"• {k}: {v:,} ({v/total:.1%})" for k, v in counts.items()]
            return "Quality label distribution:\n" + "\n".join(lines)

        # ── Duration ──────────────────────────────────────────────────────────
        if any(w in q for w in ["duration", "long", "minute", "time", "aht", "handle"]):
            avg = df["totalDurationSeconds"].mean() / 60
            mx  = df["totalDurationSeconds"].max()  / 60
            mn  = df["totalDurationSeconds"].min()  / 60
            return (f"Average call duration is {avg:.1f} min "
                    f"(min: {mn:.1f} min, max: {mx:.1f} min).")

        # ── Quality score ─────────────────────────────────────────────────────
        if "quality" in q and "score" in q:
            s = df["quality_score"].mean()
            return f"The average quality score is {s:.1f} out of 100."

        if any(w in q for w in ["avg score", "average score", "mean score"]):
            s = df["quality_score"].mean()
            return f"The average quality score is {s:.1f} out of 100."

        # ── Skill queues ──────────────────────────────────────────────────────
        if any(w in q for w in ["best", "top", "highest"]) and any(w in q for w in ["skill", "queue"]):
            ss   = df.groupby("skillName")["quality_score"].mean()
            best = ss.idxmax()
            return f"Best skill queue: {best.split('.')[0]} (avg score {ss.max():.1f})."

        if any(w in q for w in ["worst", "lowest", "poor"]) and any(w in q for w in ["skill", "queue"]):
            ss    = df.groupby("skillName")["quality_score"].mean()
            worst = ss.idxmin()
            return f"Lowest skill queue: {worst.split('.')[0]} (avg score {ss.min():.1f})."

        if any(w in q for w in ["skill", "queue"]):
            ss    = df.groupby("skillName")["quality_score"].mean().round(1)
            lines = [f"• {k.split('.')[0]}: {v}" for k, v in ss.items()]
            return "Avg quality score by skill queue:\n" + "\n".join(lines)

        # ── Compliance ────────────────────────────────────────────────────────
        if any(w in q for w in ["greeting", "c1"]):
            if "c1_greeting_pass" in df.columns:
                r = df["c1_greeting_pass"].map(lambda x: str(x).lower() == "true").mean()
                return f"Greeting compliance (C1) pass rate: {r:.1%}."

        if any(w in q for w in ["auth", "c2", "verif"]):
            if "c2_authentication_pass" in df.columns:
                r = df["c2_authentication_pass"].map(lambda x: str(x).lower() == "true").mean()
                return f"Authentication compliance (C2) pass rate: {r:.1%}."

        if any(w in q for w in ["offer", "assist", "c3"]):
            if "c3_offer_assistance_pass" in df.columns:
                r = df["c3_offer_assistance_pass"].map(lambda x: str(x).lower() == "true").mean()
                return f"Offer-of-assistance compliance (C3) pass rate: {r:.1%}."

        if any(w in q for w in ["compliance", "criteria", "pass rate"]):
            lines = []
            for col, name in [("c1_greeting_pass", "Greeting (C1)"),
                               ("c2_authentication_pass", "Authentication (C2)"),
                               ("c3_offer_assistance_pass", "Offer Assistance (C3)")]:
                if col in df.columns:
                    r = df[col].map(lambda x: str(x).lower() == "true").mean()
                    lines.append(f"• {name}: {r:.1%}")
            return "Quality criteria pass rates:\n" + "\n".join(lines)

        # ── Agents ────────────────────────────────────────────────────────────
        if "agent" in q and any(w in q for w in ["how many", "count", "number"]):
            n = df["agentId"].nunique() if "agentId" in df.columns else "unknown"
            return f"There are {n} unique agents in the dataset."

        # ── Teams ─────────────────────────────────────────────────────────────
        if "team" in q and "teamName" in df.columns:
            teams = df["teamName"].value_counts()
            lines = [f"• {k}: {v:,} calls" for k, v in teams.items()]
            return "Calls by team:\n" + "\n".join(lines)

        # ── Abandoned ─────────────────────────────────────────────────────────
        if "abandon" in q and "abandoned" in df.columns:
            n = int(df["abandoned"].map(lambda x: str(x).lower() == "true").sum())
            return f"{n:,} calls ({n/total:.1%}) were abandoned."

        # ── ACW ───────────────────────────────────────────────────────────────
        if "acw" in q or "after call" in q:
            avg = df["ACWSeconds"].mean()
            return f"Average After Call Work (ACW): {avg:.1f} seconds."

        # ── Queue wait ────────────────────────────────────────────────────────
        if "queue" in q and ("wait" in q or "time" in q):
            avg = df["inQueueSeconds"].mean()
            return f"Average in-queue wait time: {avg:.1f} seconds."

        # ── Fallback ──────────────────────────────────────────────────────────
        return (
            "I can answer questions about your call center data. Try:\n"
            "• How many total calls?\n"
            "• What is the average call duration?\n"
            "• What is the quality score distribution?\n"
            "• Which skill queue performs best?\n"
            "• What is the greeting pass rate?\n"
            "• How many calls had a hold?"
        )

    except Exception as e:
        return f"Sorry, I encountered an error: {e}"


# ══════════════════════════════════════════════════════════════════════════════
# Routes — Real-time Ingestion
# ══════════════════════════════════════════════════════════════════════════════

class IngestRequest(BaseModel):
    records: List[dict]

class SimulateRequest(BaseModel):
    n: int = 10
    seed: Optional[int] = None


@app.post("/ingest/call")
def ingest_call(req: IngestRequest):
    """Ingest one or more raw call records through the full pipeline."""
    from src.ingestion.stream_processor import ingest
    if not req.records:
        raise HTTPException(status_code=400, detail="No records provided.")
    results = ingest(req.records)
    return {"ingested": len(results), "results": results}


@app.post("/ingest/simulate")
async def ingest_simulate(req: SimulateRequest):
    """Generate synthetic calls and push through the pipeline (runs in thread pool)."""
    import random
    from src.ingestion.data_simulator import generate_records
    from src.ingestion.stream_processor import ingest

    def _run():
        seed = req.seed if req.seed is not None else random.randint(0, 99999)
        df   = generate_records(n=req.n, seed=seed)
        results = ingest(df.to_dict(orient="records"))
        return {"ingested": len(results), "seed": seed, "results": results}

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _run)


@app.get("/ingest/status")
def ingest_status():
    """Return stats from the live ingested dataset."""
    from src.ingestion.stream_processor import get_live_stats
    return get_live_stats()


@app.get("/ingest/stream")
async def ingest_stream():
    """Server-Sent Events — non-blocking, uses asyncio.Queue."""
    from src.ingestion import stream_processor as sp

    q: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_event_loop()

    def on_event(event: dict):
        loop.call_soon_threadsafe(q.put_nowait, event)

    sp.subscribe(on_event)

    async def generator():
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            sp.unsubscribe(on_event)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        reload_dirs=["src", "frontend"],   # don't watch data/ — CSVs change constantly
    )
