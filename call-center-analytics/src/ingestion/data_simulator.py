"""
data_simulator.py
Generates synthetic call center records that mirror the schema of
call_center_labelled_2500.csv. Useful for augmenting training data
or testing the pipeline without real PII.
"""

import random
import uuid
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ── Constants ────────────────────────────────────────────────────────────────
SKILL_QUEUES = [
    "CAT.PLD.SKL.PHN.US.En.PWRst",
    "Heritage.SKL.PHN.US.EN",
    "Careforth.SKL.PHN.US.EN",
    "Hanover.SKL.PHN.US.EN",
    "RCCL.SKL.PHN.US.EN.Leveraged",
    "DE.SKL.PHN.EN",
    "AEIConsultants.SKL.PHN.US.EN",
    "MSC.SKL.PHN.US.EN.Password",
    "TMG.SKL.PHN.EN",
    "Tandigm.SKL.PHN.EN",
]

TEAM_NAMES = ["Shared Services", "Dedicated - MSC", "Dedicated - RCCL", "Leveraged"]

QUALITY_LABELS = ["GOOD", "PARTIAL", "BAD"]
LABEL_WEIGHTS  = [0.28, 0.46, 0.26]

AGENT_GREETINGS = [
    "Thank you for calling the Service Desk. This is {name}. How can I assist you today?",
    "Good morning, thank you for contacting support. My name is {name}. How may I help you?",
    "Hello, you've reached the help desk. This is {name}. I'd be happy to assist you today.",
    "Thank you for calling. You've reached the support team, my name is {name}. How can I help?",
]

AGENT_CLOSINGS = [
    "Is there anything else I can help you with today? Great, thank you so much for calling. I hope you have a wonderful day. Take care. Bye-bye.",
    "Perfect, I'm glad we were able to resolve that for you. Is there anything else I can assist you with? Thank you for contacting us. Have a great day. Goodbye.",
    "Wonderful, I'm happy that's all sorted out. Thank you for your patience today. Please don't hesitate to call back if you need anything else. Take care now. Bye.",
]

ISSUE_TEMPLATES = [
    "I need to reset my password.",
    "I'm locked out of my account.",
    "I can't access the VPN from home.",
    "I need help setting up two-factor authentication.",
    "My Citrix session keeps disconnecting.",
    "I'm having trouble with my MFA setup.",
]


def _random_ts(start: datetime, end: datetime) -> datetime:
    delta = end - start
    return start + timedelta(seconds=random.randint(0, int(delta.total_seconds())))


def _build_conversation(label: str) -> tuple[str, str]:
    """Return (agent_text, customer_text) based on quality label."""
    agent_name = random.choice(["Alex", "Emily", "Olive", "Chris", "Ava", "Ema"])
    greeting   = random.choice(AGENT_GREETINGS).format(name=agent_name)
    closing    = random.choice(AGENT_CLOSINGS)
    issue      = random.choice(ISSUE_TEMPLATES)

    if label == "GOOD":
        agent = (
            f"{greeting} "
            "Can I please have your first and last name and a callback number in case we get disconnected? "
            "Thank you. And for security purposes, can I please verify your date of birth and employee ID? "
            "Perfect, thank you for verifying that. "
            f"I understand you need help with that. Let me pull up your account right now. "
            "I can see your account here. Let me go ahead and take care of that for you. "
            "I've gone ahead and processed that request. You should receive a confirmation shortly. "
            f"{closing}"
        )
    elif label == "PARTIAL":
        agent = (
            f"{greeting} "
            "Can I get your name please? Thank you. "
            "How can I help you today? "
            "Let me look into that for you. I'm checking your account now. "
            "I've found the issue. Let me work on resolving that. "
            "I've made the necessary changes. Is there anything else I can help you with? "
            f"{closing}"
        )
    else:  # BAD
        agent = "How can I help? Okay. Let me check. Alright. Done. Anything else?"

    customer = f"Hi, my name is [name]. {issue} My callback number is [phone_number]. Thank you."
    return agent, customer


def generate_records(n: int = 500, seed: int = 42) -> pd.DataFrame:
    """
    Generate `n` synthetic call records.

    Parameters
    ----------
    n    : number of records to generate
    seed : random seed for reproducibility

    Returns
    -------
    pd.DataFrame with the same schema as call_center_labelled_2500.csv
    """
    random.seed(seed)
    np.random.seed(seed)

    start_dt = datetime(2025, 6, 1, tzinfo=timezone.utc)
    end_dt   = datetime(2025, 7, 1, tzinfo=timezone.utc)

    records = []
    for _ in range(n):
        label       = random.choices(QUALITY_LABELS, weights=LABEL_WEIGHTS)[0]
        skill       = random.choice(SKILL_QUEUES)
        team        = random.choice(TEAM_NAMES)
        contact_ts  = _random_ts(start_dt, end_dt)
        total_dur   = round(np.random.uniform(313, 2305), 3)
        agent_sec   = round(total_dur * np.random.uniform(0.88, 0.98), 3)
        hold_sec    = round(agent_sec * np.random.uniform(0, 0.15), 3)
        acw_sec     = round(np.random.uniform(2, 30), 3)
        queue_sec   = round(np.random.uniform(4, 60), 3)
        agent_text, cust_text = _build_conversation(label)

        c1 = label in ("GOOD", "PARTIAL") and random.random() > 0.3
        c2 = label in ("GOOD", "PARTIAL") and random.random() > 0.4
        c3 = label == "GOOD"

        if label == "GOOD":
            score = 100.0
        elif label == "PARTIAL":
            score = round(random.uniform(33.33, 66.66), 2)
        else:
            score = 0.0

        records.append({
            "contactId":               int(str(abs(hash(uuid.uuid4())))[:12]),
            "agent_conversation":      agent_text,
            "customer_conversation":   cust_text,
            "quality_label":           label,
            "c1_greeting_pass":        c1,
            "c2_authentication_pass":  c2,
            "c3_offer_assistance_pass": c3,
            "quality_score":           score,
            "abandoned":               False,
            "abandonSeconds":          0.0,
            "ACWSeconds":              acw_sec,
            "agentId":                 random.randint(20000000, 40000000),
            "agentSeconds":            agent_sec,
            "businessUnitId":          4604109,
            "holdCount":               1 if hold_sec > 0 else 0,
            "holdSeconds":             hold_sec,
            "inQueueSeconds":          queue_sec,
            "contactStart":            contact_ts.isoformat(),
            "skillName":               skill,
            "teamName":                team,
            "totalDurationSeconds":    total_dur,
            "state":                   "EndContact",
            "full_conversation":       agent_text + " " + cust_text,
        })

    return pd.DataFrame(records)


if __name__ == "__main__":
    out_path = Path(__file__).parents[2] / "data" / "synthetic" / "synthetic_calls.csv"
    df = generate_records(n=500)
    df.to_csv(out_path, index=False)
    print(f"Generated {len(df)} synthetic records → {out_path}")
