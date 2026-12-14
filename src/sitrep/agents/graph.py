"""The multi-agent system: planner, specialist agents over MCP tools, writer, verifier.

    planner ──Send──▶ specialist (one per task, each limited to its own MCP servers)
                         │
                         ▼
                      writer ──▶ verifier ──(numbers not traceable, budget left)──▶ writer
                                    │
                                    ▼
                                 guardrail ──▶ END

A shared token budget caps the whole run. When it runs out, specialists stop
calling the model and the writer falls back to a deterministic evidence digest.
"""

from __future__ import annotations

import json
import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from ..llm import SPECIALIST_MODEL, Budget, BudgetExceeded, chat
from ..tools import ToolHub, parse_tool_name
from ..verify import redact, verify
from .common import ATOMIC_FORMAT, REPORT_RULES, SITREP_FORMAT, SPECIALISTS, compact, evidence_block, parse_json

PLANNER_PROMPT = """You coordinate a disaster situation desk. Break the question into tasks for specialist agents.
Specialists:
{specialists}
Return JSON: {{"state": "<two-letter code>", "county": "<county name or null>", "start": "<UTC like 2023-08-07T00:00Z>", "end": "<UTC>", "tasks": [{{"specialist": "<name>", "instruction": "<one precise sentence with place, the as-of time and the window, in UTC>"}}]}}
Use one to four tasks and only the specialists the question needs. Today's date does not matter; use the times in the question."""

SPECIALIST_PROMPT = """You are the {role} on a disaster situation desk. Call your tools to answer the task. \
Use exact UTC times like 2023-08-08T00:00Z and two-letter state codes. For a situation "as of" a time, \
check what was in effect at that time and what happened during the window before it. Call every tool you need in this turn. \
If a call fails because of bad arguments, fix the arguments and call again."""


class State(TypedDict, total=False):
    question: str
    kind: str                       # "sitrep" or "atomic"
    plan: dict
    findings: Annotated[list[dict], operator.add]
    report: str
    draft_verdict: dict
    repairs: int
    notes: Annotated[list[str], operator.add]


