"""Turn expected data errors into MCP tool errors the calling agent can read and act on."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError


def tool_errors(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except (ValueError, KeyError, RuntimeError, httpx.HTTPError) as e:
            raise ToolError(str(e)) from e

    return wrapper
