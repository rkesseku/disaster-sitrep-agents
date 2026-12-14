"""Chat completions on Groq's OpenAI-compatible API, with a reply cache and a token budget.

Every call is cached on disk by its full request, so reruns of the benchmark cost
nothing and reproduce the same text. Rate-limit waits are not failures. Any other
error, after retries, falls back to a smaller model when one is configured.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
PRIMARY_MODEL = os.getenv("SITREP_MODEL", "openai/gpt-oss-120b")
FALLBACK_MODEL = os.getenv("SITREP_FALLBACK_MODEL", "openai/gpt-oss-20b")
# Specialists only route tool calls, so they run on the smaller model to save cost.
SPECIALIST_MODEL = os.getenv("SITREP_SPECIALIST_MODEL", "openai/gpt-oss-20b")


class BudgetExceeded(RuntimeError):
    """Raised before a call that would start once the token budget is spent."""


@dataclass
class Budget:
    """Token guardrail shared by every agent in one run."""

    max_tokens: int = 24_000
    spent: int = 0
    calls: int = 0
    log: list[dict] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return self.max_tokens - self.spent

    def check(self, reserve: int = 0) -> None:
        if self.spent + reserve >= self.max_tokens:
            raise BudgetExceeded(f"spent {self.spent} of {self.max_tokens} tokens")

    def charge(self, record: dict) -> None:
        self.spent += record["total_tokens"]
        self.calls += 1
        self.log.append(record)


def _cache_dir() -> Path:
    root = Path(os.getenv("SITREP_LLM_CACHE", Path(__file__).resolve().parents[2] / "data" / "llm_cache"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def _post(payload: dict, max_tries: int = 3) -> dict:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not set")
    last: Exception | None = None
    tries = 0
    while tries < max_tries:
        try:
            r = httpx.post(GROQ_URL, json=payload, timeout=120,
                           headers={"Authorization": f"Bearer {key}"})
        except httpx.HTTPError as e:
            last, tries = e, tries + 1
            time.sleep(2 ** tries)
            continue
        if r.status_code == 429:
            wait = float(r.headers.get("retry-after", "10"))
            max_wait = float(os.getenv("SITREP_MAX_WAIT", "900"))
            if wait > max_wait:  # daily cap, too long to sleep through
                raise RuntimeError(f"daily rate limit reached (retry-after {wait:.0f}s)")
            time.sleep(wait + 0.5)
            continue
        if r.status_code >= 500:
            last, tries = RuntimeError(f"HTTP {r.status_code}"), tries + 1
            time.sleep(2 ** tries)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        return r.json()
    raise RuntimeError(f"Groq request failed after {max_tries} tries: {last}")


def chat(messages: list[dict], *, budget: Budget, agent: str, tools: list[dict] | None = None,
         json_mode: bool = False, max_tokens: int = 1500, model: str | None = None) -> dict:
    """One chat completion. Returns the assistant message plus a usage record."""
    budget.check(reserve=min(max_tokens, 400))
    models = [model or PRIMARY_MODEL]
    backup = PRIMARY_MODEL if models[0] == FALLBACK_MODEL else FALLBACK_MODEL
    if backup and backup not in models:
        models.append(backup)
    errors = []
    for i, m in enumerate(models):
        payload: dict[str, Any] = {"model": m, "messages": messages, "temperature": 0,
                                   "max_completion_tokens": max_tokens, "seed": 7,
                                   "reasoning_effort": "low"}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        h = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:32]
        path = _cache_dir() / f"{h}.json"
        t0 = time.perf_counter()
        cached = path.exists()
        try:
            if cached:
                data = json.loads(path.read_text(encoding="utf-8"))
            else:
                if os.getenv("SITREP_OFFLINE") == "1":
                    raise RuntimeError("LLM reply not cached and SITREP_OFFLINE=1")
                data = _post(payload)
                path.write_text(json.dumps(data), encoding="utf-8")
        except Exception as e:  # noqa: BLE001 - fall back to the next model
            errors.append(f"{m}: {e}")
            if "daily rate limit" in str(e) or os.getenv("SITREP_OFFLINE") == "1":
                raise
            continue
        usage = data.get("usage", {})
        rec = {"agent": agent, "model": m, "fallback": i > 0, "cached": cached,
               "prompt_tokens": usage.get("prompt_tokens", 0),
               "completion_tokens": usage.get("completion_tokens", 0),
               "total_tokens": usage.get("total_tokens", 0),
               "latency_ms": round((time.perf_counter() - t0) * 1000)}
        budget.charge(rec)
        msg = data["choices"][0]["message"]
        return {"message": msg, "usage": rec}
    raise RuntimeError("all models failed: " + " | ".join(errors))
