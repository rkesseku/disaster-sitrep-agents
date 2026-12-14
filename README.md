# Disaster Situation Reports from Agents You Can Audit

**A multi-agent system on LangGraph and the Model Context Protocol (MCP) that writes cited disaster situation reports from live public data, where every number in the report can be traced to the exact tool call it came from.**

## Results at a glance

Tested on 52 questions about 13 real US disasters (wildfires, earthquakes, a hurricane, flooding, a tornado and a winter storm), using free open-weight models on Groq.

| | No tools | Single agent | Multi-agent (this system) |
|---|---|---|---|
| Short questions answered correctly | 3% | 100% | 97% |
| Key facts present in situation reports | 15% | 72% | 64% |
| Reports where every number traces to a tool call | 17% | 98% | **100%** |
| Tokens per question | 302 | 4,464 | **2,476** |

![Accuracy, report coverage and traceability for the three systems](docs/figures/systems.png)

**What the numbers say**

- **Tools are what make the answers right.** Without tools, the model answered 3% of short questions correctly. With them, the multi-agent system answered 97%, a gain of 95 points (95% interval 87 to 100).
- **The multi-agent design is cheaper, not more accurate.** It used 45% fewer tokens than a single agent with every tool. On accuracy and report coverage it was slightly behind, and neither gap is clearly beyond chance (accuracy 3 points lower, interval −8 to 0, and report coverage 8 points lower, interval −21 to +3).
- **The checker is what makes it auditable.** Every report from the multi-agent system was fully traceable, because untraceable numbers are repaired or removed before the report is returned. The single agent has no checker, and one of its 52 answers (the Maui report) stated a number that appears in no tool output.
- **Retries matter when tools fail.** With 30% of tool calls failing at random, retries recovered every failure and the reports came out unchanged. Turning retries off cut report coverage from 64% to 41% (difference 23 points, interval 8 to 41).
- **A tight budget degrades the output instead of breaking the run.** With a 3,000-token cap, all 13 situation reports fell back to the model-free evidence digest. Each still returned a cited summary, with 38% coverage.

![Report coverage with and without tool faults and retries](docs/figures/reliability.png)

A two-page write-up with references is in [docs/brief/brief.pdf](docs/brief/brief.pdf).

## What it does

Ask a question such as *"Write a situation report for Maui County, Hawaii as of 2023-08-09T00:00Z, covering the previous 48 hours."* The system:

1. **Plans.** A planner model breaks the question into tasks for specialist agents.
2. **Gathers.** Each specialist calls only its own MCP tools: a weather-warning analyst, a wildfire analyst, a seismic analyst and an exposure analyst. Every tool call gets an id (T1, T2, ...) and lands in an audit log with its arguments, attempts, latency and a hash of the result.
3. **Writes.** A writer model drafts the report and cites a tool call id after every fact.
4. **Checks.** A deterministic checker extracts every number in the draft and looks for it in the cited tool outputs. If a number cannot be traced, the writer gets one chance to fix it. Whatever still cannot be traced is removed before the report is returned.

```
planner ──▶ specialists (parallel, each limited to its own MCP servers) ──▶ writer ──▶ checker ──▶ guardrail
                                                                              ▲           │
                                                                              └─ repair ──┘
```

### Reliability and cost controls

- **Retries.** Tool calls that fail transiently are retried up to three times. Calls that fail because of bad arguments are not retried. The error goes back to the agent so it can fix the arguments.
- **Model fallback.** If the primary model fails after retries, the call falls back to a second model.
- **Token budget.** One budget caps the whole run. When it runs out, specialists stop calling the model and the writer is replaced by a model-free evidence digest, so the system still returns something useful instead of an error.
- **Cost routing.** Specialists only choose tool arguments, so they run on the smaller model. The planner and writer run on the larger one.

## MCP servers

| Server | Tools | Source |
|---|---|---|
| `nws-alerts` | `alerts_in_effect`, `alerts_during`, `alerts_issued`, `search_alert_text` (BM25 retrieval over warning text) | National Weather Service products, archived by the Iowa Environmental Mesonet |
| `wildfire-incidents` | `fires_discovered` | NIFC Wildland Fire Interagency Geospatial Services (WFIGS) incident locations |
| `usgs-earthquakes` | `earthquakes_near` | USGS ComCat earthquake catalog |
| `census-exposure` | `locate_county`, `population_within` | Census Vintage 2023 county population estimates and 2023 Gazetteer, shipped as a small table |

Each server is a standalone MCP server (`python -m sitrep.servers.alerts`), so any MCP client can use it. The benchmark runs them in-process for speed. `sitrep ask --transport stdio` runs the same agents against the servers as separate processes over stdio.

