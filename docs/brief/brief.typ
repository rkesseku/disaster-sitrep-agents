#set document(title: "Disaster situation reports from agents you can audit", author: "Reagan Kesseku")
#set text(font: "Libertinus Serif", size: 10pt, hyphenate: false, lang: "en")
#set par(justify: true, leading: 0.6em, spacing: 0.95em, first-line-indent: (amount: 1.2em, all: false))
#show raw: set text(font: "DejaVu Sans Mono", size: 8.6pt)
#show link: set text(fill: rgb("#1a3d7c"))
#show cite: set text(fill: rgb("#1a3d7c"))
#show bibliography: set text(size: 8.6pt)
#show bibliography: set par(justify: false, first-line-indent: 0pt, hanging-indent: 0.5in)
#set heading(numbering: "1.1")
#show heading: set text(fill: black)
#show heading.where(level: 1): it => block(above: 1.2em, below: 0.6em)[#set text(size: 12pt, weight: "bold"); #it]
#set table.hline(stroke: 0.5pt)
#show table: it => box(stroke: (top: 0.9pt, bottom: 0.9pt), it)
#show table: set text(size: 8.8pt)
#show table: set par(justify: false)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.caption: set text(size: 9.3pt)
#show figure.caption: set par(justify: true, first-line-indent: 0pt)
#show figure.caption: it => context [#strong[#it.supplement~#it.counter.display(it.numbering).] #it.body]
#set figure(gap: 0.7em)
#show figure: set block(above: 1.1em, below: 1.1em)
#set list(indent: 0.9em, body-indent: 0.5em)
#set page(
  paper: "us-letter",
  margin: (x: 0.95in, top: 0.8in, bottom: 0.8in),
  header: context { if counter(page).get().first() > 1 [
    #set text(size: 8.5pt, fill: rgb("#555555"))
    #smallcaps[R. Kesseku] #h(1fr) #emph[Disaster Situation Reports from Agents You Can Audit]
    #v(-0.55em) #line(length: 100%, stroke: 0.4pt + rgb("#999999"))
  ] },
  footer: context {
    set text(size: 8.5pt)
    if counter(page).get().first() == 1 {
      line(length: 28%, stroke: 0.4pt + rgb("#999999"))
      v(-0.4em)
      text(fill: rgb("#444444"))[Code, results and reproduction steps: #link("https://github.com/rkesseku/disaster-sitrep-agents")[github.com/rkesseku/disaster-sitrep-agents]]
      v(-0.1em)
    }
    align(center, counter(page).display("1"))
  },
)
#let keyresults(body) = block(breakable: false, width: 100%, inset: (x: 10pt, y: 8pt), stroke: (top: 0.6pt, bottom: 0.6pt), above: 1em, below: 1.1em)[
  #set text(size: 9.6pt)
  #set par(first-line-indent: 0pt, justify: false)
  #text(weight: "bold", size: 9.6pt)[Key results] \
  #body
]

#align(center)[
  #set par(justify: false, first-line-indent: 0pt)
  #text(size: 16.5pt, weight: "bold")[Disaster Situation Reports from Agents You Can Audit]
  #v(0.3em)
  #text(size: 11.5pt, style: "italic")[A multi-agent system on LangGraph and the Model Context Protocol, tested against a single agent on thirteen real disasters]
  #v(0.7em)
  #text(size: 11pt)[Reagan Kesseku, Ph.D.]
  #v(0.4em)
  #text(size: 9.5pt)[#emph[Keywords:] multi-agent systems, tool use, Model Context Protocol, faithfulness, reliability, emergency management]
]
#v(0.4em)

#block(inset: (x: 0.4in))[
  #set par(first-line-indent: 0pt)
  #set text(size: 10pt)
  #align(center)[#text(weight: "bold")[Abstract]]
  An emergency manager who reads an automated situation report needs to know where each number came from. I built a multi-agent system that writes cited reports from live public data on weather warnings, wildfires, earthquakes and population, and checks every number against the tool call it cites before the report is returned. On 52 questions about 13 US disasters, tools lifted short-answer accuracy from 3% to 97%. The multi-agent system matched a single tool-using agent within chance on accuracy and report coverage, used 45% fewer tokens, and was the only system whose reports were fully traceable every time. With 30% of tool calls failing, retries kept every report unchanged, and turning them off cut report coverage from 64% to 41%.
]

= The problem

In the first hours of a disaster, an operations center pulls together active warnings, fire and earthquake reports and the number of people nearby, then writes a short situation report. A language model with tools can draft that report in seconds, but a fluent report with one invented number is worse than no report. So the questions are whether agents get the facts right, whether a reader can check each fact, and what happens when a data source fails or the token budget runs out.

= What I built

