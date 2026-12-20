from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def _read_only(tool) -> bool:
    """Works with mcp 1.x (readOnlyHint) and 2.x (read_only_hint)."""
    a = tool.annotations
    return bool(a and (getattr(a, "read_only_hint", None) or getattr(a, "readOnlyHint", None)))


class McpTools:
    """Starts the helpdesk MCP server as a subprocess and calls its tools. Use inside one `async with`."""

    async def __aenter__(self) -> "McpTools":
        env = dict(os.environ)  # the SDK passes only a few variables unless env is given
        src = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
        params = StdioServerParameters(command=sys.executable, args=["-m", "agentops.mcp_server"], env=env)
        self._cm = stdio_client(params)
        read, write = await self._cm.__aenter__()
        self._session = ClientSession(read, write)
        await self._session.__aenter__()
        try:
            await asyncio.wait_for(self._session.initialize(), timeout=15)
            tools = (await self._session.list_tools()).tools
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        self.tools = {t.name: t for t in tools}
        self.schemas_json = json.dumps(
            [{"name": t.name, "description": t.description, "inputSchema": getattr(t, "input_schema", None) or getattr(t, "inputSchema", None),
              "readOnly": _read_only(t)} for t in sorted(tools, key=lambda t: t.name)],
            sort_keys=True)
        return self

    async def __aexit__(self, *exc) -> None:
        await self._session.__aexit__(*exc)
        await self._cm.__aexit__(*exc)

    def is_write(self, name: str) -> bool:
        t = self.tools[name]
        return not _read_only(t)  # no hint = treated as a write

    async def call(self, name: str, args: dict) -> dict:
        res = await asyncio.wait_for(self._session.call_tool(name, args), timeout=15)
        if getattr(res, 'is_error', getattr(res, 'isError', False)):
            return {"error": "tool_error", "detail": " ".join(getattr(c, "text", "") for c in res.content)[:200]}
        sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
        if sc:
            return sc.get("result", sc) if isinstance(sc, dict) else sc
        return json.loads(res.content[0].text)
