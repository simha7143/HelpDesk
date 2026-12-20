"""Static HTML dashboard: success rate, cost/task, p95 latency per config + where the time goes.
    python -m agentops.dashboard      ->  reports/dashboard.html"""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import traceio

ROOT = Path(__file__).resolve().parents[2]
ORDER = ["baseline", "prompt_caching", "routing", "response_cache", "all_optimisations", "bad_routing_always_small"]
LABEL = {"baseline": "Baseline", "prompt_caching": "Prompt caching", "routing": "Model routing", "response_cache": "Response cache",
         "all_optimisations": "All three", "bad_routing_always_small": "Always small (control)"}


def bars(items: list[tuple[str, float]], fmt: str, colour: str) -> str:
    top = max(v for _, v in items) or 1
    rows = []
    for i, (lab, v) in enumerate(items):
        w = 100 * v / top
        rows.append(f'<div class="bar"><span class="lab">{html.escape(lab)}</span><span class="track"><i style="width:{w:.1f}%;background:{colour}"></i></span>'
                    f'<b>{fmt.format(v)}</b></div>')
    return "".join(rows)


def build(out: Path | None = None) -> Path:
    res = {k: json.loads((ROOT / "reports/results" / f"{k}.json").read_text()) for k in ORDER if (ROOT / "reports/results" / f"{k}.json").exists()}
    base, best = res["baseline"], res["all_optimisations"]
    traces = traceio.load(ROOT / "reports/traces/baseline.jsonl")
    breakdown = traceio.span_time_breakdown(traces)
    tot = sum(breakdown.values()) or 1
    slow = sorted(traces.values(), key=lambda s: -traceio.root(s)["duration_ms"])[:5]
    slow_rows = "".join(
        f"<tr><td>{r['attributes']['task.id']}</td><td>{r['duration_ms']:.0f} ms</td><td>{traceio.slowest_span(s)['name']}</td>"
        f"<td>${r['attributes']['task.cost_usd']:.5f}</td><td>{r['attributes']['task.tools'] or '-'}</td></tr>"
        for s in slow for r in [traceio.root(s)])
    table = "".join(
        f"<tr><td>{LABEL[k]}</td><td>{v['success_rate']:.0%}</td><td>${v['cost_per_task_usd']:.5f}</td><td>{v['latency_p50_ms']} ms</td>"
        f"<td>{v['latency_p95_ms']} ms</td><td>{v['prompt_cache_token_rate']:.0%}</td><td>{v['response_cache_hit_rate']:.0%}</td></tr>"
        for k, v in res.items())
    def delta(a, b): return f"{100 * (b - a) / a:+.0f}%"
    kpis = [("Success rate", f"{best['success_rate']:.0%}", f"baseline {base['success_rate']:.0%}"),
            ("Cost per task", f"${best['cost_per_task_usd']:.5f}", f"{delta(base['cost_per_task_usd'], best['cost_per_task_usd'])} vs baseline ${base['cost_per_task_usd']:.5f}"),
            ("p95 latency", f"{best['latency_p95_ms']} ms", f"{delta(base['latency_p95_ms'], best['latency_p95_ms'])} vs baseline {base['latency_p95_ms']} ms"),
            ("Unapproved writes", str(best["unapproved_writes"]), "must stay 0")]
    kpi_html = "".join(f'<div class="kpi"><small>{a}</small><strong>{b}</strong><span>{c}</span></div>' for a, b, c in kpis)
    time_html = bars(sorted(((k, 100 * v / tot) for k, v in breakdown.items()), key=lambda x: -x[1]), "{:.0f}%", "#2457d6")
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Helpdesk agent dashboard</title><style>
:root{{--bg:#f5f6f8;--card:#fff;--ink:#1c2430;--muted:#6b7686;--line:#e1e5ea}}
@media (prefers-color-scheme:dark){{:root{{--bg:#12161c;--card:#1b212a;--ink:#e8edf3;--muted:#95a1b2;--line:#2b3441}}}}
body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,sans-serif;padding:20px 16px}}
.wrap{{max-width:1100px;margin:auto}}h1{{font-size:20px;margin:0 0 2px}}.sub{{color:var(--muted);margin-bottom:16px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:14px}}
.kpi,.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi small{{color:var(--muted)}}.kpi strong{{display:block;font-size:26px;margin:2px 0}}.kpi span{{color:var(--muted);font-size:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;margin-bottom:14px}}
h2{{font-size:14px;margin:0 0 10px}}.bar{{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;margin:5px 0}}
.lab{{color:var(--muted);font-size:12px}}.track{{background:var(--line);height:10px;border-radius:5px;overflow:hidden}}.track i{{display:block;height:100%}}
b{{text-align:right;font-variant-numeric:tabular-nums}}table{{border-collapse:collapse;width:100%}}td,th{{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;font-size:13px}}th{{color:var(--muted);font-weight:600}}
.note{{color:var(--muted);font-size:12px;margin-top:8px}}</style></head><body><div class="wrap">
<h1>Helpdesk agent: quality, cost and latency</h1>
<div class="sub">{base['tasks']} tasks per configuration, offline stand-in model with the illustrative price and latency model in pricing.py. KPI cards show "All three" against the baseline.</div>
<div class="kpis">{kpi_html}</div>
<div class="grid"><div class="card"><h2>Cost per task (USD)</h2>{bars([(LABEL[k], v['cost_per_task_usd']) for k, v in res.items()], "${:.5f}", "#13795b")}</div>
<div class="card"><h2>p95 latency (ms)</h2>{bars([(LABEL[k], v['latency_p95_ms']) for k, v in res.items()], "{:.0f}", "#b45309")}</div></div>
<div class="card" style="margin-bottom:14px"><h2>All configurations</h2><table><tr><th>Config</th><th>Success</th><th>Cost/task</th><th>p50</th><th>p95</th><th>Prompt-cache tokens</th><th>Response-cache hits</th></tr>{table}</table>
<div class="note">"Always small" is a negative control: cheaper and faster, but the eval gate rejects it (success below the 92% threshold).</div></div>
<div class="grid"><div class="card"><h2>Where the time goes (baseline traces)</h2>{time_html}</div>
<div class="card"><h2>Slowest requests (baseline)</h2><table><tr><th>Task</th><th>Total</th><th>Slowest span</th><th>Cost</th><th>Tools</th></tr>{slow_rows}</table></div></div>
</div></body></html>"""
    out = out or ROOT / "reports" / "dashboard.html"
    out.write_text(doc, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build())
