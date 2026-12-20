from contextlib import asynccontextmanager

import pytest

from agentops.agent import CONFIGS, HelpdeskAgent
from agentops.clock import Clock
from agentops.llm import StandInLLM
from agentops.mcp_client import McpTools
from agentops.tracing import Tracing


@asynccontextmanager
async def make_agent(config="baseline", tmp=None, llm=None):
    clock = Clock()
    tracing = Tracing(clock, (tmp / "t.jsonl") if tmp else None, otlp=False)
    async with McpTools() as tools:
        agent = HelpdeskAgent(CONFIGS[config], tools, llm or StandInLLM(), tracing, clock)
        agent.clock, agent.tracing_ = clock, tracing
        try:
            yield agent
        finally:
            tracing.close()


@pytest.fixture
def agent_factory(tmp_path):
    def factory(config="baseline", llm=None):
        return make_agent(config, tmp_path, llm)
    return factory
