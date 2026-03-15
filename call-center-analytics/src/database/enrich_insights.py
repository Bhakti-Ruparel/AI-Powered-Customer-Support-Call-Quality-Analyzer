"""
enrich_insights.py
Re-runs customer insight extraction with expanded emotion/signal patterns
and upserts results into the customer_insights table.

Usage:
    python -m src.database.enrich_insights
"""

import sys, re
from pathlib import Path

import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2]))

from src.database.db_connection import engine
from sqlalchemy import text

RAW_CSV      = Path(__file__).parents[2] / "data" / "raw" / "call_center_labelled_2500.csv"
INSIGHTS_CSV = Path(__file__).parents[2] / "data" / "processed" / "customer_insights.csv"

# ── Patterns ──────────────────────────────────────────────────────────────────

ISSUE_KEYWORDS = {
    'Login / Access':      r'log.?in|password|username|access|locked.?out|reset|credential|sign.?in|can.?t log|cannot log|account.*access|vpn|two.?factor|2fa|authenticat',
    'Software Install':    r'install|chrome|teams|salesforce|software|application|app|set.?up|setup|download',
    'Technical Issue':     r'error|crash|not.?work|broken|bug|glitch|slow|freeze|fail|issue|problem|trouble|having trouble|doesn.?t work|won.?t work',
    'Account Update':      r'update|change|address|email|phone|name|profile|information',
    'Billing / Payment':   r'bill|invoice|charge|payment|refund|overcharg|fee|price|cost|credit',
    'Cancellation':        r'cancel|terminat|close.?account|end.?service|discontinue',
    'Shipping / Delivery': r'ship|deliver|track|package|order|dispatch|arrival|delay',
    'Complaint':           r'complain|unacceptable|terrible|awful|horrible|worst|disappoint',
    'Information Request': r'how.?do|what.?is|can.?you|tell.?me|explain|information|question|help.?me',
    'Escalation Request':  r'manager|supervisor|escalat|speak.?to.?someone|transfer|higher.?up',
    'Repeat Contact':      r'called.?before|already.?called|last.?time|again|still.?not|never.?resolved|same.?issue',
}

EMOTION_PATTERNS = {
    'angry':      r'angry|furious|outraged|livid|mad at|rage|irate|ridiculous|unacceptable|this is insane|are you kidding|absurd',
    'upset':      r'upset|unhappy|disappointed|not happy|not satisfied|let down|this is not right|this is wrong|not okay',
    'frustrated': r'frustrated|frustrating|annoyed|annoying|fed up|sick of|tired of|still not|keeps happening|every time|again and again|not working again|keeps failing',
    'confused':   r"confused|confusing|don.?t understand|unclear|not sure what|lost|what do you mean|i don.?t get|how do i|what does that|don.?t know how",
    'anxious':    r'worried|anxious|nervous|scared|afraid|concern|urgent|emergency|asap|right away|as soon as possible|critical|need this today|need it now|time sensitive',
    'impatient':  r'hurry|quickly|fast|right now|immediately|been waiting|long time|too long|forever|how much longer|still on hold|waiting for',
    'satisfied':  r'thank you|thanks|great|perfect|wonderful|appreciate|happy|pleased|resolved|works|working now|all set|got it|that works|sorted|that.?s it|excellent',
    'helpless':   r"can.?t figure|don.?t know how|no idea|completely lost|nothing works|tried everything|don.?t know what to do|at a loss|no clue",
    'resigned':   r"okay i.?ll wait|i guess|whatever|fine then|if you say so|i suppose|alright then|okay okay|i.?ll just",
    'relieved':   r'finally|so glad|what a relief|thank goodness|at last|glad that|happy that|relieved|so relieved',
}

ESCALATION_PATTERNS = r'manager|supervisor|escalat|speak.?to.?someone|higher.?up|your.?boss|complaint.?department|legal|sue|lawyer|someone.?else'
REPEAT_PATTERNS     = r'called.?before|already.?called|last.?time|called.?yesterday|called.?last.?week|again|still.?not|never.?resolved|same.?issue|third.?time|second.?time|multiple.?times'
RESOLUTION_PATTERNS = r'problem.?solved|issue.?resolved|all.?set|fixed|sorted|working now|it.?works|yes it.?s working|that.?s it|that works|finally working|got it working'
URGENCY_PATTERNS    = r'urgent|emergency|asap|right.?now|immediately|critical|cannot.?wait|need.?it.?now|today|time.?sensitive|as.?soon.?as'


def primary_issue(text):
    t = str(text).lower()
    for issue, pattern in ISSUE_KEYWORDS.items():
        if re.search(pattern, t):
            return issue
    return 'Other'


