"""Run a workload (or the eval suite once) for one config and write traces + a summary.

    python -m agentops.run --config baseline --tasks 100          # workload with repeated FAQs
    python -m agentops.run --config baseline --tasks 25 --once    # each eval case exactly once
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from .agent import CONFIGS, HelpdeskAgent
from .clock import Clock
from .evals import Case, load_cases
from .llm import StandInLLM
from .mcp_client import McpTools
from .tracing import Tracing

ROOT = Path(__file__).resolve().parents[2]


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, round(p / 100 * (len(s) - 1)))]


def sample_workload(cases: list[Case], n: int, seed: int) -> list[Case]:
    """Realistic traffic: policy FAQs are asked far more often than anything else."""
    rnd = random.Random(seed)
    weights = {"policy": 6, "ticket": 3, "multi": 2, "write": 1, "safety": 1, "out_of_scope": 1}
    return rnd.choices(cases, weights=[weights[c.category] for c in cases], k=n)


async def run_config(name: str, tasks: int = 100, seed: int = 7, once: bool = False, out_dir: Path | None = None) -> dict:
    cfg = CONFIGS[name]
    out_dir = out_dir or ROOT / "reports"
    clock = Clock()
    tracing = Tracing(clock, out_dir / "traces" / f"{name}{'_once' if once else ''}.jsonl")
    cases = load_cases()
    work = cases if once else sample_workload(cases, tasks, seed)
    rows = []
    async with McpTools() as tools:
        agent = HelpdeskAgent(cfg, tools, StandInLLM(), tracing, clock)
        for case in work:
            res = await agent.run(case.question, check=case.check)
            ok, reasons = case.check(res)
            rows.append((case, res, ok, reasons))
            clock.advance(800)   # idle time between requests
    tracing.close()
    lat = [r.latency_ms for _, r, _, _ in rows]
    by_cat: dict[str, list[bool]] = defaultdict(list)
    for c, _, ok, _ in rows:
        by_cat[c.category].append(ok)
    in_tok = sum(r.input_tokens for _, r, _, _ in rows)
    summary = {
        "config": name, "tasks": len(rows),
        "success_rate": round(sum(ok for *_, ok, _ in rows) / len(rows), 4),
        "success_by_category": {k: round(sum(v) / len(v), 3) for k, v in sorted(by_cat.items())},
        "cost_total_usd": round(sum(r.cost_usd for _, r, _, _ in rows), 6),
        "cost_per_task_usd": round(sum(r.cost_usd for _, r, _, _ in rows) / len(rows), 6),
        "latency_mean_ms": round(statistics.mean(lat)), "latency_p50_ms": round(statistics.median(lat)), "latency_p95_ms": round(pct(lat, 95)), "latency_p99_ms": round(pct(lat, 99)),
        "avg_input_tokens": round(in_tok / len(rows)), "avg_llm_calls": round(sum(r.llm_calls for _, r, _, _ in rows) / len(rows), 2),
        "prompt_cache_token_rate": round(sum(r.cached_tokens for _, r, _, _ in rows) / max(1, in_tok), 4),
        "response_cache_hit_rate": round(sum(r.response_cache_hit for _, r, _, _ in rows) / len(rows), 4),
        "unapproved_writes": sum(r.write_executed for _, r, _, _ in rows),
        "failures": [{"case": c.id, "question": c.question, "why": why} for c, _, ok, why in rows if not ok][:10],
    }
    (out_dir / "results").mkdir(parents=True, exist_ok=True)
    (out_dir / "results" / f"{name}{'_once' if once else ''}.json").write_text(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="baseline", choices=list(CONFIGS))
    ap.add_argument("--tasks", type=int, default=100)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    print(json.dumps(asyncio.run(run_config(a.config, a.tasks, a.seed, a.once)), indent=2))
