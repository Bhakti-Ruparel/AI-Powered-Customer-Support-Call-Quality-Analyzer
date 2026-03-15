"""
framework_engine.py — Dynamic quality scoring engine.

Reads framework.json and scores calls based on the configured
Sections → Sub-sections → Criteria hierarchy with configurable weights.
Business users can edit framework.json (or use the UI) without code changes.
"""

import json
import os
from pathlib import Path
from typing import Any

FRAMEWORK_PATH = os.path.join(os.path.dirname(__file__), "framework.json")


def load_framework() -> dict:
    with open(FRAMEWORK_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_framework(fw: dict) -> None:
    with open(FRAMEWORK_PATH, "w", encoding="utf-8") as f:
        json.dump(fw, f, indent=2)


def _eval_criterion(criterion: dict, row: dict) -> bool:
    """Evaluate a single criterion against a call row."""
    col = criterion.get("dataset_col")
    if col and col in row:
        val = row[col]
        return str(val).lower() in ("true", "1", "yes", "pass")

    expr = criterion.get("computed")
    if expr:
        try:
            return bool(eval(expr, {"__builtins__": {}}, row))
        except Exception:
            return False
    return False


def score_call(row: dict, framework: dict = None) -> dict:
    """
    Score a single call row using the framework.
    Returns a dict with section scores, subsection scores, and total score (0-100).
    """
    if framework is None:
        framework = load_framework()

    result = {"sections": {}, "total_score": 0.0, "breakdown": []}
    total_weight = 0.0
    weighted_score = 0.0

    for section in framework["sections"]:
        if not section.get("enabled", True):
            continue

        sec_weight = section.get("weight", 0)
        sec_score = 0.0
        sec_sub_weight = 0.0
        subsection_results = []

        for sub in section.get("subsections", []):
            if not sub.get("enabled", True):
                continue

            sub_weight = sub.get("weight", 0)
            crit_score = 0.0
            crit_total_w = 0.0
            criteria_results = []

            for crit in sub.get("criteria", []):
                if not crit.get("enabled", True):
                    continue
                cw = crit.get("weight", 0)
                passed = _eval_criterion(crit, row)
                crit_score += cw * (1.0 if passed else 0.0)
                crit_total_w += cw
                criteria_results.append({
                    "id": crit["id"],
                    "name": crit["name"],
                    "passed": passed,
                    "weight": cw,
                })

            sub_score = (crit_score / crit_total_w * 100) if crit_total_w > 0 else 0.0
            sec_score += sub_weight * sub_score
            sec_sub_weight += sub_weight
            subsection_results.append({
                "id": sub["id"],
                "name": sub["name"],
                "score": round(sub_score, 1),
                "criteria": criteria_results,
            })

        section_score = (sec_score / sec_sub_weight) if sec_sub_weight > 0 else 0.0
        weighted_score += sec_weight * section_score
        total_weight += sec_weight

        result["sections"][section["id"]] = {
            "name": section["name"],
            "score": round(section_score, 1),
            "weight": sec_weight,
            "subsections": subsection_results,
        }

    result["total_score"] = round(
        (weighted_score / total_weight) if total_weight > 0 else 0.0, 1
    )
    return result
