"""Command line: ask for a situation report, or run and summarize the benchmark.

    sitrep ask "Situation report for Maui County, HI as of 2023-08-09T00:00Z, previous 48 hours"
    sitrep ask --transport stdio --audit audit.json "..."
    sitrep bench            # run every condition (resumable)
    sitrep summarize        # tables and figures from data/results
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys


def _ask(a: argparse.Namespace) -> None:
    from .agents.graph import run_graph
    from .llm import Budget
    from .tools import ToolHub, ToolPolicy
    from .verify import verify

    async def go() -> None:
        budget = Budget(a.budget)
        async with ToolHub(policy=ToolPolicy(), transport=a.transport) as hub:
            out = await run_graph(a.question, a.kind, hub, budget)
            audit = hub.audit()
        v = verify(out["report"], audit, a.question)
        print(out["report"])
        print(f"\n---\nTool calls: {len(audit)}  Model calls: {budget.calls}  Tokens: {budget.spent}"
              f"  Numbers traced: {v.supported}/{v.numbers}")
        for n in out["notes"]:
            print(f"Note: {n}")
        if a.audit:
            with open(a.audit, "w", encoding="utf-8") as f:
                json.dump({"report": out["report"], "plan": out["plan"], "tool_calls": audit,
                           "model_calls": budget.log, "verdict": v.as_dict()}, f, indent=2, default=str)
            print(f"Audit log written to {a.audit}")

    asyncio.run(go())


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="sitrep")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="write one situation report")
    ask.add_argument("question")
    ask.add_argument("--kind", choices=["sitrep", "atomic"], default="sitrep")
    ask.add_argument("--budget", type=int, default=24_000, help="token budget for the whole run")
    ask.add_argument("--transport", choices=["memory", "stdio"], default="memory")
    ask.add_argument("--audit", help="write the full audit log to this JSON file")
    sub.add_parser("bench", help="run the benchmark")
    sub.add_parser("summarize", help="summarize benchmark results")
    a = ap.parse_args(argv)
    if a.cmd == "ask":
        _ask(a)
    elif a.cmd == "bench":
        from .bench.run import CONDITIONS
        from .bench.run import main as bench_main
        asyncio.run(bench_main(list(CONDITIONS), None))
    else:
        from .bench.summarize import main as summarize_main
        summarize_main()


if __name__ == "__main__":
    main(sys.argv[1:])
