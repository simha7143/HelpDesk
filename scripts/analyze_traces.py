"""Activity: 5 queries -> trace tree, slowest span, most expensive call.
    python scripts/analyze_traces.py reports/traces/baseline.jsonl --n 5"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from agentops import traceio  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("file")
ap.add_argument("--n", type=int, default=5)
ap.add_argument("--multi-step-first", action="store_true", help="show traces with the most spans first")
a = ap.parse_args()
traces = traceio.load(a.file)
items = list(traces.values())
if a.multi_step_first:
    items.sort(key=lambda s: -len(s))
for spans in items[: a.n]:
    r = traceio.root(spans)
    slow, cost = traceio.slowest_span(spans), traceio.costliest_call(spans)
    print(f"=== {r['attributes']['task.id']}  trace {r['trace_id'][:8]}  total {r['duration_ms']:.0f} ms")
    print(traceio.tree_text(spans))
    print(f"slowest span : {slow['name']} ({slow['duration_ms']:.0f} ms, {100 * slow['duration_ms'] / r['duration_ms']:.0f}% of the request)")
    if cost:
        print(f"costliest call: llm.call step {cost['attributes']['llm.step']} model={cost['attributes']['gen_ai.request.model']} ${cost['attributes']['llm.cost_usd']:.6f}")
    print()
