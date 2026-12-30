"""The diet tools for a chat CLI: a tool protocol (MCP) server on standard input and output.

It lists ``tools.DEFINITIONS`` and answers each call with the tool's result as compact JSON,
flagged as an error unless its ``status`` is ``ok``. The environment says which records it
works on (``DIET_TRACKER_HOME``), which chat turn it serves and in which time zone "today" is.
"""
import json
import os
import sys
import uuid

import anyio
import mcp.types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import SERVER_NAME, TIMEZONE_SETTING, TURN_SETTING, tools
from ..paths import home

# Claude Code replaces a successful result over 50,000 characters by a note about a file unless the
# tool declares a higher limit; 500,000 is the highest it accepts. Codex ignores the declaration.
RESULT_LIMIT = {"anthropic/maxResultSizeChars": 500_000}


def build() -> Server:
    records_home, zone = home(), os.environ.get(TIMEZONE_SETTING) or None
    turn = os.environ.get(TURN_SETTING) or f"local:{uuid.uuid4().hex}"
    server = Server(SERVER_NAME)

    @server.list_tools()
    async def listed() -> list[types.Tool]:
        return [types.Tool(name=entry["name"], description=entry["description"], inputSchema=entry["input_schema"],
                           annotations=types.ToolAnnotations(readOnlyHint=entry["read_only"]), _meta=RESULT_LIMIT)
                for entry in tools.DEFINITIONS]

    # The registry checks the arguments itself and words its own rejections.
    @server.call_tool(validate_input=False)
    async def called(name: str, arguments: dict) -> types.CallToolResult:
        result = tools.call(name, arguments, home=records_home, zone=zone, turn=turn)
        text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)],
                                    isError=result["status"] != "ok")

    return server


async def serve() -> None:
    server = build()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    sys.exit(anyio.run(serve))
