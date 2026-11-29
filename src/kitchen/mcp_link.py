"""The app's side of MCP: start the kitchen server and call its tools."""

import os
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Tools the app uses itself but Claude never needs (saves tokens).
HIDDEN_FROM_CLAUDE = {"timer_check_expired"}


class KitchenLink:
    """`async with KitchenLink() as link:` starts the server; leaving stops it."""

    async def __aenter__(self) -> "KitchenLink":
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "kitchen.mcp_server"],
            env=dict(os.environ),
        )
        self._stack = AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(params))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    async def call(self, tool: str, args: dict | None = None) -> str:
        result = await self.session.call_tool(tool, args or {})
        return "\n".join(c.text for c in result.content if c.type == "text")

    async def claude_tools(self) -> list[dict]:
        """Our MCP tools in the shape Claude's API expects."""
        listed = await self.session.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": t.input_schema,
            }
            for t in listed.tools
            if t.name not in HIDDEN_FROM_CLAUDE
        ]
