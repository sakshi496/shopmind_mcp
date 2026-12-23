"""
backend/agent/mcp_tools.py  --  ShopMind AI

How the chatbot reaches its tools: through the MCP server, using LangChain's
MCPAdapter. Every tool call is a real MCP request.

By default the server runs inside the API process (nothing extra to start). Set
MCP_SERVER_URL to use a server you started with `mcp_server/server.py --http`.
"""

import asyncio
import threading
import warnings
from collections.abc import Coroutine
from typing import Any

from fastmcp import Client
from langchain_core.tools import BaseTool
from langchain_core._api import LangChainBetaWarning

with warnings.catch_warnings():
    warnings.simplefilter("ignore", LangChainBetaWarning)      # langchain.mcp is still marked beta
    from langchain.mcp import as_langchain_tool

from backend.agent.tools import WRITE_TOOLS, ChatContext
from backend.config import get_settings
from backend.schemas.product import ProductOut
from mcp_server.server import ADMIN_KEY, GUEST_KEY, TURN_KEY, server

# MCP is asynchronous and the rest of the app is not: one background event loop runs all MCP calls.
_loop = asyncio.new_event_loop()
threading.Thread(target=_loop.run_forever, name="mcp-loop", daemon=True).start()


def _wait(coroutine: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run_coroutine_threadsafe(coroutine, _loop).result()


class _TurnClient(Client):
    """An MCP client for ONE chat turn: sends the guest id, collects cards and changes."""

    def __init__(self, target: Any, ctx: ChatContext):
        super().__init__(target, timeout=60)
        self.turn = ctx

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None, **kwargs: Any) -> Any:
        kwargs["meta"] = {GUEST_KEY: self.turn.guest_id, ADMIN_KEY: self.turn.is_admin}
        result = await super().call_tool(name, arguments, **kwargs)
        collected = (result.meta or {}).get(TURN_KEY, {})
        self.turn.tools_used += collected.get("tools", [])
        self.turn.changes += collected.get("changes", [])
        self.turn.proposals += collected.get("proposals", [])
        for data in collected.get("products", []):
            product = ProductOut.model_validate(data)
            self.turn.products.setdefault(product.id, product)
        return result


def _callable_from_sync(tool: BaseTool) -> BaseTool:
    coroutine = tool.coroutine
    tool.func = lambda **arguments: _wait(coroutine(**arguments))
    return tool


def load_tools(ctx: ChatContext) -> list[BaseTool]:
    """Ask the MCP server for its tools and return them as LangChain tools."""
    client = _TurnClient(get_settings().mcp_server_url or server, ctx)

    async def discover() -> list[BaseTool]:
        async with client:
            return [await as_langchain_tool(tool, client) for tool in await client.list_tools()
                    if ctx.is_admin or tool.name not in WRITE_TOOLS]

    return [_callable_from_sync(tool) for tool in _wait(discover())]