def build_graph(hub: ToolHub, budget: Budget, *, repair: bool = True, guardrail: bool = True,
                max_repairs: int = 1):
    """Compile the LangGraph workflow bound to one tool hub and one budget."""

    async def planner(state: State) -> dict:
        spec = "\n".join(f"- {k}: {v['about']}" for k, v in SPECIALISTS.items())
        try:
            out = chat([{"role": "system", "content": PLANNER_PROMPT.format(specialists=spec)},
                        {"role": "user", "content": state["question"]}],
                       budget=budget, agent="planner", json_mode=True, max_tokens=700)
            plan = parse_json(out["message"].get("content", ""))
            tasks = [t for t in plan.get("tasks", []) if t.get("specialist") in SPECIALISTS][:4]
        except BudgetExceeded:
            return {"plan": {"tasks": []}, "notes": ["planner skipped: token budget spent"]}
        except (ValueError, json.JSONDecodeError):
            plan, tasks = {}, [{"specialist": s, "instruction": state["question"]}
                               for s in ("alerts", "fires", "exposure")]
            return {"plan": {**plan, "tasks": tasks}, "notes": ["planner reply unparsable; used default tasks"]}
        plan["tasks"] = tasks
        return {"plan": plan}

    def fan_out(state: State) -> list[Send] | str:
        tasks = state["plan"].get("tasks", [])
        if not tasks:
            return "writer"
        return [Send("specialist", {"task": t, "question": state["question"]}) for t in tasks]

    async def specialist(payload: dict) -> dict:
        task = payload["task"]
        name = task["specialist"]
        cfg = SPECIALISTS[name]
        tools = hub.openai_tools(cfg["servers"])
        if name == "quakes":  # seismic analyst may only geocode, not query exposure
            tools = [t for t in tools if t["function"]["name"] != "population__population_within"]
        messages = [{"role": "system", "content": SPECIALIST_PROMPT.format(role=cfg["role"])},
                    {"role": "user", "content": f"Task: {task['instruction']}"}]
        call_ids: list[str] = []
        notes: list[str] = []
        for _turn in range(3):
            try:
                out = chat(messages, budget=budget, agent=f"specialist:{name}", tools=tools,
                           max_tokens=600, model=SPECIALIST_MODEL)
            except BudgetExceeded:
                notes.append(f"{name}: stopped, token budget spent")
                break
            msg = out["message"]
            calls = msg.get("tool_calls") or []
            if not calls:
                break
            messages.append({"role": "assistant", "content": msg.get("content") or "",
                             "tool_calls": calls})
            needs_retry = False
            for c in calls:
                fn = c["function"]
                try:
                    server, tool = parse_tool_name(fn["name"])
                    args = json.loads(fn.get("arguments") or "{}")
                except (ValueError, json.JSONDecodeError) as e:
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": f"error: {e}"})
                    needs_retry = True
                    continue
                rec = await hub.call(server, tool, args, agent=f"specialist:{name}")
                call_ids.append(rec.call_id)
                body = compact(rec.result) if rec.ok else f"error: {rec.error}"
                messages.append({"role": "tool", "tool_call_id": c["id"],
                                 "content": f'{{"call_id":"{rec.call_id}","result":{json.dumps(body)}}}'})
                if not rec.ok and rec.error and rec.error.startswith("tool error"):
                    needs_retry = True
                if name == "quakes" and tool == "locate_county" and rec.ok:
                    needs_retry = True  # coordinates in hand, now search earthquakes
            if not needs_retry:
                break
        return {"findings": [{"specialist": name, "call_ids": call_ids}], "notes": notes}

    async def writer(state: State) -> dict:
        audit = hub.audit()
        fmt = SITREP_FORMAT if state.get("kind") == "sitrep" else ATOMIC_FORMAT
        prompt = (f"Question: {state['question']}\n\nEvidence:\n{evidence_block(audit)}\n\n"
                  f"{REPORT_RULES}\n\n{fmt}")
        messages = [{"role": "system", "content": "You write disaster situation reports for emergency managers."},
                    {"role": "user", "content": prompt}]
        if state.get("report") and state.get("draft_verdict"):
            v = state["draft_verdict"]
            messages += [{"role": "assistant", "content": state["report"]},
                         {"role": "user", "content":
                          "A checker could not trace these numbers to the cited evidence: "
                          f"{', '.join(v['unsupported'] + v['citation_errors'] + v['bad_citation_ids'])}. "
                          "Rewrite the answer. Remove or correct those figures and keep every other rule."}]
        try:
            out = chat(messages, budget=budget, agent="writer", max_tokens=900)
            text = (out["message"].get("content") or "").strip()
        except BudgetExceeded:
            text = digest(state["question"], audit, state.get("kind", "sitrep"))
            return {"report": text, "notes": ["writer fell back to evidence digest: token budget spent"]}
        return {"report": text, "repairs": state.get("repairs", 0) + (1 if state.get("draft_verdict") else 0)}

    def verifier(state: State) -> dict:
        v = verify(state["report"], hub.audit(), state["question"])
        return {"draft_verdict": v.as_dict() | {"flagged": v.flagged_sentences}}

    def route_after_verify(state: State) -> str:
        v = state["draft_verdict"]
        clean = not (v["unsupported"] or v["citation_errors"] or v["bad_citation_ids"])
        if clean or not repair or state.get("repairs", 0) >= max_repairs or budget.remaining < 2500:
            return "guardrail"
        return "writer"

    def guard(state: State) -> dict:
        if not guardrail:
            return {}
        v = verify(state["report"], hub.audit(), state["question"])
        if v.ok:
            return {}
        if state.get("kind") == "atomic":
            v.flagged_sentences = [s for s in v.flagged_sentences if "ANSWER:" not in s]
        return {"report": redact(state["report"], v), "notes": ["guardrail removed untraceable figures"]}

    g = StateGraph(State)
    g.add_node("planner", planner)
    g.add_node("specialist", specialist)
    g.add_node("writer", writer)
    g.add_node("verifier", verifier)
    g.add_node("guardrail", guard)
    g.add_edge(START, "planner")
    g.add_conditional_edges("planner", fan_out, ["specialist", "writer"])
    g.add_edge("specialist", "writer")
    g.add_edge("writer", "verifier")
    g.add_conditional_edges("verifier", route_after_verify, ["writer", "guardrail"])
    g.add_edge("guardrail", END)
    return g.compile()


def digest(question: str, audit: list[dict], kind: str) -> str:
    """Model-free fallback report: list what each successful tool call returned."""
    lines = [f"Evidence digest (generated without a model) for: {question}"]
    for r in audit:
        res: Any = r["result"]
        if not r["ok"]:
            lines.append(f"{r['server']}.{r['tool']} was unavailable [{r['call_id']}].")
        elif isinstance(res, dict) and "count" in res:
            lines.append(f"{r['server']}.{r['tool']} returned {res['count']} records [{r['call_id']}].")
        elif isinstance(res, dict) and "population_2023" in res:
            lines.append(f"{res['county']}, {res['state']} has a 2023 population of "
                         f"{res['population_2023']:,} [{r['call_id']}].")
    if kind == "atomic":
        lines.append("ANSWER: unknown")
    return "\n".join(lines)


async def run_graph(question: str, kind: str, hub: ToolHub, budget: Budget, **kw: Any) -> dict:
    app = build_graph(hub, budget, **kw)
    state = await app.ainvoke({"question": question, "kind": kind, "findings": [], "notes": [],
                               "repairs": 0})
    return {"report": state["report"], "plan": state.get("plan"), "notes": state.get("notes", []),
            "repairs": state.get("repairs", 0), "draft_verdict": state.get("draft_verdict")}
