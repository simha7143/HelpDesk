"""Activity: monthly cost at N queries/day, then with two techniques (numbers come from reports/results/*.json).
    python scripts/cost_estimate.py --per-day 1000"""
import argparse
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1] / "reports" / "results"
ap = argparse.ArgumentParser()
ap.add_argument("--per-day", type=int, default=1000)
a = ap.parse_args()
rows = [("baseline", "Baseline (large model, dynamic header first)"), ("prompt_caching", "+ prompt caching (static prefix first)"),
        ("routing", "+ model routing instead"), ("all_optimisations", "caching + routing + response cache")]
print(f"{'Scenario':<48}{'USD/task':>11} {'USD/month':>11} {'saving':>8}")
base = None
for key, label in rows:
    d = json.loads((R / f"{key}.json").read_text())
    month = d["cost_per_task_usd"] * a.per_day * 30
    base = base or month
    print(f"{label:<48}{d['cost_per_task_usd']:>11.5f} {month:>11.2f} {100 * (1 - month / base):>7.0f}%")
