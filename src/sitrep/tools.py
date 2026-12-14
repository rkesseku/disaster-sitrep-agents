"""MCP client hub: one connection per server, an audit log, retries and fault injection.

Every tool call gets an id (T1, T2, ...) that the report cites. The audit record
keeps the arguments, attempts, latency, outcome and a hash of the result, so a
reader can check any number in a report against the exact tool output it came from.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import sys
import time
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, field
from typing import Any

from mcp import Client, StdioServerParameters

from .servers import SERVERS


class TransientFault(RuntimeError):
    """A simulated upstream outage (HTTP 503 or a timeout)."""


@dataclass
class ToolRecord:
    call_id: str
    agent: str
    server: str
    tool: str
    args: dict
    ok: bool
    attempts: int
    latency_ms: int
    result: Any = None
    error: str | None = None
    result_sha: str | None = None


@dataclass
class ToolPolicy:
    max_attempts: int = 3        # 1 means no retry
    backoff_s: float = 0.0       # kept at zero in benchmark runs; faults are simulated
    fault_rate: float = 0.0      # chance that any single attempt fails transiently
    seed: int = 0


@dataclass
class ToolHub:
    policy: ToolPolicy = field(default_factory=ToolPolicy)
    transport: str = "memory"    # "memory" runs servers in-process, "stdio" spawns them
    records: list[ToolRecord] = field(default_factory=list)
    schemas: dict[str, list[dict]] = field(default_factory=dict)

    async def __aenter__(self) -> ToolHub:
        self._stack = AsyncExitStack()
        self._clients: dict[str, Client] = {}
        for name, srv in SERVERS.items():
            target: Any = srv
            if self.transport == "stdio":
                target = StdioServerParameters(command=sys.executable,
                                               args=["-m", f"sitrep.servers.{name}"],
                                               env=dict(os.environ))
            client = await self._stack.enter_async_context(Client(target))
            self._clients[name] = client
            listed = await client.list_tools()
            self.schemas[name] = [
                {"name": t.name, "description": (t.description or "").strip(),
                 "parameters": t.input_schema} for t in listed.tools]
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    def openai_tools(self, servers: list[str]) -> list[dict]:
        """Tool schemas in the OpenAI function format, prefixed by server name."""
        out = []
        for s in servers:
            for t in self.schemas[s]:
                out.append({"type": "function", "function": {
                    "name": f"{s}__{t['name']}", "description": t["description"][:900],
                    "parameters": t["parameters"]}})
        return out

    def _fault(self, server: str, tool: str, args: dict, attempt: int) -> bool:
        if self.policy.fault_rate <= 0:
            return False
        key = json.dumps([self.policy.seed, server, tool, args, attempt], sort_keys=True)
        rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))
        return rng.random() < self.policy.fault_rate

    async def call(self, server: str, tool: str, args: dict, agent: str) -> ToolRecord:
        self._next = getattr(self, "_next", 0) + 1
        call_id = f"T{self._next}"  # reserved before any await, so parallel calls never share an id
        t0, attempts, error, result = time.perf_counter(), 0, None, None
        ok = False
        while attempts < self.policy.max_attempts:
            attempts += 1
            try:
                if self._fault(server, tool, args, attempts):
                    raise TransientFault("upstream returned HTTP 503")
                res = await self._clients[server].call_tool(tool, args)
                if res.is_error:
                    text = " ".join(getattr(c, "text", "") for c in res.content)
                    error = f"tool error: {text[:300]}"
                    break  # bad arguments or no data; retrying will not help
                result = res.structured_content
                if isinstance(result, dict) and set(result) == {"result"}:
                    result = result["result"]
                if result is None:
                    result = json.loads(res.content[0].text)
                ok, error = True, None
                break
            except TransientFault as e:
                error = f"transient: {e}"
                if self.policy.backoff_s:
                    await asyncio.sleep(self.policy.backoff_s * 2 ** (attempts - 1))
        sha = None
        if ok:
            sha = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()[:12]
        rec = ToolRecord(call_id, agent, server, tool, args, ok, attempts,
                         round((time.perf_counter() - t0) * 1000), result, error, sha)
        self.records.append(rec)
        self.records.sort(key=lambda r: int(r.call_id[1:]))
        return rec

    def audit(self) -> list[dict]:
        return [asdict(r) for r in self.records]


def parse_tool_name(name: str) -> tuple[str, str]:
    server, _, tool = name.partition("__")
    if server not in SERVERS or not tool:
        raise ValueError(f"unknown tool {name!r}")
    return server, tool
