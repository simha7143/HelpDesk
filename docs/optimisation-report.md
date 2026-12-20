# Optimisation report (offline stand-in model; 100 tasks per configuration, seed 7)

| Config | Success | Cost/task | p50 | p95 | Prompt-cache tokens | Response-cache hits |
|---|---|---|---|---|---|---|
| Baseline (large model, header first) | 100% | $0.00283 | 2428 ms | 2825 ms | 43% | 0% |
| Prompt caching (static prefix first) | 100% | $0.00176 (-38%) | 2249 ms | 2583 ms (-9%) | 86% | 0% |
| Model routing (rule) | 100% | $0.00057 (-80%) | 1135 ms | 2825 ms | 43% | 0% |
| Response cache | 100% | $0.00114 (-60%) | 2 ms | 2825 ms | 42% | 58% |
| All three | 100% | $0.00030 (-89%) | 2 ms | 2583 ms (-9%) | 85% | 58% |
| Always small (negative control) | 88% | $0.00011 | 916 ms | 975 ms | 87% | 0% |

* **Cost optimisation:** put the static system prompt, tool schemas and handbook first and the per-request header last, so the provider can reuse the cached prefix (38% cheaper); route single lookups to the small model (80% cheaper); both together with the response cache: 89%.
* **Latency optimisation:** the response cache cuts p50 from 2428 ms to 2 ms for repeated policy questions, but **p95 does not move**: the slowest requests are multi-step tasks on the large model, which are never cached. Only prompt caching (shorter prefill) lowers p95 (-9%). A real p95 fix needs a faster model or fewer/shorter model calls for those tasks.
* **No quality drop:** all 25 eval cases pass in every config except "always small", which fails the 4 multi-step cases (84% < 92% threshold) — the gate catches a cheap but wrong optimisation.
* **Caveat:** the stand-in follows the same planner as the router, so 100% is partly by construction. Re-run with a real model.
