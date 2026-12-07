# Content Creator Engine

The agentic part: CrewAI agents (a producer, a research team, a fact-checker, a scriptwriter, a scene director, a packager, a thumbnail designer and a reviewer) running on Claude. A topic goes in;
a researched script, a storyboard (one entry per scene), a title, description and tags, and a thumbnail concept come out. That is all
it does, which keeps it lean. Turning the storyboard into a voiceover and a video is the
[media app](../content_creator_media)'s job, and the [backend](../content_creator_backend) runs the two in order.

```
src/content_creater_flow/
├── flows/        the workflow
│   ├── content_flow.py   the graph: plan, research, fact-check, script, storyboard + packaging + thumbnail, review, save
│   ├── research_team.py  puts the researchers' sections, sources and doubtful claims together
│   └── checks.py         plain-code checks on what the agents write (length, scenes, title, cited links)
├── crews/        the agents and tasks (config/agents.yaml and tasks.yaml)
├── models/       the agents' structured answers: storyboard, fact-check, plan, review
├── tools/        web search, a safe page reader and the research session the researchers use
├── llm/          picks the gateway, the Anthropic API or the local Claude Code CLI
├── runtime/      what a host plugs in
│   ├── ports.py          step progress and checkpoints (and in-memory versions)
│   ├── steps.py          the engine's steps and their labels
│   └── cancel.py         stop requests
├── logs/         per-job logging
├── settings.py   the engine's settings, read from the environment
├── testing.py    a stand-in for the paid agent calls, shared by the engine's and the backend's tests
└── main.py       `uv run engine`: run the flow on its own
tests/            the engine's own tests: no database, no web stack, no media libraries
```

Its dependencies are CrewAI and a few small libraries for the research tools (`ddgs`, `httpx`, `beautifulsoup4`).

## Using it

Install from the repo root (`uv sync`), then:

```bash
uv run engine '{"topic": "Why the sky is blue", "audience": "kids", "duration_minutes": 2}'
uv run engine_plot          # an HTML diagram of the flow
uv run pytest               # from this folder: the engine's tests
```

`engine` runs the flow with progress and checkpoints kept in memory and writes `script.md`, `storyboard.json`
and `youtube_package.md` to `output/engine/<id>/`. To make the audio and video from that storyboard:
`uv run media output/engine/<id>/storyboard.json`.

## How a host plugs in

The flow reports each step and saves each step's output through two small interfaces in `runtime/ports.py`:

- `ProgressSink`: `status`, `is_done`, `start`, `done`, `skip` for a job's steps
- `CheckpointStore`: `get` and `save` a step's output

```python
ContentFlow(runtime=Runtime(progress=my_progress_factory, checkpoints=my_store)).kickoff(...)
```

With no runtime the flow uses in-memory ones. The backend passes database-backed ones, so a failed job resumes
from its last finished step.

## Configuration

With no `ANTHROPIC_API_KEY` the agents use your logged-in Claude Code CLI. Put keys in this folder's own `.env` (see
`.env.example`); `uv run engine` reads that file and no other, and the engine never reads a `.env` when it is
used as a library. The agents and prompts are in `src/content_creater_flow/crews/content_crew/config/`.

### Using a gateway (claude-gateway)

An OpenAI-compatible server in front of Claude, such as the `claude-gateway` project, gives the researcher web tools
on your Claude subscription, with no Anthropic API key. The gateway turns the engine's tool calls into a JSON
protocol for `claude -p`. Start it, then in `.env`:

```
LLM_BASE_URL=http://127.0.0.1:4000/v1
LLM_MODEL=openai/sonnet        # any name after openai/; the gateway answers with its own Claude model
LLM_API_KEY=anything           # or the gateway's PROXY_API_KEY
```

The model name after `openai/` can be anything (the gateway ignores it). The engine names the provider to CrewAI
itself, because CrewAI otherwise judges tool support by the name: a name it does not know, such as a bare
`claude-sonnet-5-5`, would get no tools, and the gateway's JSON tool call would come back as the final answer.
Tested with the gateway's stand-in CLI only: how a real Claude follows the protocol, how slow each call is
(one CLI process per call), and the structured storyboard step (the gateway ignores `response_format`) are untested.

### The research team and the fact-check

The research step is run by three specialists **at the same time**, each on their own part, so it takes about as
long as one of them:

| Agent | Part of the brief | What they look for |
|---|---|---|
| Subject Researcher (`topic_researcher`) | Subject research | how and why it works: the mechanism, context, a good analogy |
| Data Researcher (`data_researcher`) | Data and facts | numbers, dates and records, each with a named source |
| Myth Buster (`myth_buster`) | Myths and audience questions | what viewers get wrong, and what they ask |

