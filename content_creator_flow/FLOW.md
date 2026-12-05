# How the flow works

This describes `ContentFlow` in `src/content_creater_flow/flows/content_flow.py`, the engine that turns a topic into a script, a storyboard and a YouTube package.

## The graph

```
plan_content
     |
research_step        three specialists at the same time (threads, inside this one node)
     |
factcheck_step       reads the brief, sends doubtful claims back (up to ENGINE_FACTCHECK_ROUNDS)
     |
script_step
     |
storyboard_step
     |
packaging_step
     |
save_content         writes script.md, storyboard.json, youtube_package.md
```

The diagram from `uv run engine_plot` shows this chain. The parallel researchers and the send-back loop are inside the `research_step` and `factcheck_step` nodes, so they do not appear as separate boxes.

## What changed from the old flow

Old: `research_step -> script_step -> storyboard_step -> packaging_step`, one agent per step, no checks, no web.

| Change | Where |
|---|---|
| Research is a team of three specialists (subject, data, myths) running in parallel | `research_step`, `_run_specialists` |
| New `factcheck_step` after research; it can send claims back to the specialist who wrote them | `factcheck_step` |
| Plain-code checks after each agent, with a bounded revise loop (`ENGINE_MAX_REVISIONS`) | `_run_attempts`, `checks.py` |
| Web tools for researchers (`web_search`, `read_web_page`), with a budget per agent | `_web`, `tools/` |
| `sources.json` records what was searched and read | `_write_sources` |
| Every step saves a checkpoint, so a failed job resumes where it stopped | `_load_checkpoints`, `_is_done` |
| Progress reported per step, to the dashboard through the backend | `_progress`, `services/progress.py` |
| LLM through the claude-gateway (`LLM_BASE_URL`, `LLM_MODEL=openai/sonnet`) | `llm/factory.py` |

## Step by step

### plan_content
Reads the job payload (`job_id`, `topic`, `audience`, `duration_minutes`, `notes`, `output_dir`), creates an in-memory runtime if the backend did not pass one, and loads any checkpoints saved by an earlier attempt.

### research_step
1. If `research` is already done (progress and checkpoint), skip.
2. Run the three specialists in a `ThreadPoolExecutor`. Each has its own web session and budget (5 searches, 4 page reads).
3. Each specialist's text is checked: every URL it cites must be one it actually opened (`check_sources`). A failed check triggers a revision, up to `ENGINE_MAX_REVISIONS`.
4. Sections are saved as `research_topic`, `research_data`, `research_myths`, then merged into one brief (`research` checkpoint).

### factcheck_step
1. Skipped if `ENGINE_FACTCHECK_ROUNDS=0`.
2. The fact-checker reads the brief and returns a `FactCheck`: a list of claims, each `supported` or not.
3. Claims that are not supported are grouped by section and sent back, with notes, to the specialist who wrote that section. Only those specialists run again.
4. After the last round, anything still doubtful is listed under "Unverified" in the final brief (`factcheck` checkpoint).

### script_step, storyboard_step, packaging_step
One agent each, through `_crew_step`. The output is checked (length against the target duration, storyboard shape, and so on) and revised if needed. The storyboard answer is a structured model, not text.

### save_content
Writes the files to the job's `output_dir`. Approval, voiceover and video are not the flow's job; the backend runs the media app afterwards.

## Resume and progress

Each step saves its accepted output through `runtime.checkpoints`. Run the flow again for the same job and finished steps are skipped. Progress lines (including "Sending 2 claim(s) back to: Data") go through `runtime.progress`, which the backend backs with the database.

## Settings

| Variable | Effect |
|---|---|
| `ENGINE_TOOLS` | `auto`, `on`, `off`. Auto means web tools unless the provider is `claude_cli`. |
| `ENGINE_FACTCHECK_ROUNDS` | Send-back rounds, default 1, 0 turns the fact-check off, max 3. |
| `ENGINE_MAX_REVISIONS` | Revisions per agent after a failed check, default 2, max 5. |
| `SEARCH_PROVIDER`, `TAVILY_API_KEY` | DuckDuckGo by default, Tavily optional. |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Point the engine at the gateway. |