*Tools.* Four MCP servers @anthropic2024mcp wrap public sources that need no API key. The alerts server reads archived National Weather Service products from the Iowa Environmental Mesonet @iem_vtec and adds BM25 retrieval @robertson2009bm25 over warning text. The others read the NIFC wildfire incident feed @nifc_wfigs, the USGS earthquake catalog @usgs2017comcat and Census 2023 county estimates @census2024pep. Every response is cached on disk, so a run can be replayed exactly.

*Agents.* A LangGraph @langgraph graph runs a planner, then specialists in parallel, then a writer. Each specialist sees only its own servers. Every tool call gets an id and lands in an audit log with its arguments, attempts, latency and a hash of the result. The writer must cite an id after every fact.

*Checker and guardrail.* A deterministic checker pulls every number out of the draft and looks for it in the outputs of the calls it cites, allowing for rounding. Like FActScore @min2023factscore it scores atomic facts, but it needs no model to do so. A draft with untraceable numbers gets one repair pass. Sentences that still fail are removed.

*Controls.* Transient tool failures are retried up to three times, and errors caused by bad arguments go back to the agent. A failed model call falls back to a smaller model. One token budget covers the run, and when it runs out the writer is replaced by a model-free digest of the evidence. The planner and writer use `gpt-oss-120b` and the specialists use `gpt-oss-20b` @openai2025gptoss.

= How it was tested

The 13 events are five wildfires, four earthquakes and four storms from 2014 to 2025. Each has three short questions with gold answers computed from the sources, such as the county population or the number of Tornado Warnings issued, plus one situation report scored by recall of three gold facts. The baselines are the same model with no tools and a single ReAct agent @yao2023react with every tool. Reliability runs inject a simulated HTTP 503 into 30% of tool attempts, with and without retries, and cut the budget from 24,000 to 3,000 tokens. Intervals are 95% bootstrap intervals over questions @efron1993bootstrap, paired by question when comparing systems.

#figure(
  table(
    columns: (2.3fr, 1fr, 1fr, 1fr),
    align: (left, right, right, right),
    stroke: none,
    table.header([], [*No tools*], [*Single agent*], [*Multi-agent*]),
    table.hline(),
    [Short answers correct], [3%], [100%], [97%],
    [Key facts in situation reports], [15%], [72%], [64%],
    [Reports fully traceable to tool calls], [17%], [98%], [100%],
    [Untraceable numbers per answer], [3.9], [0.02], [0],
    [Tokens per question], [302], [4,464], [2,476],
  ),
  caption: [Results on 52 items (39 short questions and 13 situation reports) for 13 disasters.],
)

#keyresults[
- Tools added *95 points* of short-answer accuracy (95% interval 87 to 100).
- Multi-agent against single agent: accuracy *3 points lower* (interval −8 to 0), report coverage *8 points lower* (−21 to +3), *45% fewer tokens*.
- Under 30% tool faults, retries left every report unchanged. Without retries, coverage fell by *23 points* (8 to 41).
- With a 3,000-token budget, all 13 reports fell back to the digest and still returned cited facts (38% coverage).
]

#figure(
  image("../figures/systems.png", width: 100%),
  caption: [Short-answer accuracy, key-fact recall in situation reports and the share of numbers traceable to a cited tool call, with 95% bootstrap intervals.],
)

= What the result means

Splitting the work across specialists did not make the answers more accurate. It made them cheaper and easier to audit. Each specialist carries only its own tool schemas and evidence, so the multi-agent system spent about half the tokens of one agent holding every tool. The checker, not the number of agents, is what made every report traceable. The single agent wrote one report with a figure that appears in no tool output, and nothing stopped it.

The benchmark also caught a tool design flaw. In the first run, neither agent could count warnings of one type, because the alerts tools returned a total and a list that is shortened before the model sees it. Both agents mostly reported the data as unavailable, though the single agent guessed twice and was wrong both times. The tools now return a count per warning type, and every condition was rerun. Both of the multi-agent system's remaining misses come from the small specialist model guessing coordinates instead of looking up the county first. Requiring that lookup in code is the next fix.

= Limitations

Thirteen events and 52 items give wide intervals, so small differences between the two agents are not resolved. Gold answers come from the same sources the tools read, so the benchmark tests retrieval and reporting, not whether the sources are right. Fire sizes are final reported sizes rather than sizes at the "as of" time, and population exposure is counted by whole counties. The checker tests numbers, not meaning, so a traceable number can still sit in a misleading sentence. Results are for two open-weight models at temperature 0 and will differ for other models.

#{
  // Typst's APA style leaves an empty month slot, "(2024,).", on year-only web, data set and paper entries
  show ",).": ")."
  bibliography("references.bib", style: "apa.csl", title: "References")
}
