import asyncio

import pytest

from sitrep.tools import ToolHub, ToolPolicy, parse_tool_name


def run(coro):
    return asyncio.run(coro)


def test_servers_expose_expected_tools():
    async def go():
        async with ToolHub() as hub:
            return {k: sorted(t["name"] for t in v) for k, v in hub.schemas.items()}
    names = run(go())
    assert names["alerts"] == ["alerts_during", "alerts_in_effect", "alerts_issued", "search_alert_text"]
    assert names["population"] == ["locate_county", "population_within"]


def test_call_ids_are_unique_under_parallel_calls():
    async def go():
        async with ToolHub() as hub:
            await asyncio.gather(*[hub.call("population", "locate_county",
                                            {"state": "HI", "county": c}, "t")
                                   for c in ["Maui", "Hawaii", "Kauai", "Honolulu"]])
            return [r["call_id"] for r in hub.audit()], [r["ok"] for r in hub.audit()]
    ids, oks = run(go())
    assert ids == ["T1", "T2", "T3", "T4"] and all(oks)


def test_tool_errors_reach_the_agent_and_are_not_retried():
    async def go():
        async with ToolHub(policy=ToolPolicy(max_attempts=3)) as hub:
            return await hub.call("population", "locate_county", {"state": "HI", "county": "Nowhere"}, "t")
    rec = run(go())
    assert not rec.ok and rec.attempts == 1 and "no county named" in rec.error


def test_retries_recover_transient_faults_and_no_retry_does_not():
    async def go(attempts):
        policy = ToolPolicy(max_attempts=attempts, fault_rate=0.5, seed=1)
        async with ToolHub(policy=policy) as hub:
            for c in ["Maui", "Hawaii", "Kauai", "Honolulu", "Kalawao"] * 4:
                await hub.call("population", "locate_county", {"state": "HI", "county": c}, "t")
            return [r["ok"] for r in hub.audit()]
    with_retry, without = run(go(4)), run(go(1))
    assert sum(with_retry) > sum(without)
    assert run(go(1)) == without  # faults are deterministic for a seed


def test_rag_tool_returns_ranked_unique_passages():
    async def go():
        async with ToolHub() as hub:
            return await hub.call("alerts", "search_alert_text",
                                  {"state": "HI", "start": "2023-08-07T00:00Z", "end": "2023-08-09T00:00Z",
                                   "query": "wind gusts"}, "t")
    rec = run(go())
    texts = [p["text"] for p in rec.result["passages"]]
    assert texts and "gusts" in texts[0] and len(texts) == len(set(texts))


def test_parse_tool_name():
    assert parse_tool_name("fires__fires_discovered") == ("fires", "fires_discovered")
    with pytest.raises(ValueError):
        parse_tool_name("nope__x")
