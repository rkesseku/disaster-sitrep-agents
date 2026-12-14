"""Shared prompt text and helpers for all three systems."""

from __future__ import annotations

import json
import re
from typing import Any

SPECIALISTS: dict[str, dict[str, Any]] = {
    "alerts": {"servers": ["alerts"], "role": "weather-warning analyst",
               "about": "NWS warnings, watches and advisories in effect or issued, and warning text"},
    "fires": {"servers": ["fires"], "role": "wildfire analyst",
              "about": "wildfire incidents discovered in a state and time window"},
    "quakes": {"servers": ["quakes", "population"], "role": "seismic analyst",
               "about": "earthquakes near a county (locate the county first)"},
    "exposure": {"servers": ["population"], "role": "exposure analyst",
                 "about": "county population and population of nearby counties"},
}

REPORT_RULES = """Rules for the answer:
- Use only facts from the evidence. Copy every number exactly as the evidence gives it. Do not add, convert or estimate numbers.
- Write numbers with plain digits, using commas for thousands (164,183), and write times like 2023-08-09T00:00Z.
- Put the evidence id in square brackets right after each fact, for example "3 warnings were in effect [T2]".
- If some evidence is listed as unavailable, say plainly which data could not be retrieved.
- Write plain sentences. No tables."""

SITREP_FORMAT = """Write a short situation report with these parts, in this order:
Headline: one sentence.
Hazards: two to four sentences on warnings, fires and earthquakes.
Exposure: one or two sentences on population.
Forecaster language: one quoted phrase from warning text if the evidence has one.
Data gaps: one sentence."""

ATOMIC_FORMAT = """Answer in one or two sentences with citations, then a final line exactly like:
ANSWER: <the value only>"""


def compact(obj: Any, limit: int = 1800) -> str:
    """JSON for the model, trimmed so long lists do not blow the token budget."""
    text = json.dumps(obj, separators=(",", ":"), default=str)
    if len(text) <= limit:
        return text
    if isinstance(obj, dict):
        trimmed = {}
        for k, v in obj.items():
            trimmed[k] = v[:6] + [f"... {len(v) - 6} more"] if isinstance(v, list) and len(v) > 6 else v
        text = json.dumps(trimmed, separators=(",", ":"), default=str)
    return text[:limit] + ("..." if len(text) > limit else "")


def evidence_block(audit: list[dict]) -> str:
    lines = []
    for r in audit:
        name = f"{r['server']}.{r['tool']}({json.dumps(r['args'], separators=(',', ':'))})"
        if r["ok"]:
            lines.append(f"[{r['call_id']}] {name} -> {compact(r['result'])}")
        else:
            lines.append(f"[{r['call_id']}] {name} -> UNAVAILABLE ({r['error'][:120]})")
    return "\n".join(lines) if lines else "(no evidence was retrieved)"


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    return json.loads(m.group())


def final_answer(text: str) -> str | None:
    m = re.findall(r"ANSWER:\s*(.+)", text or "")
    return m[-1].strip().strip("*").strip() if m else None
