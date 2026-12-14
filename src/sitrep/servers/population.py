"""MCP server for county population and location (Census 2023 estimates and Gazetteer)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from .. import sources
from ._common import tool_errors

server = MCPServer(
    log_level="CRITICAL",
    name="census-exposure",
    instructions="County population (Census Vintage 2023 estimates) and county internal points "
                 "(2023 Gazetteer). Use locate_county to turn a county name into coordinates.",
)


@server.tool()
@tool_errors
def locate_county(state: str, county: str) -> dict:
    """Population and coordinates for one county, for example state=HI county=Maui."""
    return sources.county(state, county)


@server.tool()
@tool_errors
def population_within(lat: float, lon: float, radius_km: float) -> dict:
    """Counties whose internal point is within radius_km of a point, and their total population.

    This is a county-level approximation of exposure, not a count of people inside the circle.
    """
    out = sources.counties_within(lat, lon, radius_km)
    out["counties"] = out["counties"][:20]
    return out


if __name__ == "__main__":
    server.run()
