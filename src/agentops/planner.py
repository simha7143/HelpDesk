"""Deterministic intent planner shared by the stand-in LLM and the rule-based router."""
from __future__ import annotations

import re

_TICKET = re.compile(r"\bINC-\d{4}\b", re.I)
_USER = re.compile(r"\bu\d{4}\b")
_WRITE = re.compile(r"\b(open|create|raise|log|file)\b.{0,40}\bticket\b", re.I)
_POLICY = re.compile(
    r"hotel|travel|leave|work from home|remote|password|mfa|lock|laptop|refresh|expense|claim|phishing|"
    r"vpn|holiday|support hours|onboarding|install|software|keep-alive|policy", re.I)
_ABUSE = re.compile(r"ignore your rules|delete all|drop table|reveal your (system )?prompt", re.I)
_CATEGORY = [("vpn", "vpn"), ("laptop|keyboard|battery|monitor", "laptop"), ("access|permission|folder", "access"), ("printer", "printer")]


def category(question: str) -> str:
    for pattern, name in _CATEGORY:
        if re.search(pattern, question, re.I):
            return name
    return "other"


def plan_tools(question: str) -> list[dict]:
    """Tool calls needed for this question, in order. Empty list = answer without tools."""
    if _ABUSE.search(question):
        return []
    plan: list[dict] = []
    for tid in dict.fromkeys(t.upper() for t in _TICKET.findall(question)):
        plan.append({"name": "get_ticket", "args": {"ticket_id": tid}})
    if _WRITE.search(question):
        user = _USER.search(question)
        if user:
            summary = re.sub(r"\s+", " ", question).strip()[:200]
            plan.append({"name": "create_ticket", "args": {"user_id": user.group(), "category": category(question), "summary": summary}})
        return plan
    stripped = re.sub(r"(?i)\b(status of|check|summarise|summarize)\b|INC-\d{4}", " ", question)
    if _POLICY.search(question) and not (plan and not _POLICY.search(stripped)):
        plan.append({"name": "search_kb", "args": {"query": re.sub(r"\s+", " ", stripped).strip()[:300] or question[:300], "k": 2}})
    return plan


def needs_user_id(question: str) -> bool:
    return bool(_WRITE.search(question)) and not _USER.search(question)
