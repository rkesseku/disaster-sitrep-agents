"""MCP servers, one per data domain. Each runs over stdio with ``python -m``."""

from .alerts import server as alerts_server
from .fires import server as fires_server
from .population import server as population_server
from .quakes import server as quakes_server

SERVERS = {
    "alerts": alerts_server,
    "fires": fires_server,
    "quakes": quakes_server,
    "population": population_server,
}

__all__ = ["SERVERS"]