def sentiment_score(text):
    POSITIVE = ['thank','thanks','great','good','excellent','perfect','appreciate',
                'helpful','wonderful','happy','pleased','satisfied','resolved',
                'works','working','fixed','okay','ok','sure','absolutely','got it']
    NEGATIVE = ['angry','upset','frustrated','annoyed','terrible','horrible','awful',
                'bad','worst','unacceptable','ridiculous','useless','waste','never',
                'wrong','cannot','not working','still broken','disappointed','furious',
                'outraged','sick','tired','fed up','trouble','having trouble','locked out',
                "can't",'cant',"doesn't",'doesnt',"didn't",'didnt']
    words = re.findall(r"[\w']+", str(text).lower())
    pos = sum(1 for w in words if w in POSITIVE)
    neg = sum(1 for w in words if w in NEGATIVE)
    total = pos + neg
    if total == 0:
        return 0.0
    return round((pos - neg) / total, 3)


def sentiment_label(score):
    if score > 0.05:  return 'Positive'
    if score < -0.05: return 'Negative'
    return 'Neutral'


def _safe_int(val, default=0):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _safe_float(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def enrich():
    print(f"[enrich] Reading {RAW_CSV}...")
    df = pd.read_csv(RAW_CSV, low_memory=False)
    df['cust'] = df['customer_conversation'].fillna('').str.lower()

    print("[enrich] Computing features...")

    df['primary_issue']   = df['cust'].apply(lambda t: primary_issue(t))
    df['sentiment_score'] = df['cust'].apply(sentiment_score)
    df['sentiment']       = df['sentiment_score'].apply(sentiment_label)

    for emotion, pattern in EMOTION_PATTERNS.items():
        df[f'emotion_{emotion}'] = df['cust'].str.contains(pattern, regex=True).astype(int)

    df['escalation_request'] = df['cust'].str.contains(ESCALATION_PATTERNS, regex=True).astype(int)
    df['repeat_contact']     = df['cust'].str.contains(REPEAT_PATTERNS,     regex=True).astype(int)
    df['resolution_signal']  = df['cust'].str.contains(RESOLUTION_PATTERNS, regex=True).astype(int)
    df['urgency_signal']     = df['cust'].str.contains(URGENCY_PATTERNS,    regex=True).astype(int)

    df['cust_word_count']     = df['customer_conversation'].fillna('').apply(lambda x: len(x.split()))
    df['cust_question_count'] = df['customer_conversation'].fillna('').apply(lambda x: x.count('?'))
    agent_wc = df['agent_conversation'].fillna('').apply(lambda x: len(x.split()))
    total_wc = df['cust_word_count'] + agent_wc
    df['cust_talk_ratio']   = (df['cust_word_count'] / total_wc.replace(0, np.nan)).round(3)
    df['cust_interruption'] = df['cust'].str.contains(r'wait|hold on|excuse me|let me finish', regex=True).astype(int)
    df['cust_profanity']    = df['cust'].str.contains(r'damn|hell|crap|stupid|idiot|dumb', regex=True).astype(int)

    df['ces_proxy'] = (
        df['repeat_contact']     * 3 +
        df['escalation_request'] * 2 +
        df['urgency_signal']     * 1 +
        (df['cust_question_count'] > 2).astype(int) * 1 +
        (df['cust_word_count'] > df['cust_word_count'].quantile(0.75)).astype(int) * 1
    )

    # Print distribution summary
    print("\n[enrich] Emotion counts:")
    for e in EMOTION_PATTERNS:
        col = f'emotion_{e}'
        n = int(df[col].sum())
        print(f"  {e:15s}: {n:4d} ({n/len(df):.1%})")

    print("\n[enrich] Sentiment distribution:")
    print(df['sentiment'].value_counts().to_string())

    print("\n[enrich] Issue distribution:")
    print(df['primary_issue'].value_counts().to_string())

    # ── Save to CSV (keeps file in sync with DB) ──────────────────────────────
    insight_cols = [
        'contactId', 'primary_issue', 'sentiment', 'sentiment_score',
        'emotion_angry', 'emotion_upset', 'emotion_frustrated', 'emotion_confused',
        'emotion_anxious', 'emotion_impatient', 'emotion_satisfied',
        'emotion_helpless', 'emotion_resigned', 'emotion_relieved',
        'escalation_request', 'repeat_contact', 'resolution_signal', 'urgency_signal',
        'cust_word_count', 'cust_question_count', 'cust_talk_ratio',
        'cust_interruption', 'cust_profanity', 'ces_proxy',
    ]
    present_cols = [c for c in insight_cols if c in df.columns]
    df[present_cols].to_csv(INSIGHTS_CSV, index=False)
    print(f"\n[enrich] Saved {len(df)} rows to {INSIGHTS_CSV}")

    # ── Upsert into DB ────────────────────────────────────────────────────────
    print("[enrich] Upserting into customer_insights...")
    upserted = 0
    with engine.begin() as conn:
        for _, row in df.iterrows():
            cid = _safe_int(row.get('contactId'))
            if not cid:
                continue
            conn.execute(text("""
                INSERT INTO customer_insights (
                    contact_id, primary_issue, sentiment, sentiment_score,
                    emotion_angry, emotion_upset, emotion_frustrated, emotion_confused,
                    emotion_anxious, emotion_impatient, emotion_satisfied,
                    emotion_helpless, emotion_resigned, emotion_relieved,
                    escalation_request, repeat_contact, resolution_signal, urgency_signal,
                    cust_word_count, cust_question_count, cust_talk_ratio,
                    cust_interruption, cust_profanity, ces_proxy
                ) VALUES (
                    :cid, :issue, :sent, :score,
                    :e_ang, :e_ups, :e_fru, :e_con,
                    :e_anx, :e_imp, :e_sat,
                    :e_hlp, :e_res, :e_rel,
                    :esc, :rep, :res, :urg,
                    :wc, :qc, :tr, :intr, :prof, :ces
                )
                ON CONFLICT (contact_id) DO UPDATE SET
                    primary_issue       = EXCLUDED.primary_issue,
                    sentiment           = EXCLUDED.sentiment,
                    sentiment_score     = EXCLUDED.sentiment_score,
                    emotion_angry       = EXCLUDED.emotion_angry,
                    emotion_upset       = EXCLUDED.emotion_upset,
                    emotion_frustrated  = EXCLUDED.emotion_frustrated,
                    emotion_confused    = EXCLUDED.emotion_confused,
                    emotion_anxious     = EXCLUDED.emotion_anxious,
                    emotion_impatient   = EXCLUDED.emotion_impatient,
                    emotion_satisfied   = EXCLUDED.emotion_satisfied,
                    emotion_helpless    = EXCLUDED.emotion_helpless,
                    emotion_resigned    = EXCLUDED.emotion_resigned,
                    emotion_relieved    = EXCLUDED.emotion_relieved,
                    escalation_request  = EXCLUDED.escalation_request,
                    repeat_contact      = EXCLUDED.repeat_contact,
                    resolution_signal   = EXCLUDED.resolution_signal,
                    urgency_signal      = EXCLUDED.urgency_signal,
                    cust_word_count     = EXCLUDED.cust_word_count,
                    cust_question_count = EXCLUDED.cust_question_count,
                    cust_talk_ratio     = EXCLUDED.cust_talk_ratio,
                    cust_interruption   = EXCLUDED.cust_interruption,
                    cust_profanity      = EXCLUDED.cust_profanity,
                    ces_proxy           = EXCLUDED.ces_proxy,
                    enriched_at         = NOW()
            """), {
                "cid":   cid,
                "issue": row['primary_issue'],
                "sent":  row['sentiment'],
                "score": _safe_float(row['sentiment_score']),
                "e_ang": _safe_int(row.get('emotion_angry')),
                "e_ups": _safe_int(row.get('emotion_upset')),
                "e_fru": _safe_int(row.get('emotion_frustrated')),
                "e_con": _safe_int(row.get('emotion_confused')),
                "e_anx": _safe_int(row.get('emotion_anxious')),
                "e_imp": _safe_int(row.get('emotion_impatient')),
                "e_sat": _safe_int(row.get('emotion_satisfied')),
                "e_hlp": _safe_int(row.get('emotion_helpless')),
                "e_res": _safe_int(row.get('emotion_resigned')),
                "e_rel": _safe_int(row.get('emotion_relieved')),
                "esc":   _safe_int(row.get('escalation_request')),
                "rep":   _safe_int(row.get('repeat_contact')),
                "res":   _safe_int(row.get('resolution_signal')),
                "urg":   _safe_int(row.get('urgency_signal')),
                "wc":    _safe_int(row.get('cust_word_count')),
                "qc":    _safe_int(row.get('cust_question_count')),
                "tr":    _safe_float(row.get('cust_talk_ratio')),
                "intr":  _safe_int(row.get('cust_interruption')),
                "prof":  _safe_int(row.get('cust_profanity')),
                "ces":   _safe_int(row.get('ces_proxy')),
            })
            upserted += 1

    print(f"[enrich] Done. Upserted {upserted} rows.")


if __name__ == "__main__":
    enrich()
