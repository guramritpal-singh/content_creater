# How the flow works

This describes `ContentFlow` in `src/content_creater_flow/flows/content_flow.py`, the engine that turns a topic into a script, a storyboard and a YouTube package.

## The graph

```
plan_content         reads the job
     |
producer_step        the producer picks the researchers and their focus
     |
research_step        the chosen researchers at the same time (threads, inside this one node)
     |
factcheck_step       reads the brief, sends doubtful claims back (up to ENGINE_FACTCHECK_ROUNDS)
     |
script_step
     |
produce_step         storyboard, packaging and thumbnail at the same time (threads, inside this node)
     |
crosscheck_step      reviewer reads everything, producer decides what to send back, those pieces are redone
     |
save_content         writes script.md, storyboard.json, youtube_package.md, thumbnail_concept.md, review.md
```

The diagram from `uv run engine_plot` shows this chain. The parallel agents and the send-back loops are inside the `research_step`, `factcheck_step`, `produce_step` and `crosscheck_step` nodes, so they do not appear as separate boxes.

## What changed from the old flow

Old: `research_step -> script_step -> storyboard_step -> packaging_step`, one agent per step, no checks, no web.

| Change | Where |
|---|---|
| A producer plans the research and decides what the review sends back | `producer_step`, `_decide` |
| Research is a team of up to three specialists (subject, data, myths) running in parallel | `research_step`, `_run_specialists` |
| Storyboard, packaging and a new thumbnail agent run in parallel after the script | `produce_step`, `_make` |
| A reviewer cross-checks script, scenes, title and thumbnail; pieces are sent back | `crosscheck_step`, `_send_back` |
| New `factcheck_step` after research; it can send claims back to the specialist who wrote them | `factcheck_step` |
| Plain-code checks after each agent, with a bounded revise loop (`ENGINE_MAX_REVISIONS`) | `_run_attempts`, `flows/checks.py` |
| Web tools for researchers (`web_search`, `read_web_page`), with a budget per agent | `_web`, `tools/` |
| `sources.json` records what was searched and read | `_write_sources` |
| Every step saves a checkpoint, so a failed job resumes where it stopped | `_load_checkpoints`, `_is_done` |
| Progress reported per step, to the dashboard through the backend | `_progress`, `runtime/steps.py` |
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

### producer_step
Skipped when `ENGINE_PRODUCER=off`. Otherwise the producer returns a `Plan`: the researchers to use (each with a focus that is given to them as `{direction}`), and whether a fact-check is worth running. An unreadable plan means the whole team works. The plan is saved (`plan` checkpoint) and restored on resume.

### script_step
One agent, through `_crew_step`. The output is checked (length against the target duration) and revised if needed.

### produce_step
The storyboard, packaging and thumbnail agents all work from the script, so they run at the same time. Each is checked and revised on its own. The packaging no longer sees the storyboard, so its chapter times are estimates. The storyboard answer is a structured model, not text.

### crosscheck_step
Skipped when `ENGINE_REVIEW_ROUNDS=0`.
1. The reviewer reads script, storyboard, packaging and thumbnail and returns a `Review`: problems, each naming the piece to change.
2. The producer reads them and returns a `Decision`: which pieces to send back and the instruction for each. Nothing sent back means ship it. With the producer off, every problem goes back to its piece.
3. Those pieces are redone with the instruction as revision notes. If the script is sent back, the storyboard, packaging and thumbnail are made again from the new script.
4. After the last round, what is still wrong is written to `review.md`.

### save_content
Writes the files to the job's `output_dir`. Approval, voiceover and video are not the flow's job; the backend runs the media app afterwards.

## Resume and progress

Each step saves its accepted output through `runtime.checkpoints`. Run the flow again for the same job and finished steps are skipped. Progress lines (including "Sending 2 claim(s) back to: Data") go through `runtime.progress`, which the backend backs with the database.

## Settings

| Variable | Effect |
|---|---|
| `ENGINE_TOOLS` | `auto`, `on`, `off`. Auto means web tools unless the provider is `claude_cli`. |
| `ENGINE_FACTCHECK_ROUNDS` | Send-back rounds, default 1, 0 turns the fact-check off, max 3. |
| `ENGINE_REVIEW_ROUNDS` | Review rounds, default 1, 0 turns the review off, max 3. |
| `ENGINE_PRODUCER` | `on` (default) or `off`. Off, the whole team works and every finding is sent back. |
| `ENGINE_MAX_REVISIONS` | Revisions per agent after a failed check, default 2, max 5. |
| `SEARCH_PROVIDER`, `TAVILY_API_KEY` | DuckDuckGo by default, Tavily optional. |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Point the engine at the gateway. |
