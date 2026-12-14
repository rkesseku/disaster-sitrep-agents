"""Run every system on the benchmark. Results append to data/results/<condition>.jsonl.

A run resumes where it stopped: questions already in the results file are skipped,
and every model reply is cached, so an interrupted run costs nothing to restart.

    python -m sitrep.bench.run                      # all conditions
    python -m sitrep.bench.run --conditions multi react --limit 4
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from ..agents.baselines import run_closed_book, run_react
from ..agents.graph import run_graph
from ..llm import Budget
from ..tools import ToolHub, ToolPolicy
from ..verify import verify
from .questions import Item, build_items
from .scoring import score_atomic, score_sitrep

RESULTS = Path(__file__).resolve().parents[3] / "data" / "results"


@dataclass(frozen=True)
class Condition:
    name: str
    system: str                   # closed_book, react or multi
    kinds: tuple[str, ...] = ("atomic", "sitrep")
    fault_rate: float = 0.0
    max_attempts: int = 3
    budget: int = 24_000
    repair: bool = True
    guardrail: bool = True


CONDITIONS = {c.name: c for c in [
    Condition("closed_book", "closed_book"),
    Condition("react", "react"),
    Condition("multi", "multi"),
    # Reliability: 30% of tool attempts fail as if the upstream API returned HTTP 503.
    Condition("react_faults", "react", ("sitrep",), fault_rate=0.3),
    Condition("multi_faults", "multi", ("sitrep",), fault_rate=0.3),
    Condition("multi_faults_noretry", "multi", ("sitrep",), fault_rate=0.3, max_attempts=1),
    # Cost guardrail: a budget too small for the full workflow.
    Condition("multi_tight_budget", "multi", ("sitrep",), budget=3_000),
]}


async def run_one(item: Item, cond: Condition) -> dict:
    budget = Budget(cond.budget)
    policy = ToolPolicy(max_attempts=cond.max_attempts, fault_rate=cond.fault_rate,
                        seed=zlib.crc32(item.qid.encode()) if cond.fault_rate else 0)
    t0 = time.perf_counter()
    extra: dict = {}
    async with ToolHub(policy=policy) as hub:
        if cond.system == "closed_book":
            out = await run_closed_book(item.question, item.kind, budget)
        elif cond.system == "react":
            out = await run_react(item.question, item.kind, hub, budget)
        else:
            out = await run_graph(item.question, item.kind, hub, budget,
                                  repair=cond.repair, guardrail=cond.guardrail)
            extra = {"plan": out.get("plan"), "repairs": out.get("repairs"),
                     "draft_verdict": out.get("draft_verdict")}
        audit = hub.audit()
    report = out["report"]
    v = verify(report, audit, item.question)
    row = {
        "qid": item.qid, "event": item.event, "kind": item.kind, "condition": cond.name,
        "report": report, "notes": out.get("notes", []),
        "verdict": v.as_dict(),
        "tokens": budget.spent, "llm_calls": budget.calls,
        "fallback_calls": sum(r["fallback"] for r in budget.log),
        "tool_calls": len(audit), "tool_failures": sum(not r["ok"] for r in audit),
        "tool_attempts": sum(r["attempts"] for r in audit),
        "seconds": round(time.perf_counter() - t0, 1),
        "llm_log": budget.log, "audit": audit, **extra,
    }
    if item.kind == "atomic":
        row["correct"] = score_atomic(report, item.answer, item.answer_type)
        row["gold"] = item.answer
    else:
        row["fact_recall"] = score_sitrep(report, item.key_facts)
        row["key_facts"] = item.key_facts
    return row


def done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["qid"] for line in path.read_text(encoding="utf-8").splitlines() if line}


async def main(conditions: list[str], limit: int | None) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    items = build_items()
    if limit:
        keep = {i.event for i in items[: limit * 4]}
        items = [i for i in items if i.event in keep]
    # Interleave by question so a partial run stays balanced across systems.
    for item in items:
        for name in conditions:
            cond = CONDITIONS[name]
            path = RESULTS / f"{name}.jsonl"
            if item.kind not in cond.kinds or item.qid in done_ids(path):
                continue
            row = await run_one(item, cond)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, default=str) + "\n")
            score = row.get("correct", row.get("fact_recall"))
            print(f"{name:22s} {item.qid:28s} score={score} tokens={row['tokens']} "
                  f"faith={row['verdict']['faithfulness']:.2f} tools={row['tool_calls']}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--conditions", nargs="*", default=list(CONDITIONS))
    ap.add_argument("--limit", type=int, default=None, help="only the first N events")
    a = ap.parse_args()
    asyncio.run(main(a.conditions, a.limit))
