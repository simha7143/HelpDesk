"""Illustrative price + latency model (per 1M tokens, USD). NOT a quote: check your provider's current price sheet.

The stand-in LLM uses these numbers; a real provider call uses its own usage data and the same cost() function.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    in_price: float        # USD / 1M uncached input tokens
    cached_price: float    # USD / 1M cached input tokens
    out_price: float       # USD / 1M output tokens
    base_ms: float         # time to first token with an empty prompt
    prefill_ms_per_tok: float
    cached_prefill_ms_per_tok: float
    decode_ms_per_tok: float


SMALL = ModelSpec("flash-lite-sim", 0.10, 0.025, 0.40, 250, 0.20, 0.03, 4.0)
LARGE = ModelSpec("pro-sim", 1.25, 0.3125, 10.00, 600, 0.25, 0.04, 12.0)
MODELS = {m.name: m for m in (SMALL, LARGE)}

CACHE_MIN_TOKENS = 1024      # shortest prefix that can be cached
CACHE_BLOCK = 128            # cached in blocks of this many tokens


def tokens(text: str) -> int:
    """Approximate token count: characters / 4 (same rule as the Day 15 context budget)."""
    return max(1, -(-len(text) // 4))


def cost_usd(spec: ModelSpec, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    fresh = input_tokens - cached_tokens
    return (fresh * spec.in_price + cached_tokens * spec.cached_price + output_tokens * spec.out_price) / 1e6


def latency_ms(spec: ModelSpec, input_tokens: int, cached_tokens: int, output_tokens: int) -> float:
    fresh = input_tokens - cached_tokens
    return (spec.base_ms + fresh * spec.prefill_ms_per_tok + cached_tokens * spec.cached_prefill_ms_per_tok
            + output_tokens * spec.decode_ms_per_tok)
