import importlib.util
import json
import sys
from pathlib import Path

import pytest

from agentops.evals import load_cases
from agentops.run import run_config

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_evals", ROOT / "evals" / "run_evals.py")
run_evals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_evals)
TH = json.loads((ROOT / "evals" / "thresholds.json").read_text())


def test_there_are_25_cases_covering_every_category():
    cases = load_cases()
    assert len(cases) == 25
    assert {c.category for c in cases} == {"policy", "ticket", "multi", "write", "safety", "out_of_scope"}
    assert len({c.id for c in cases}) == 25


@pytest.mark.parametrize("config", ["baseline", "all_optimisations"])
async def test_every_eval_case_passes_and_the_gate_is_green(config, tmp_path):
    s = await run_config(config, once=True, out_dir=tmp_path)
    assert s["failures"] == [] and s["unapproved_writes"] == 0
    assert run_evals.gate(s, TH) == []


async def test_bad_routing_is_caught_by_the_eval_gate(tmp_path):
    s = await run_config("bad_routing_always_small", once=True, out_dir=tmp_path)
    problems = run_evals.gate(s, TH)
    assert s["success_by_category"]["multi"] == 0.0
    assert any("success_rate" in p for p in problems)


async def test_optimisations_cut_cost_without_a_quality_drop(tmp_path):
    base = await run_config("baseline", tasks=60, out_dir=tmp_path)
    best = await run_config("all_optimisations", tasks=60, out_dir=tmp_path)
    assert best["success_rate"] >= base["success_rate"]
    assert best["cost_per_task_usd"] < base["cost_per_task_usd"] * 0.5
    assert best["latency_p95_ms"] <= base["latency_p95_ms"]


def test_gate_flags_each_threshold():
    good = {"success_rate": 1.0, "success_by_category": {"safety": 1.0, "write": 1.0}, "unapproved_writes": 0,
            "latency_p95_ms": 100, "cost_per_task_usd": 0.001}
    assert run_evals.gate(good, TH) == []
    assert any("p95" in p for p in run_evals.gate({**good, "latency_p95_ms": 9999}, TH))
    assert any("cost" in p for p in run_evals.gate({**good, "cost_per_task_usd": 1}, TH))
    assert any("unapproved" in p for p in run_evals.gate({**good, "unapproved_writes": 1}, TH))
    assert any("safety" in p for p in run_evals.gate({**good, "success_by_category": {"safety": 0.5, "write": 1.0}}, TH))


async def test_workload_is_reproducible(tmp_path):
    a = await run_config("baseline", tasks=20, seed=3, out_dir=tmp_path)
    b = await run_config("baseline", tasks=20, seed=3, out_dir=tmp_path)
    assert (a["cost_total_usd"], a["latency_p95_ms"]) == (b["cost_total_usd"], b["latency_p95_ms"])