Their sections are put together (in code, no extra model call) into one brief, with a `## Sources` list. Each
section is also saved on its own. Each specialist has its own search budget (5 searches, 4 page reads), and they
share one `sources.json`.

Then the **fact-check** step runs. The Fact Checker (`fact_checker`) reads the whole brief, picks the claims that
matter (at most 12), and marks each one `supported`, `unsupported` or `wrong`, with the section it came from and a
fix. With web tools on, it can search to check them.
- Claims that are not supported are sent back to the specialist who wrote them, with the problem and their own
  earlier text, and only those specialists run again. Then the fact-checker looks once more.
- `ENGINE_FACTCHECK_ROUNDS` sets how many times this can happen (default 1; `0` turns the whole step off and it
  shows as skipped; at most 3).
- Claims still doubtful at the end are not deleted: they are listed under `## Unverified: do not state these as
  fact`, so the scriptwriter leaves them out.
- If the fact-checker's answer cannot be read, the job goes on and the step says the research was not checked.
- Jobs started before this existed have no saved parts, so their fact-check is skipped with a message.

The cost is more model calls than one researcher: three in parallel, one fact-check, and one more call per
specialist for each send-back. The parallel calls need a connection that can handle them (each call through the
gateway starts its own `claude` process).

### The producer, the production team and the reviewer

See [FLOW.md](FLOW.md) for the whole flow. Three more parts sit around the research:

- **Producer** (`ENGINE_PRODUCER`, on by default). First it plans: which of the three researchers this video needs
  (at least one) and a short focus for each, and whether a fact-check is worth running. Later it reads the reviewer's
  findings and decides what to send back, leaving out taste and what is not worth the cost. With it off, the whole
  team always works and every finding is sent back to the piece it names.
- **Production team.** After the script, the storyboard, the packaging and the thumbnail (`thumbnail_designer`) are made
  at the same time. The packaging works from the script alone, so its chapter times are estimates.
- **Reviewer** (`ENGINE_REVIEW_ROUNDS`, default 1; `0` turns it off, at most `3`). It reads the script, scenes, title and
  thumbnail together and reports real problems, each naming the piece to change ("scene 4 has nothing to show").
  The pieces the producer sends back are redone with the instruction as revision notes. A new script means the
  storyboard, packaging and thumbnail are made again from it. What is still wrong afterwards is listed in `review.md`.

These add model calls: one for the plan, one for the thumbnail, one for each review, one for each decision, plus the
redone pieces. A job is therefore slower and costs more than before; turn the producer or the review off to trim it.

### Checking and revising

After each step the flow checks the result with plain code, no model involved: the script's length against the
requested duration; the storyboard's scene numbers, missing narration, visual direction and keywords, total
duration and how much of the script it covers; the package's title length and tag count. If something fails,
the agent gets the problems and its own earlier attempt and tries again, up to `ENGINE_MAX_REVISIONS` times
(default 2, `0` turns it off, at most 5). Only the accepted version is saved as the checkpoint. The step's
progress line shows "Revision 1 of 2: ..." while this happens, and "Accepted with N issue(s) left" if the last
attempt still fails.

### Web research

When tools are on, the three researchers and the fact-checker each get two: `web_search` and `read_web_page`.

| Setting | Meaning |
|---|---|
| `ENGINE_TOOLS` | `auto` (default): tools only with `ANTHROPIC_API_KEY`, because through the Claude Code login the model calls tools through a fragile text loop. `on` or `off` forces it. |
| `ENGINE_FACTCHECK_ROUNDS` | `1` (default) sends doubtful claims back once; `0` turns the fact-check off; at most `3` |
| `SEARCH_PROVIDER` | `auto` (default), `duckduckgo` (no key; can be rate limited) or `tavily` |
| `TAVILY_API_KEY` | with a key, `auto` searches with Tavily, which is built for agents |

Limits and safety: each researcher gets 5 searches and 4 page reads, the fact-checker 6 and 5, and at most 16 rounds per agent. Pages are
read only if they are public `http`/`https` addresses on the standard ports. Localhost, private networks and
cloud metadata addresses are refused, every redirect is checked again, and downloads are limited in size and
time. Text from the web is handed to the agent marked as untrusted information. One gap remains: a site could
change its DNS answer between the safety check and the connection.

What you get: the brief ends with a `## Sources` list of the pages that were read, `sources.json` (the queries
and pages) is saved next to the script, and the research step's progress line shows each search and page as it
happens. Web addresses in the brief that did not come from the agent's searches are treated as made up and sent
back for revision. A brief written without any search says "No web research was done".
