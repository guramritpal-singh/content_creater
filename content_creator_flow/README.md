# Content Creator Engine

The agentic part: CrewAI agents (research, script, storyboard, packaging) running on Claude. A topic goes in;
a researched script, a storyboard (one entry per scene) and a title, description and tags come out. That is all
it does, which keeps it lean. Turning the storyboard into a voiceover and a video is the
[media app](../content_creator_media)'s job, and the [backend](../content_creator_backend) runs the two in order.

```
src/content_creater_flow/
├── flows/      the CrewAI Flow: the four steps in order, with checkpoints
├── crews/      the agents and tasks (config/agents.yaml and tasks.yaml)
├── llm/        picks the Anthropic API or the local Claude Code CLI
├── checks.py   plain-code checks on what the agents write (length, scenes, title, cited links)
├── tools/      web search, a safe page reader and the research session the researcher uses
├── services/   step labels and stop requests
├── ports.py    what the engine needs from whoever runs it: step progress and checkpoints
├── logs/       per-job logging
├── models/     Scene and Storyboard, the agents' structured output
├── testing.py  a stand-in for the paid agent calls, shared by the engine's and the backend's tests
└── main.py     `uv run engine`: run the flow on its own
tests/          the engine's own tests: no database, no web stack, no media libraries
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

The flow reports each step and saves each step's output through two small interfaces in `ports.py`:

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

### Checking and revising

After each step the flow checks the result with plain code, no model involved: the script's length against the
requested duration; the storyboard's scene numbers, missing narration, visual direction and keywords, total
duration and how much of the script it covers; the package's title length and tag count. If something fails,
the agent gets the problems and its own earlier attempt and tries again, up to `ENGINE_MAX_REVISIONS` times
(default 2, `0` turns it off, at most 5). Only the accepted version is saved as the checkpoint. The step's
progress line shows "Revision 1 of 2: ..." while this happens, and "Accepted with N issue(s) left" if the last
attempt still fails.

### Web research

When the researcher can use tools it gets two: `web_search` and `read_web_page`.

| Setting | Meaning |
|---|---|
| `ENGINE_TOOLS` | `auto` (default): tools only with `ANTHROPIC_API_KEY`, because through the Claude Code login the model calls tools through a fragile text loop. `on` or `off` forces it. |
| `SEARCH_PROVIDER` | `auto` (default), `duckduckgo` (no key; can be rate limited) or `tavily` |
| `TAVILY_API_KEY` | with a key, `auto` searches with Tavily, which is built for agents |

Limits and safety: 8 searches and 6 page reads per research step, and at most 16 rounds for the agent. Pages are
read only if they are public `http`/`https` addresses on the standard ports. Localhost, private networks and
cloud metadata addresses are refused, every redirect is checked again, and downloads are limited in size and
time. Text from the web is handed to the agent marked as untrusted information. One gap remains: a site could
change its DNS answer between the safety check and the connection.

What you get: the brief ends with a `## Sources` list of the pages that were read, `sources.json` (the queries
and pages) is saved next to the script, and the research step's progress line shows each search and page as it
happens. Web addresses in the brief that did not come from the agent's searches are treated as made up and sent
back for revision. A brief written without any search says "No web research was done".
