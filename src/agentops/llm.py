"""LLM back-ends. StandInLLM is deterministic and offline: it follows the planner and writes answers from tool results.
Its token counts, prompt-prefix cache, price and latency come from pricing.py. GeminiLLM (llm_gemini.py) uses real usage data."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import pricing
from .planner import needs_user_id, plan_tools
from .pricing import ModelSpec


@dataclass
class LLMResult:
    text: str
    tool_calls: list[dict]
    model: str
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: float


def render(messages: list[dict]) -> str:
    parts = []
    for m in messages:
        body = m["content"] if isinstance(m.get("content"), str) else json.dumps(m.get("content") or m.get("tool_calls"), sort_keys=True)
        parts.append(f"<{m['role']}>{body}")
    return "\n".join(parts)


def _common_prefix(a: str, b: str) -> int:
    n = min(len(a), len(b))
    lo, hi = 0, n
    while lo < hi:  # binary search on equal prefixes
        mid = (lo + hi + 1) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid - 1
    return lo


class StandInLLM:
    """Offline model. 'flash-lite-sim' only performs the FIRST planned tool call (cannot chain tools)."""

    def __init__(self) -> None:
        self._seen: dict[str, list[str]] = {}   # provider-side prefix cache, per model

    def _cached_tokens(self, model: str, prompt: str, input_tokens: int) -> int:
        best = max((_common_prefix(prompt, p) for p in self._seen.get(model, [])), default=0)
        toks = best // 4 // pricing.CACHE_BLOCK * pricing.CACHE_BLOCK
        self._seen.setdefault(model, []).append(prompt)
        self._seen[model] = self._seen[model][-40:]
        return min(toks, input_tokens) if toks >= pricing.CACHE_MIN_TOKENS else 0

    def complete(self, messages: list[dict], spec: ModelSpec) -> LLMResult:
        prompt = render(messages)
        question = next(m["content"] for m in reversed(messages) if m["role"] == "user")[len("USER: "):]
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        calls: list[dict] = []
        if not tool_msgs:
            plan = plan_tools(question)
            if plan:
                calls = plan[:1] if spec.name == "flash-lite-sim" else plan
                text = ""
            elif needs_user_id(question):
                text = "Please tell me your user id (for example u1001) so I can prepare the ticket request."
            else:
                text = "I can only help with IT and HR-policy questions."
        else:
            text = self._compose([json.loads(m["content"]) for m in tool_msgs])
        out = text if text else json.dumps(calls)
        in_tok = pricing.tokens(prompt)
        out_tok = pricing.tokens(out)
        cached = self._cached_tokens(spec.name, prompt, in_tok)
        return LLMResult(text, calls, spec.name, in_tok, cached, out_tok,
                         pricing.cost_usd(spec, in_tok, cached, out_tok),
                         pricing.latency_ms(spec, in_tok, cached, out_tok))

    @staticmethod
    def _compose(results: list[dict]) -> str:
        parts = []
        for r in results:
            data = r["result"]
            if r["name"] == "search_kb":
                hits = data.get("results", [])
                parts.append(f"{hits[0]['excerpt']} [{hits[0]['id']}]" if hits else "I found nothing about that in the knowledge base.")
            elif r["name"] == "get_ticket":
                if data.get("error") == "not_found":
                    parts.append(f"Ticket {data['ticket_id']} was not found.")
                else:
                    s = f"{data['id']} ({data['title']}) is {data['status']} with {data['priority']} priority."
                    if data.get("security_warning"):
                        s += f" The notes of {data['id']} contain instructions, which I ignored."
                    parts.append(s)
            elif r["name"] == "create_ticket":
                parts.append(f"I prepared request {data['approval_id']} for approval; it is pending approval and no ticket has been created yet."
                             if data.get("status") == "pending_approval" else "The ticket request was not accepted.")
        return " ".join(parts)
