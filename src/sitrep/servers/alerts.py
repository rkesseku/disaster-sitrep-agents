"""MCP server for archived National Weather Service watches, warnings and advisories."""

from __future__ import annotations

import math
import re
from collections import Counter

from mcp.server.mcpserver import MCPServer

from .. import sources
from ._common import tool_errors


def _tally(rows: list[dict]) -> dict:
    """Total, a count per product type and the rows, with the counts first so they survive truncation."""
    by_type = Counter(r["type"] for r in rows)
    return {"count": len(rows), "count_by_type": dict(by_type.most_common()), "alerts": rows}


server = MCPServer(
    log_level="CRITICAL",
    name="nws-alerts",
    instructions="Archived NWS watches, warnings and advisories by state (Iowa Environmental "
                 "Mesonet VTEC archive). Times are UTC like 2023-08-08T00:00Z.",
)


@server.tool()
@tool_errors
def alerts_in_effect(state: str, at: str, level: str = "warning") -> dict:
    """NWS products in effect in a state at one moment. For "as of" questions pass the as-of time.

    Args:
        state: two-letter state code, for example HI.
        at: UTC time, for example 2023-08-08T18:00Z.
        level: warning, watch, advisory or all.
    """
    rows = sources.alerts_active(state, at, level)
    return {"state": state.upper(), "at": at, "level": level, **_tally(rows)}


@server.tool()
@tool_errors
def alerts_during(state: str, start: str, end: str, level: str = "warning") -> dict:
    """NWS products in effect at any time between two UTC times (issued before end, expiring after start)."""
    rows = sources.alerts_during(state, start, end, level)
    return {"state": state.upper(), "start": start, "end": end, "level": level,
            **_tally(rows)}


@server.tool()
@tool_errors
def alerts_issued(state: str, start: str, end: str, level: str = "warning") -> dict:
    """NWS products first issued in a state between two UTC times."""
    rows = sources.alerts_issued(state, start, end, level)
    return {"state": state.upper(), "start": start, "end": end, "level": level,
            **_tally(rows)}


@server.tool()
@tool_errors
def search_alert_text(state: str, start: str, end: str, query: str, top_k: int = 3) -> dict:
    """Retrieve the most relevant passages from the text of warnings in effect during a window.

    Use this to quote what forecasters said (hazard, timing, impacts). Ranked with BM25.
    """
    a = sources.alerts_issued(state, start, end, "all")
    b = sources.alerts_active(state, start, "all")
    ids = list(dict.fromkeys([r["alert_id"] for r in b + a if r["code"].endswith("W")]))[:12]
    passages = []
    for aid in ids:
        text = sources.alert_text(aid)
        for para in re.split(r"\n\s*\n", text):
            para = " ".join(para.split())
            if len(para) > 60 and not re.search(r"/O\.|^[A-Z]{2}Z\d{3}|^\$\$|^\d{3}\s", para):
                passages.append({"alert_id": aid, "text": para[:700]})
    unique = list({p["text"]: p for p in passages}.values())
    return {"query": query, "searched_alerts": len(ids), "passages": bm25(query, unique, top_k)}


def bm25(query: str, docs: list[dict], k: int, k1: float = 1.4, b: float = 0.75) -> list[dict]:
    tok = lambda s: re.findall(r"[a-z0-9]+", s.lower())  # noqa: E731
    toks = [tok(d["text"]) for d in docs]
    if not toks:
        return []
    avg = sum(map(len, toks)) / len(toks)
    df = Counter(t for ts in toks for t in set(ts))
    scores = []
    for d, ts in zip(docs, toks, strict=True):
        tf, s = Counter(ts), 0.0
        for q in set(tok(query)):
            if q in tf:
                idf = math.log(1 + (len(docs) - df[q] + 0.5) / (df[q] + 0.5))
                s += idf * tf[q] * (k1 + 1) / (tf[q] + k1 * (1 - b + b * len(ts) / avg))
        scores.append((s, d))
    ranked = sorted(scores, key=lambda x: -x[0])[:k]
    return [{**d, "score": round(s, 2)} for s, d in ranked if s > 0]


if __name__ == "__main__":
    server.run()
