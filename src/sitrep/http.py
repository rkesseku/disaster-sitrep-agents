"""HTTP access with a disk cache, so every evaluation replays the same bytes.

Set ``SITREP_OFFLINE=1`` to forbid network calls. A cache miss then raises,
which is how the test suite and CI run.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import httpx

USER_AGENT = "disaster-sitrep-agents/0.1 (research; github.com/rkesseku/disaster-sitrep-agents)"


def cache_dir() -> Path:
    root = Path(os.getenv("SITREP_CACHE", Path(__file__).resolve().parents[2] / "data" / "http_cache"))
    root.mkdir(parents=True, exist_ok=True)
    return root


class OfflineCacheMiss(RuntimeError):
    """Raised when a request is not cached and the network is disabled."""


def _key(url: str, params: dict[str, Any] | None) -> str:
    blob = json.dumps({"url": url, "params": params or {}}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


def get_json(url: str, params: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
    """GET a JSON document, served from the disk cache when present."""
    path = cache_dir() / f"{_key(url, params)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    if os.getenv("SITREP_OFFLINE") == "1":
        raise OfflineCacheMiss(f"not cached: {url} {params}")
    r = httpx.get(url, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT},
                  follow_redirects=True)
    r.raise_for_status()
    data = r.json()
    path.write_text(json.dumps(data), encoding="utf-8")
    return data
