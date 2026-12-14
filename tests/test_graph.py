"""The multi-agent graph end to end, with scripted model replies instead of Groq."""

import asyncio
import json

import pytest

from sitrep.agents import graph
from sitrep.llm import Budget, BudgetExceeded
from sitrep.tools import ToolHub

Q = "Write a situation report for Maui County, Hawaii as of 2023-08-09T00:00Z, covering the previous 48 hours."


def tool_call(cid, name, args):
    return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def scripted(writer_texts):
    """A fake chat(): planner plan, one tool round per specialist, then writer replies in order."""
    writers = iter(writer_texts)

    def chat(messages, *, budget, agent, tools=None, json_mode=False, max_tokens=0, model=None):
        budget.check()
        rec = {"agent": agent, "model": "fake", "fallback": False, "cached": False,
               "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "latency_ms": 0}
        budget.charge(rec)
        if agent == "planner":
            plan = {"state": "HI", "county": "Maui", "tasks": [
                {"specialist": "alerts", "instruction": "warnings in effect at 2023-08-09T00:00Z"},
                {"specialist": "exposure", "instruction": "population of Maui County"}]}
            return {"message": {"content": json.dumps(plan)}, "usage": rec}
        if agent.startswith("specialist"):
            if messages[-1]["role"] == "tool":
                return {"message": {"content": "done"}, "usage": rec}
            if agent.endswith("alerts"):
                c = tool_call("a1", "alerts__alerts_in_effect", {"state": "HI", "at": "2023-08-09T00:00Z"})
            else:
                c = tool_call("e1", "population__locate_county", {"state": "HI", "county": "Maui"})
            return {"message": {"content": "", "tool_calls": [c]}, "usage": rec}
        return {"message": {"content": next(writers)}, "usage": rec}

    return chat


def run_graph(monkeypatch, writer_texts, budget=None, **kw):
    monkeypatch.setattr(graph, "chat", scripted(writer_texts))
    budget = budget or Budget(10_000)

    async def go():
        async with ToolHub() as hub:
            out = await graph.run_graph(Q, "sitrep", hub, budget, **kw)
            return out, hub.audit()
    return asyncio.run(go()), budget


def test_clean_report_passes_without_repair(monkeypatch):
    good = "Headline: 2 warnings were in effect [T1]. Maui County has 164,183 residents [T2]."
    (out, audit), budget = run_graph(monkeypatch, [good])
    assert out["report"] == good and out["repairs"] == 0
    assert {r["tool"] for r in audit} == {"alerts_in_effect", "locate_county"}
    assert budget.calls == 4  # planner, two specialists, writer


def test_untraceable_number_triggers_one_repair(monkeypatch):
    bad = "Headline: 9 warnings were in effect [T1]."
    fixed = "Headline: 2 warnings were in effect [T1]."
    (out, _), _ = run_graph(monkeypatch, [bad, fixed])
    assert out["report"] == fixed and out["repairs"] == 1


def test_guardrail_redacts_when_repair_fails(monkeypatch):
    bad = "Headline: 9 warnings were in effect [T1]. Population 164,183 [T2]."
    (out, _), _ = run_graph(monkeypatch, [bad, bad])
    assert "9 warnings" not in out["report"] and "164,183" in out["report"]
    assert "guardrail removed untraceable figures" in out["notes"]


def test_spent_budget_falls_back_to_digest(monkeypatch):
    (out, _), budget = run_graph(monkeypatch, [], budget=Budget(450))
    assert out["report"].startswith("Evidence digest")
    assert any("budget" in n for n in out["notes"])


def test_budget_check_raises():
    b = Budget(100, spent=100)
    with pytest.raises(BudgetExceeded):
        b.check()