None of the sources needs an API key. All HTTP responses are cached on disk, so a benchmark run replays the same data.

## How it was tested

**Events.** Thirteen disasters from 2014 to 2025: five wildfires (Maui, Camp, Marshall, Smokehouse Creek, Los Angeles), four earthquakes (Ridgecrest, Anchorage, Ferndale, Napa) and four storms (Hurricane Ian, Helene's flash flooding, the Rolling Fork tornado and the February 2021 Texas winter storm). Each event has a place, an "as of" time and a look-back window.

**Questions.** Each event has three short questions and one situation report, 52 items in all. The short questions ask for one checkable value: how many warnings were in effect, the county population, and the largest fire, the strongest earthquake or the number of storm warnings of one type. Gold answers are computed from the same public sources, not written by hand. A situation report is scored by key-fact recall: the share of three gold facts (with their numbers) that appear in it.

**Systems.**

- *No tools.* The large model answers from memory.
- *Single agent.* One ReAct loop with every tool from all four MCP servers, up to eight turns.
- *Multi-agent.* The planner, specialist, writer, checker and guardrail graph described above.

All three use the same models, the same report format, temperature 0 and a fixed seed.

**Reliability conditions.** These are run on the 13 situation reports.

- *Faults.* 30% of tool call attempts fail with a simulated HTTP 503. Which attempts fail is fixed by a hash of the question id, so every system sees the same failures.
- *No retry.* The same faults, with retries turned off.
- *Tight budget.* The token cap drops from 24,000 to 3,000.

**Scoring.** Short answers are scored exactly for counts and names, and within 0.05 for magnitudes. Traceability is scored by the deterministic checker described above, the same one the system uses at run time. Intervals are 95% percentile bootstrap intervals over questions (2,000 resamples). Differences between systems are paired by question. Full tables are in [docs/results/summary.md](docs/results/summary.md), and every run, with its audit log, is in `data/results/`.

**Where the multi-agent system goes wrong.** Its two misses share one cause: the small specialist model guessed coordinates instead of looking up the county first.

- *Ridgecrest.* It searched for earthquakes around Bakersfield. That is about 170 km from the epicenter, so the magnitude 7.1 shock fell outside the 150 km radius and it reported a magnitude 2.85 instead.
- *Rolling Fork.* Its exposure search missed Sharkey County entirely.

Making the geocoding step mandatory in code, rather than asking for it in the prompt, is the obvious next fix. It was not made here, so the benchmark is not tuned to its own questions.

## Run it

```bash
pip install -e ".[dev]"
pytest -q                      # offline: fake data and scripted model replies, no key needed
cp .env.example .env           # add a free Groq key to run the agents
sitrep ask "Write a situation report for Maui County, Hawaii as of 2023-08-09T00:00Z, covering the previous 48 hours." --audit audit.json
sitrep bench                   # the full benchmark (resumable, replies are cached)
sitrep summarize               # tables in docs/results, figures in docs/figures
```

## Limitations

- **Fire sizes are final sizes.** WFIGS reports the latest acreage, not the acreage at the time asked about. A report "as of" an early hour of a fire states its eventual size.
- **Warning expirations are as archived.** A warning that was cancelled early may show its archived expiry time.
- **Exposure is county-level.** `population_within` sums whole counties whose internal point falls inside the circle. It is not a count of people inside a fire perimeter or a shaking footprint.
- **The checker tests numbers, not meaning.** A traceable number can still be used in a misleading sentence. Names and qualitative claims are scored separately, by key-fact recall, not by the checker.
- **Thirteen events.** The benchmark is small, so intervals are wide. It covers fires, earthquakes and storms in eight states, not floods abroad or other hazards.

## Notes on the results

- **One tool fix, then a full rerun.** The first run exposed a gap in the alerts tools. They returned a total and a list of warnings but no count by type, and the list is shortened before the model sees it. So neither agent could answer "how many Tornado Warnings were issued". Both mostly said the data was not available, though the single agent guessed twice and was wrong both times. The tools now return a count for each warning type. Every condition was then rerun, and all numbers above come from that second run.
- **Why faults left the reports unchanged.** Model replies are cached and generated at temperature 0, and retries hide the failed attempts from the agents. So once every fault is recovered, each agent sees exactly the same evidence and writes exactly the same report. The cost of the faults shows up in tool attempts and latency, not in the answers.
- **Models.** `openai/gpt-oss-120b` plans, writes and runs the single agent. `openai/gpt-oss-20b` runs the specialists and is the fallback model. Both are open-weight models served by Groq's free tier, and results with other models will differ.

## License

MIT. Data comes from US government sources and the Iowa Environmental Mesonet. Check their terms before commercial use.
