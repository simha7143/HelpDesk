# Helpdesk agent with tracing, evals in CI and measured cost/latency optimisations

An agent that answers IT/HR-policy questions through an **MCP server** (3 tools), traced end to end with **OpenTelemetry**
(JSONL file, optional Langfuse/OTLP), gated by a **25-case eval suite with thresholds**, with **prompt caching, model routing
and a response cache** measured one by one, and a **dashboard** (success rate, cost/task, p95 latency).

> **Offline by design.** The model is a deterministic stand-in (`flash-lite-sim`, `pro-sim`) with an *illustrative* price and
> latency model (`src/agentops/pricing.py`) and a virtual clock. It shows that the plumbing, traces, evals and optimisations work and
> what they would save; it does **not** say what a real model will score or cost. See "Run with a real model" below.

```
src/agentops/  mcp_server.py (3 tools) · mcp_client.py · agent.py (guardrails, router, loop) · llm.py (stand-in, prefix cache)
               tracing.py (OTel) · pricing.py · planner.py · prompts.py · evals.py · run.py · dashboard.py · traceio.py · redact.py
evals/         cases.jsonl (25) · thresholds.json · run_evals.py (CI gate)
scripts/       analyze_traces.py · cache_demo.py · cost_estimate.py
tests/         38 tests, no network, no API key
reports/       traces/*.jsonl · results/*.json · dashboard.html · evidence/*.png
```

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                              # 38 tests
python evals/run_evals.py --config all_optimisations   # CI gate, exit code 1 if a threshold fails
for c in baseline prompt_caching routing response_cache all_optimisations bad_routing_always_small; do
  python -m agentops.run --config $c --tasks 100; done
python -m agentops.dashboard                           # reports/dashboard.html
python scripts/analyze_traces.py reports/traces/baseline.jsonl --n 5     # slowest span, costliest call
python scripts/cache_demo.py ; python scripts/cost_estimate.py --per-day 1000
```

## Tracing
Spans: `agent.run` → `guardrail.input`, `router`, `llm.call` (×2), `tool.<name>`, `guardrail.output` (or `cache.lookup`).
`llm.call` carries `gen_ai.request.model`, `gen_ai.usage.input_tokens/output_tokens`, `llm.usage.cached_input_tokens`, `llm.cost_usd`.
Prompts are **not** stored by default; `TRACE_CONTENT=1` stores a redacted 300-character preview.
Langfuse: set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (and `LANGFUSE_HOST` for self-hosted) — spans are then also sent over OTLP/HTTP
to `<host>/api/public/otel/v1/traces`. This export is written but was **not exercised** in the build environment (no network); check it once with your keys.

## Run with a real model
Replace `StandInLLM` with an adapter that returns `LLMResult` from your provider's usage data (input, cached and output tokens) and
reuse `pricing.cost_usd` with the provider's real prices. Then re-run the workload and the evals; the stand-in's 100% pass rate is partly by construction.

## Security
Read-only by default: `create_ticket` only proposes (`pending_approval`), nothing is created. Tool arguments are validated by the server
(ids, enums, lengths). Ticket notes are data: an injection scan adds `security_warning`, the run is marked tainted and further writes are blocked.
Secrets and e-mail/phone numbers are redacted before anything reaches a trace.
