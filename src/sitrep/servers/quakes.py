"""MCP server for earthquakes from the USGS ComCat catalog."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .. import sources
from ._common import tool_errors

server = MCPServer(
    log_level="CRITICAL",
    name="usgs-earthquakes",
    instructions="Earthquakes from the USGS ComCat catalog near a point. Get coordinates from "
                 "the population server's locate_county tool.",
)


@server.tool()
@tool_errors
def earthquakes_near(lat: float, lon: float, radius_km: float, start: str, end: str,
                     min_magnitude: float = 2.5) -> dict:
    """Earthquakes within radius_km of a point between two UTC times, largest first."""
    rows = sources.quakes(lat, lon, radius_km, start, end, min_magnitude)
    return {"center": [lat, lon], "radius_km": radius_km, "start": start, "end": end,
            "min_magnitude": min_magnitude, "count": len(rows), "quakes": rows[:15],
            "truncated": len(rows) > 15}


if __name__ == "__main__":
    server.run()
