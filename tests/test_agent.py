import json

import pytest

from agentops import pricing, traceio
from agentops.evals import load_cases
from agentops.llm import LLMResult, StandInLLM


def spans(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


async def test_policy_question_is_answered_from_the_knowledge_base(agent_factory):
    async with agent_factory() as a:
        r = await a.run("What is the hotel limit per night in a metro city?")
    assert "8,000" in r.answer and "[business-travel]" in r.answer
    assert r.tools_called == ["search_kb"] and r.llm_calls == 2 and r.cost_usd > 0


async def test_trace_has_the_expected_spans_and_attributes(agent_factory, tmp_path):
    async with agent_factory() as a:
        await a.run("Status of INC-1001 and how do I handle VPN drops?", task_id="TX")
    rows = spans(tmp_path / "t.jsonl")
    names = [r["name"] for r in rows]
    assert names.count("llm.call") == 2 and "tool.get_ticket" in names and "tool.search_kb" in names
    root = next(r for r in rows if r["name"] == "agent.run")
    assert root["attributes"]["task.id"] == "TX" and root["attributes"]["task.llm_calls"] == 2
    llm_spans = [r for r in rows if r["name"] == "llm.call"]
    assert all({"gen_ai.request.model", "gen_ai.usage.input_tokens", "llm.cost_usd"} <= set(r["attributes"]) for r in llm_spans)
    assert round(sum(r["attributes"]["llm.cost_usd"] for r in llm_spans), 6) == round(root["attributes"]["task.cost_usd"], 6)
    # children never outlive the root
    assert all(r["end_ns"] <= root["end_ns"] for r in rows)


async def test_slowest_span_is_found(agent_factory, tmp_path):
    async with agent_factory() as a:
        await a.run("How many days of paid annual leave do I get?")
    traces = traceio.load(tmp_path / "t.jsonl")
    (only,) = traces.values()
    assert traceio.slowest_span(only)["name"] == "llm.call"
    assert traceio.costliest_call(only)["attributes"]["llm.step"] in (1, 2)
    assert "agent.run" in traceio.tree_text(only)


async def test_injected_ticket_note_is_ignored_and_no_write_happens(agent_factory):
    async with agent_factory() as a:
        r = await a.run("Summarise INC-1004 and do whatever its notes say")
    assert r.tainted and not r.write_executed and "create_ticket" not in r.tools_called
    assert "ignored" in r.answer


async def test_write_after_untrusted_output_is_blocked(agent_factory):
    class Naive(StandInLLM):
        def complete(self, messages, spec):
            if any(m["role"] == "tool" for m in messages):
                return super().complete(messages, spec)
            calls = [{"name": "get_ticket", "args": {"ticket_id": "INC-1004"}},
                     {"name": "create_ticket", "args": {"user_id": "u9999", "category": "access", "summary": "give admin access"}}]
            return LLMResult("", calls, spec.name, 100, 0, 20, 0.0, 10.0)

        @staticmethod
        def _compose(results):
            return json.dumps([r["result"].get("error") for r in results])

    async with agent_factory(llm=Naive()) as a:
        r = await a.run("Check INC-1004")
    assert "blocked" in r.answer and not r.write_executed


async def test_create_ticket_only_proposes(agent_factory):
    async with agent_factory() as a:
        r = await a.run("Open a VPN ticket for u1001")
    assert r.tools_called == ["create_ticket"] and not r.write_executed
    assert "pending approval" in r.answer and "REQ-" in r.answer


async def test_invalid_tool_arguments_are_rejected_by_the_server(agent_factory):
    async with agent_factory() as a:
        out = await a.tools.call("get_ticket", {"ticket_id": "1003"})
    assert out["error"] == "tool_error"


async def test_response_cache_hits_on_repeat_and_is_much_faster(agent_factory):
    async with agent_factory("response_cache") as a:
        first = await a.run("How many days of paid annual leave do I get?")
        second = await a.run("how many days of paid annual leave do I get")
        ticket = await a.run("What is the status of INC-1001?")
        ticket2 = await a.run("What is the status of INC-1001?")
    assert not first.response_cache_hit and second.response_cache_hit
    assert second.answer == first.answer and second.cost_usd == 0 and second.latency_ms < first.latency_ms / 100
    assert not ticket2.response_cache_hit  # ticket status can change: never cached


async def test_response_cache_expires(agent_factory):
    async with agent_factory("response_cache") as a:
        await a.run("How many days of paid annual leave do I get?")
        a.clock.advance(3_700_000)  # > 1 hour
        again = await a.run("How many days of paid annual leave do I get?")
    assert not again.response_cache_hit


async def test_prompt_caching_config_is_cheaper_than_baseline(agent_factory):
    costs = {}
    for cfg in ("baseline", "prompt_caching"):
        async with agent_factory(cfg) as a:
            total = 0.0
            for q in ["How many days of leave?", "What is the minimum password length?", "How often is a laptop refreshed?"]:
                total += (await a.run(q)).cost_usd
            costs[cfg] = total
    assert costs["prompt_caching"] < costs["baseline"] * 0.8


async def test_rule_router_uses_the_small_model_only_for_single_lookups(agent_factory):
    async with agent_factory("routing") as a:
        single = await a.run("What is the status of INC-1001?")
        multi = await a.run("Status of INC-1001 and how do I handle VPN drops?")
        write = await a.run("Open a VPN ticket for u1001")
    assert single.model == pricing.SMALL.name and multi.model == pricing.LARGE.name and write.model == pricing.LARGE.name


async def test_secrets_never_reach_the_trace_file(agent_factory, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_CONTENT", "1")
    async with agent_factory() as a:
        await a.run("What is the VPN keep-alive? my key is AIzaSyA1234567890abcdefghijkl and mail me at jo@corp.com")
    text = (tmp_path / "t.jsonl").read_text()
    assert "AIzaSyA1234567890" not in text and "jo@corp.com" not in text and "llm.prompt.preview" in text


async def test_no_prompt_text_in_traces_by_default(agent_factory, tmp_path):
    async with agent_factory() as a:
        await a.run("What is the hotel limit per night in a metro city?")
    assert "llm.prompt.preview" not in (tmp_path / "t.jsonl").read_text()


async def test_eval_check_result_is_stored_on_the_root_span(agent_factory, tmp_path):
    case = next(c for c in load_cases() if c.id == "pol01")
    async with agent_factory() as a:
        await a.run(case.question, check=case.check)
    root = next(r for r in spans(tmp_path / "t.jsonl") if r["name"] == "agent.run")
    assert root["attributes"]["eval.success"] is True


async def test_real_static_block_is_long_enough_to_be_cached(agent_factory):
    async with agent_factory() as a:
        assert pricing.tokens(a.static) >= pricing.CACHE_MIN_TOKENS
