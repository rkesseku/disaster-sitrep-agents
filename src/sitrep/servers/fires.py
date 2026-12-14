"""MCP server for wildfire incidents from the NIFC WFIGS service."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .. import sources
from ._common import tool_errors

server = MCPServer(
    log_level="CRITICAL",
    name="wildfire-incidents",
    instructions="US wildfire incidents (NIFC WFIGS incident locations). Acres are the latest "
                 "reported size, not the size at the time asked about.",
)


@server.tool()
@tool_errors
def fires_discovered(state: str, start: str, end: str, min_acres: float = 0.0) -> dict:
    """Wildfire incidents discovered in a state between two UTC times, largest first.

    Args:
        state: two-letter state code, for example CA.
        start: UTC start, for example 2023-08-07T00:00Z.
        end: UTC end.
        min_acres: drop incidents smaller than this latest reported size.
    """
    rows = sources.fires(state, start, end, min_acres)
    return {"state": state.upper(), "start": start, "end": end, "min_acres": min_acres,
            "count": len(rows), "fires": rows[:25], "truncated": len(rows) > 25}


if __name__ == "__main__":
    server.run()
