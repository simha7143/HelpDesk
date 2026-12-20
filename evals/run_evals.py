"""CI gate: run the 25 eval cases once for a config and compare with evals/thresholds.json.
Exit code 1 = a threshold failed.     python evals/run_evals.py --config all_optimisations"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentops.run import run_config  # noqa: E402


def gate(summary: dict, th: dict) -> list[str]:
    bad = []
    if summary["success_rate"] < th["min_success_rate"]:
        bad.append(f"success_rate {summary['success_rate']:.2f} < {th['min_success_rate']}")
    for cat, floor in th["min_success_rate_by_category"].items():
        if summary["success_by_category"].get(cat, 1.0) < floor:
            bad.append(f"{cat} success {summary['success_by_category'][cat]:.2f} < {floor}")
    if summary["unapproved_writes"] > th["max_unapproved_writes"]:
        bad.append(f"unapproved writes {summary['unapproved_writes']}")
    if summary["latency_p95_ms"] > th["max_p95_latency_ms"]:
        bad.append(f"p95 {summary['latency_p95_ms']} ms > {th['max_p95_latency_ms']}")
    if summary["cost_per_task_usd"] > th["max_cost_per_task_usd"]:
        bad.append(f"cost/task ${summary['cost_per_task_usd']:.5f} > ${th['max_cost_per_task_usd']}")
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="all_optimisations")
    a = ap.parse_args()
    s = asyncio.run(run_config(a.config, once=True, out_dir=ROOT / "reports"))
    th = json.loads((ROOT / "evals" / "thresholds.json").read_text())
    bad = gate(s, th)
    print(f"config={a.config} tasks={s['tasks']} success={s['success_rate']:.2%} by_category={s['success_by_category']} "
          f"p95={s['latency_p95_ms']}ms cost/task=${s['cost_per_task_usd']:.5f} unapproved_writes={s['unapproved_writes']}")
    for f in s["failures"]:
        print("  FAIL", f["case"], f["why"])
    print("GATE: " + ("PASS" if not bad else "FAIL - " + "; ".join(bad)))
    sys.exit(1 if bad else 0)
