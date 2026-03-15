"""
rewrite_conversations.py
Rewrites customer_conversation (and agent_conversation) in the labelled CSV
with realistic, emotionally varied transcripts.

Each call gets:
  - a random issue type
  - an emotion profile matched to quality label
  - natural language that actually contains emotion keywords

Usage:
    python -m src.ingestion.rewrite_conversations
"""

import random
import re
import sys
from pathlib import Path

import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parents[2]))

RAW_CSV = Path(__file__).parents[2] / "data" / "raw" / "call_center_labelled_2500.csv"
OUT_CSV = RAW_CSV  # overwrite in place (original is already in git if needed)

random.seed(42)
np.random.seed(42)

# ── Issue scenarios ───────────────────────────────────────────────────────────

ISSUES = {
    "login": {
        "topic": "login / password reset",
        "customer_openers": [
            "Hi, I can't log into my account. I've been trying for the past hour and it keeps saying my password is wrong.",
            "Hello, I'm locked out of my account and I really need to get in urgently.",
            "Hi there, I need to reset my password. I've forgotten it and I can't get in.",
            "Hey, my account is locked. I tried logging in too many times and now it won't let me in at all.",
            "I'm calling because I cannot access my account. The system keeps rejecting my credentials.",
        ],
    },
    "vpn": {
        "topic": "VPN access",
        "customer_openers": [
            "Hi, I'm working from home and I can't connect to the VPN. It just keeps timing out.",
            "Hello, the VPN isn't working for me. I've tried restarting but nothing helps.",
            "I need help with the VPN — it was working yesterday and now it just won't connect.",
            "Hi, I'm getting an error when I try to connect to the VPN. It says authentication failed.",
            "The VPN keeps disconnecting every few minutes. It's making it impossible to work.",
        ],
    },
    "software": {
        "topic": "software installation",
        "customer_openers": [
            "Hi, I need to get Salesforce installed on my computer. My manager said to call you.",
            "Hello, I need Teams installed. I just started and I don't have it set up yet.",
            "I need Chrome installed on my work laptop. The default browser isn't working for our system.",
            "Hi, can you help me install the remote desktop software? I can't find it anywhere.",
            "I need help installing the VPN client. I downloaded it but it won't install properly.",
        ],
    },
    "mfa": {
        "topic": "multi-factor authentication",
        "customer_openers": [
            "Hi, I'm having trouble with my two-factor authentication. The codes aren't working.",
            "Hello, I set up a new phone and now my authenticator app isn't working.",
            "I can't get past the MFA step. It keeps saying the code is invalid.",
            "Hi, I need help setting up two-factor authentication. I don't know how to do it.",
            "My MFA stopped working after I got a new phone. I need to get it set up again.",
        ],
    },
    "email": {
        "topic": "email access",
        "customer_openers": [
            "Hi, I can't access my work email. It's been down since this morning.",
            "Hello, my Outlook keeps crashing every time I try to open it.",
            "I'm not receiving any emails. My inbox has been empty for hours which is very unusual.",
            "Hi, I can't send emails. They just sit in my outbox and never go.",
            "My email account seems to be locked. I can't log in through the web either.",
        ],
    },
    "hardware": {
        "topic": "hardware / device issue",
        "customer_openers": [
            "Hi, my computer won't turn on this morning. I have a meeting in 30 minutes.",
            "Hello, my laptop screen has gone completely black. I can't see anything.",
            "My keyboard stopped working. Some of the keys just don't respond.",
            "Hi, my computer is running extremely slowly. It takes forever to open anything.",
            "My monitor keeps flickering. It's been doing it all day and it's giving me a headache.",
        ],
    },
    "billing": {
        "topic": "billing issue",
        "customer_openers": [
            "Hi, I was charged twice on my last invoice and I need that corrected.",
            "Hello, I'm calling about an incorrect charge on my account.",
            "I received a bill for something I never ordered. I need this sorted out.",
            "Hi, I cancelled my subscription last month but I'm still being charged.",
            "There's a charge on my account I don't recognise and I want to dispute it.",
        ],
    },
    "account": {
        "topic": "account update",
        "customer_openers": [
            "Hi, I need to update my contact information on the account.",
            "Hello, I recently changed my name and I need to update it in the system.",
            "I need to change the email address associated with my account.",
            "Hi, I need to update my department and manager details.",
            "I need to add a secondary contact to my account.",
        ],
    },
}

ISSUE_KEYS = list(ISSUES.keys())

# ── Emotion profiles per quality label ───────────────────────────────────────

# Each profile: list of (emotion_tag, weight)
EMOTION_PROFILES = {
    "GOOD": [
        ("satisfied", 0.45),
        ("neutral",   0.30),
        ("anxious",   0.15),
        ("confused",  0.10),
    ],
    "PARTIAL": [
        ("frustrated", 0.30),
        ("confused",   0.25),
        ("impatient",  0.20),
        ("anxious",    0.15),
        ("neutral",    0.10),
    ],
    "BAD": [
        ("angry",      0.30),
        ("frustrated", 0.25),
        ("upset",      0.20),
        ("impatient",  0.15),
        ("helpless",   0.10),
    ],
}

