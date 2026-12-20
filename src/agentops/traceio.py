"""Read the JSONL traces and answer the usual questions: tree, slowest span, most expensive call."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path


def load(path: str | Path) -> dict[str, list[dict]]:
    traces: dict[str, list[dict]] = defaultdict(list)
    for line in Path(path).read_text().splitlines():
        s = json.loads(line)
        traces[s["trace_id"]].append(s)
    for spans in traces.values():
        spans.sort(key=lambda s: (s["start_ns"], -s["end_ns"]))
    return dict(traces)


def root(spans: list[dict]) -> dict:
    return next(s for s in spans if s["parent_id"] is None)


def slowest_span(spans: list[dict]) -> dict:
    """Slowest non-root span (the root always contains everything)."""
    return max((s for s in spans if s["parent_id"] is not None), key=lambda s: s["duration_ms"])


def costliest_call(spans: list[dict]) -> dict | None:
    calls = [s for s in spans if s["name"] == "llm.call"]
    return max(calls, key=lambda s: s["attributes"].get("llm.cost_usd", 0), default=None)


def tree_text(spans: list[dict]) -> str:
    kids = defaultdict(list)
    for s in spans:
        kids[s["parent_id"]].append(s)
    lines: list[str] = []

    def label(s: dict) -> str:
        a = s["attributes"]
        extra = ""
        if s["name"] == "llm.call":
            extra = (f"  model={a['gen_ai.request.model']} in={a['gen_ai.usage.input_tokens']} cached={a['llm.usage.cached_input_tokens']} "
                     f"out={a['gen_ai.usage.output_tokens']} cost=${a['llm.cost_usd']:.6f}")
        elif s["name"].startswith("tool."):
            extra = f"  write={a.get('tool.write')} result_bytes={a.get('tool.result_bytes')}"
        elif s["name"] == "router":
            extra = f"  -> {a['router.model']} ({a['router.reason']})"
        elif s["name"] == "agent.run":
            extra = f"  cost=${a['task.cost_usd']:.6f} tokens_in={a['task.input_tokens']} success={a.get('eval.success')}"
        return f"{s['name']}  {s['duration_ms']:.1f} ms{extra}"

    def walk(parent, depth):
        for s in kids.get(parent, []):
            lines.append("  " * depth + ("└─ " if depth else "") + label(s))
            walk(s["span_id"], depth + 1)

    walk(None, 0)
    return "\n".join(lines)


def span_time_breakdown(traces: dict[str, list[dict]]) -> dict[str, float]:
    """Total ms spent per span kind (llm.call, tool.*, guardrail.*, ...), excluding agent.run."""
    out: dict[str, float] = defaultdict(float)
    for spans in traces.values():
        for s in spans:
            if s["parent_id"] is not None:
                out[s["name"].split(".")[0] if s["name"].startswith(("tool.", "guardrail.")) else s["name"]] += s["duration_ms"]
    return dict(out)
