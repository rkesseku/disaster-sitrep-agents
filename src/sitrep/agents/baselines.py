"""Two baselines: a closed-book model with no tools, and a single ReAct agent with every tool."""

from __future__ import annotations

import json

from ..llm import Budget, BudgetExceeded, chat
from ..tools import ToolHub, parse_tool_name
from .common import ATOMIC_FORMAT, REPORT_RULES, SITREP_FORMAT, compact

REACT_PROMPT = """You are a disaster situation analyst with tools for NWS warnings, wildfire incidents, \
earthquakes and county population. Call tools as needed, then answer. Each tool result carries a call_id \
such as T3. Cite those ids in square brackets after each fact. Use exact UTC times like \
2023-08-08T00:00Z and two-letter state codes."""


async def run_closed_book(question: str, kind: str, budget: Budget) -> dict:
    fmt = SITREP_FORMAT if kind == "sitrep" else ATOMIC_FORMAT
    fmt = fmt.replace("with citations", "")
    try:
        out = chat([{"role": "system", "content": "You write disaster situation reports for emergency managers."},
                    {"role": "user", "content": f"Question: {question}\n\nAnswer from your own knowledge. "
                                                f"Write plain sentences.\n\n{fmt}"}],
                   budget=budget, agent="closed_book", max_tokens=900)
        return {"report": (out["message"].get("content") or "").strip(), "notes": []}
    except BudgetExceeded:
        return {"report": "ANSWER: unknown", "notes": ["token budget spent"]}


async def run_react(question: str, kind: str, hub: ToolHub, budget: Budget, max_turns: int = 8) -> dict:
    fmt = SITREP_FORMAT if kind == "sitrep" else ATOMIC_FORMAT
    tools = hub.openai_tools(["alerts", "fires", "quakes", "population"])
    messages = [{"role": "system", "content": REACT_PROMPT},
                {"role": "user", "content": f"Question: {question}\n\n{REPORT_RULES}\n\n{fmt}"}]
    notes: list[str] = []
    text = ""
    for turn in range(max_turns):
        try:
            out = chat(messages, budget=budget, agent="react", tools=tools, max_tokens=1000)
        except BudgetExceeded:
            notes.append("stopped: token budget spent")
            break
        msg = out["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            text = (msg.get("content") or "").strip()
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            fn = c["function"]
            try:
                server, tool = parse_tool_name(fn["name"])
                args = json.loads(fn.get("arguments") or "{}")
            except (ValueError, json.JSONDecodeError) as e:
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": f"error: {e}"})
                continue
            rec = await hub.call(server, tool, args, agent="react")
            body = compact(rec.result) if rec.ok else f"error: {rec.error}"
            messages.append({"role": "tool", "tool_call_id": c["id"],
                             "content": f'{{"call_id":"{rec.call_id}","result":{json.dumps(body)}}}'})
        if turn == max_turns - 2:
            messages.append({"role": "user", "content": "Stop calling tools and write the answer now."})
    if not text:
        notes.append("no final answer")
        text = "ANSWER: unknown" if kind == "atomic" else ""
    return {"report": text, "notes": notes}
