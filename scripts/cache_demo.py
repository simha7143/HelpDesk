"""Activity: call the model twice with the same static prompt and compare cached tokens, cost and latency.
Left: header FIRST (cache miss both times).  Right: static block FIRST (second call hits the cache)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import asyncio  # noqa: E402

from agentops import pricing  # noqa: E402
from agentops.llm import StandInLLM  # noqa: E402
from agentops.mcp_client import McpTools  # noqa: E402
from agentops.prompts import build_messages, header, static_block  # noqa: E402


async def main():
    async with McpTools() as t:
        static = static_block(t.schemas_json)
    print(f"static block = {pricing.tokens(static)} tokens; cache needs >= {pricing.CACHE_MIN_TOKENS} identical leading tokens (blocks of {pricing.CACHE_BLOCK})\n")
    print(f"{'layout':<16}{'call':<6}{'input':>7}{'cached':>8}{'cost $':>11}{'latency ms':>12}")
    for order in ("dynamic_first", "static_first"):
        llm = StandInLLM()
        for n, q in enumerate(["How many days of paid annual leave do I get?", "What is the minimum password length?"], 1):
            m = build_messages(order, static, header(f"R{n}", f"t+{n * 60}s", "u1001"), q)
            r = llm.complete(m, pricing.LARGE)
            print(f"{order:<16}{n:<6}{r.input_tokens:>7}{r.cached_tokens:>8}{r.cost_usd:>11.6f}{r.latency_ms:>12.0f}")


asyncio.run(main())
