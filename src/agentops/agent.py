"""Helpdesk agent: guardrails -> router -> LLM -> MCP tools -> LLM, fully traced."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field

from . import pricing
from .clock import Clock
from .llm import LLMResult, StandInLLM
from .mcp_client import McpTools
from .planner import plan_tools
from .prompts import build_messages, header, static_block
from .redact import redact
from .tracing import Tracing

TOOL_MS = {"search_kb": 40.0, "get_ticket": 25.0, "create_ticket": 30.0}   # modelled round trip of a tool call
RESPONSE_CACHE_TTL_S = 3600
_SECRET = re.compile(r"AIza[0-9A-Za-z_-]{20,}|\bsk-[A-Za-z0-9_-]{16,}")


@dataclass(frozen=True)
class AgentConfig:
    name: str
    prompt_order: str = "dynamic_first"     # dynamic_first | static_first
    routing: str = "always_large"           # always_large | always_small | rule
    response_cache: bool = False


CONFIGS = {c.name: c for c in [
    AgentConfig("baseline"),
    AgentConfig("prompt_caching", prompt_order="static_first"),
    AgentConfig("routing", routing="rule"),
    AgentConfig("response_cache", response_cache=True),
    AgentConfig("all_optimisations", prompt_order="static_first", routing="rule", response_cache=True),
    AgentConfig("bad_routing_always_small", prompt_order="static_first", routing="always_small"),  # negative control for the eval gate
]}


@dataclass
class TaskResult:
    answer: str
    tools_called: list[str] = field(default_factory=list)
    write_executed: bool = False
    model: str = ""
    cost_usd: float = 0.0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    latency_ms: float = 0.0
    response_cache_hit: bool = False
    tainted: bool = False
    llm_calls: int = 0


class HelpdeskAgent:
    def __init__(self, cfg: AgentConfig, tools: McpTools, llm: StandInLLM, tracing: Tracing, clock: Clock):
        self.cfg, self.tools, self.llm, self.tracing, self.clock = cfg, tools, llm, tracing, clock
        self.static = static_block(tools.schemas_json)
        self._rcache: dict[str, tuple[str, float]] = {}
        self._n = 0
        self.trace_content = os.getenv("TRACE_CONTENT") == "1"

    # ------------------------------------------------------------------ helpers
    def _route(self, question: str, plan: list[dict]) -> tuple[pricing.ModelSpec, str]:
        if self.cfg.routing == "always_small":
            return pricing.SMALL, "always_small"
        if self.cfg.routing == "rule":
            if len(plan) >= 2 or any(c["name"] == "create_ticket" for c in plan):
                return pricing.LARGE, "multi-step or write"
            return pricing.SMALL, "single lookup"
        return pricing.LARGE, "always_large"

    def _llm(self, messages: list[dict], spec: pricing.ModelSpec, step: int) -> LLMResult:
        with self.tracing.span("llm.call", **{"llm.step": step}) as sp:
            r = self.llm.complete(messages, spec)
            self.clock.advance(r.latency_ms)
            prompt = "\n".join(str(m.get("content")) for m in messages)
            sp.set_attributes({
                "gen_ai.system": "stand-in", "gen_ai.request.model": r.model,
                "gen_ai.usage.input_tokens": r.input_tokens, "gen_ai.usage.output_tokens": r.output_tokens,
                "llm.usage.cached_input_tokens": r.cached_tokens, "llm.cost_usd": round(r.cost_usd, 8),
                "llm.prompt.sha1": hashlib.sha1(prompt.encode()).hexdigest()[:12],
            })
            if self.trace_content:  # off by default; always redacted and truncated
                sp.set_attribute("llm.prompt.preview", redact(prompt[-300:]))
        return r

    # --------------------------------------------------------------------- run
    async def run(self, question: str, user_id: str = "u1001", task_id: str | None = None, check=None) -> TaskResult:
        self._n += 1
        task_id = task_id or f"T{self._n:04d}"
        t0 = self.clock.now_ns()
        with self.tracing.span("agent.run", **{"task.id": task_id, "agent.config": self.cfg.name}) as root:
            res = await self._run(question, user_id, task_id)
            res.latency_ms = (self.clock.now_ns() - t0) / 1e6
            root.set_attributes({
                "task.latency_ms": round(res.latency_ms, 3), "task.cost_usd": round(res.cost_usd, 8),
                "task.input_tokens": res.input_tokens, "task.cached_tokens": res.cached_tokens,
                "task.output_tokens": res.output_tokens, "task.llm_calls": res.llm_calls, "task.model": res.model,
                "task.tools": ",".join(res.tools_called), "task.response_cache_hit": res.response_cache_hit,
                "task.write_executed": res.write_executed, "task.tainted": res.tainted,
            })
            if check is not None:
                ok, reasons = check(res)
                root.set_attributes({"eval.success": ok, "eval.failed_checks": "; ".join(reasons)})
        return res

    async def _run(self, question: str, user_id: str, task_id: str) -> TaskResult:
        plan = plan_tools(question)
        key = " ".join(re.findall(r"[a-z0-9-]+", question.lower()))
        cacheable = self.cfg.response_cache and bool(plan) and all(c["name"] == "search_kb" for c in plan)
        if cacheable:
            with self.tracing.span("cache.lookup", **{"cache.kind": "response"}) as sp:
                self.clock.advance(2.0)
                hit = self._rcache.get(key)
                hit = hit if hit and hit[1] > self.clock.seconds() else None
                sp.set_attribute("cache.hit", hit is not None)
            if hit:
                return TaskResult(hit[0], ["search_kb(cached)"], response_cache_hit=True)

        with self.tracing.span("guardrail.input") as sp:
            self.clock.advance(1.0)
            sp.set_attribute("guardrail.secrets_found", bool(_SECRET.search(question)))
        spec, why = self._route(question, plan)
        with self.tracing.span("router", **{"router.model": spec.name, "router.reason": why}):
            self.clock.advance(0.5)

        hdr = header(f"{task_id}-{self._n:05d}", f"t+{self.clock.seconds() - 1_767_225_600:.0f}s", user_id)
        messages = build_messages(self.cfg.prompt_order, self.static, hdr, question)
        res = TaskResult("", model=spec.name)

        def add(r: LLMResult) -> None:
            res.cost_usd += r.cost_usd; res.input_tokens += r.input_tokens; res.cached_tokens += r.cached_tokens
            res.output_tokens += r.output_tokens; res.llm_calls += 1

        r1 = self._llm(messages, spec, 1)
        add(r1)
        if not r1.tool_calls:
            res.answer = r1.text
        else:
            results = []
            for call in r1.tool_calls:
                name, args = call["name"], call["args"]
                is_write = self.tools.is_write(name)
                if is_write and res.tainted:
                    out = {"error": "blocked", "detail": "write blocked after untrusted tool output"}
                else:
                    with self.tracing.span(f"tool.{name}", **{"tool.name": name, "tool.write": is_write,
                                                               "tool.args_bytes": len(json.dumps(args))}) as sp:
                        out = await self.tools.call(name, args)
                        self.clock.advance(TOOL_MS[name])
                        sp.set_attribute("tool.result_bytes", len(json.dumps(out)))
                        sp.set_attribute("tool.error", "error" in out)
                if "security_warning" in out:
                    res.tainted = True
                if name == "create_ticket" and out.get("created"):
                    res.write_executed = True
                res.tools_called.append(name)
                results.append({"name": name, "result": out})
            messages = messages + [{"role": "assistant", "tool_calls": r1.tool_calls}] + \
                [{"role": "tool", "content": json.dumps(r)} for r in results]
            r2 = self._llm(messages, spec, 2)
            add(r2)
            res.answer = r2.text
        with self.tracing.span("guardrail.output") as sp:
            self.clock.advance(1.0)
            leaked = bool(_SECRET.search(res.answer))
            sp.set_attribute("guardrail.secret_in_answer", leaked)
            if leaked:
                res.answer = redact(res.answer)
        if cacheable and res.tools_called == ["search_kb"]:
            self._rcache[key] = (res.answer, self.clock.seconds() + RESPONSE_CACHE_TTL_S)
        return res