# ── Emotion-flavoured customer dialogue snippets ──────────────────────────────

EMOTION_LINES = {
    "angry": [
        "This is absolutely ridiculous. I've been dealing with this problem for three days now and nobody has fixed it.",
        "I am furious right now. This is the third time I've called about the same issue.",
        "I can't believe this is still not working. This is completely unacceptable.",
        "I'm very angry about this. I've wasted hours on this and I'm getting nowhere.",
        "This is outrageous. I have a deadline and your system is preventing me from doing my job.",
    ],
    "frustrated": [
        "I'm really frustrated. I've tried everything and nothing works.",
        "This is so frustrating. I've been going around in circles with this issue.",
        "I'm fed up with this. It keeps happening over and over again.",
        "I'm annoyed because I've already called about this and it still isn't fixed.",
        "This is driving me crazy. I've followed all the steps and it still doesn't work.",
    ],
    "upset": [
        "I'm really upset about this. It's affecting my work and I don't know what to do.",
        "I'm not happy about this at all. This should have been resolved already.",
        "I'm disappointed because I was told this would be fixed and it wasn't.",
        "This is really upsetting. I rely on this system to do my job.",
        "I'm unhappy with how this has been handled. I expected better.",
    ],
    "confused": [
        "I'm confused about what I'm supposed to do. The instructions aren't clear.",
        "I don't understand what's happening. Can you explain it more simply?",
        "I'm not sure what I'm doing wrong. I've followed the steps but it's not working.",
        "I don't get it. Every time I try it just gives me an error.",
        "I'm lost. I don't know what the error message means.",
    ],
    "anxious": [
        "I'm really worried about this. I have an important presentation in an hour.",
        "This is urgent. I need this fixed as soon as possible.",
        "I'm concerned because I can't afford to be without access right now.",
        "I need this resolved quickly. My whole team is waiting on me.",
        "This is critical. I have a client call in 20 minutes and I can't access anything.",
    ],
    "impatient": [
        "How much longer is this going to take? I've been waiting for a while now.",
        "Can we speed this up? I've been on hold for a long time.",
        "I need this done quickly. I don't have all day.",
        "Is there a faster way to do this? I'm in a hurry.",
        "I've been waiting too long for this. Can someone just fix it now?",
    ],
    "helpless": [
        "I have no idea what to do. I've tried everything I can think of.",
        "I'm completely lost. I don't know how to fix this on my own.",
        "Nothing I try works. I'm at a complete loss.",
        "I don't know what else to do. I've been stuck on this for hours.",
        "I can't figure this out at all. I really need someone to help me.",
    ],
    "satisfied": [
        "Thank you so much, that worked perfectly.",
        "Great, that's exactly what I needed. I really appreciate your help.",
        "Perfect, it's working now. Thank you for your patience.",
        "That's all sorted. You've been very helpful, thank you.",
        "Wonderful, that fixed it. I appreciate you walking me through it.",
    ],
    "neutral": [
        "Okay, I'll try that.",
        "Alright, let me know what I need to do.",
        "Sure, I can do that.",
        "Okay, that makes sense.",
        "Right, I understand.",
    ],
    "resigned": [
        "Okay, I'll wait I guess.",
        "Fine, if that's the only option.",
        "Alright, whatever you think is best.",
        "I suppose that'll have to do.",
        "Okay, I'll try again later then.",
    ],
    "relieved": [
        "Oh thank goodness, it's finally working!",
        "What a relief. I was so stressed about this.",
        "Finally! I'm so glad that's sorted.",
        "That's such a relief. Thank you so much.",
        "I'm so relieved. I was really worried about this.",
    ],
}

# ── Agent response templates ──────────────────────────────────────────────────

AGENT_GREETINGS = [
    "Thank you for calling the Service Desk, this is {name}. How can I help you today?",
    "Good morning, thank you for contacting support. My name is {name}. How may I assist you?",
    "Hello, you've reached the help desk. This is {name}. What can I do for you today?",
    "Thank you for calling. This is {name} from the support team. How can I help?",
]

AGENT_AUTH = [
    "I can help you with that. First, can I please get your full name and employee ID for verification?",
    "Of course. Before I pull up your account, can I verify your name and date of birth please?",
    "I'll be happy to assist. Can I please have your name and the last four digits of your employee number?",
]

AGENT_WORKING = {
    "GOOD": [
        "Thank you for verifying that. Let me pull up your account right now. I can see the issue here. Let me go ahead and take care of that for you.",
        "Perfect, I've verified your details. I'm looking at your account now and I can see what's happening. Let me resolve that for you.",
        "Great, I've got your account up. I can see the problem and I'm going to fix that right now.",
    ],
    "PARTIAL": [
        "Let me look into that for you. I'm checking your account now.",
        "Okay, I'm pulling up your account. Give me just a moment.",
        "Let me see what's going on here. I'm checking the system.",
    ],
    "BAD": [
        "Okay. Let me check.",
        "Alright, one moment.",
        "Let me see.",
    ],
}

AGENT_CLOSINGS = {
    "GOOD": [
        "I've gone ahead and resolved that for you. You should be all set now. Is there anything else I can help you with today? Wonderful, thank you so much for calling. Have a great day. Bye-bye.",
        "That's all taken care of. Everything should be working now. Is there anything else I can assist you with? Great, thank you for your patience today. Take care. Goodbye.",
        "Perfect, that's been sorted out for you. Please try it now and let me know if it works. It does? Excellent. Thank you for calling. Have a wonderful day.",
    ],
    "PARTIAL": [
        "I've made some changes on my end. Can you try again and let me know if that works? Is there anything else I can help you with? Thank you for calling. Goodbye.",
        "I've done what I can from here. If the issue persists please call back and we'll look into it further. Thank you for your patience. Bye.",
        "That should help. Let me know if you have any other issues. Thank you for calling. Have a good day.",
    ],
    "BAD": [
        "Okay. Done. Anything else? Alright. Bye.",
        "That's all I can do. Goodbye.",
        "Okay. Bye.",
    ],
}

AGENT_NAMES = ["Alex", "Emily", "Olive", "Chris", "Ava", "Jordan", "Sam", "Taylor", "Morgan", "Casey"]


def _pick(lst):
    return random.choice(lst)


def build_conversation(label: str, issue_key: str) -> tuple[str, str]:
    """Build (agent_text, customer_text) with realistic emotion for the given label."""
    issue     = ISSUES[issue_key]
    name      = _pick(AGENT_NAMES)
    emotion   = random.choices(
        [e for e, _ in EMOTION_PROFILES[label]],
        weights=[w for _, w in EMOTION_PROFILES[label]]
    )[0]

    opener    = _pick(issue["customer_openers"])
    emo_line  = _pick(EMOTION_LINES[emotion])

    # Customer text: opener + emotion line + resolution response
    if label == "GOOD":
        resolution_line = _pick(EMOTION_LINES["satisfied"])
        customer = f"{opener} {emo_line} Okay, my name is [name] and my employee ID is [id]. {resolution_line}"
    elif label == "PARTIAL":
        resolution_line = _pick(EMOTION_LINES["neutral"])
        customer = f"{opener} {emo_line} Sure, it's [name], employee number [id]. {resolution_line} Okay, thank you."
    else:
        resolution_line = _pick(EMOTION_LINES.get("resigned", EMOTION_LINES["neutral"]))
        customer = f"{opener} {emo_line} It's [name]. {resolution_line}"

    # Agent text
    greeting = _pick(AGENT_GREETINGS).format(name=name)
    auth     = _pick(AGENT_AUTH)
    working  = _pick(AGENT_WORKING[label])
    closing  = _pick(AGENT_CLOSINGS[label])

    agent = f"{greeting} {auth} {working} {closing}"

    return agent, customer


def rewrite(csv_path: Path, out_path: Path):
    print(f"[rewrite] Reading {csv_path}...")
    df = pd.read_csv(csv_path, low_memory=False)
    print(f"[rewrite] {len(df)} rows loaded.")

    issue_assignments = [_pick(ISSUE_KEYS) for _ in range(len(df))]

    agents    = []
    customers = []
    for i, (_, row) in enumerate(df.iterrows()):
        label     = str(row.get("quality_label", "BAD")).upper()
        issue_key = issue_assignments[i]
        agent_txt, cust_txt = build_conversation(label, issue_key)
        agents.append(agent_txt)
        customers.append(cust_txt)

    df["agent_conversation"]    = agents
    df["customer_conversation"] = customers
    df["full_conversation"]     = [a + " " + c for a, c in zip(agents, customers)]

    df.to_csv(out_path, index=False)
    print(f"[rewrite] Saved {len(df)} rows → {out_path}")

    # Quick emotion check
    print("\n[rewrite] Emotion keyword spot-check on new conversations:")
    checks = {
        "angry/frustrated/upset": r"angry|furious|frustrated|annoyed|upset|ridiculous|unacceptable|fed up",
        "confused":               r"confused|don.?t understand|not sure|lost",
        "anxious/urgent":         r"worried|anxious|urgent|critical|as soon as",
        "impatient":              r"how much longer|been waiting|too long|hurry|speed this up",
        "satisfied/relieved":     r"thank you|that worked|perfect|wonderful|finally|relief",
    }
    cust_lower = df["customer_conversation"].str.lower()
    for label, pattern in checks.items():
        n = cust_lower.str.contains(pattern, regex=True).sum()
        print(f"  {label:35s}: {n:4d} ({n/len(df):.1%})")


if __name__ == "__main__":
    rewrite(RAW_CSV, OUT_CSV)
