# Content Flow API

REST API for starting and tracking YouTube content jobs. A job runs the full pipeline: research, fact-check, script, storyboard, packaging, then optional voiceover and video.

- **Source:** `src/content_creater_backend/api/` (`routes.py` and the other routers for the endpoints, `../jobs/` for the job logic, `security.py` for auth)
- **Start:** `uv run serve` (default `http://127.0.0.1:8000`)
- **Interactive docs:** `GET /docs` (Swagger UI) and `GET /openapi.json`
- **Format:** JSON requests and responses, except file downloads.

## Configuration

Set in `.env` or the environment.

| Variable | Default | Purpose |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address |
| `PORT` | `8000` | Port |
| `API_KEY` | _(unset)_ | If set, every endpoint except `/health` requires the `X-API-Key` header |
| `MAX_CONCURRENT_JOBS` | `1` | Jobs run at once; the rest wait as `queued` |
| `DATABASE_URL` | local SQLite file `output/content_flow.db` | Where jobs, steps and checkpoints are stored. Accepts a Spring-style JDBC string (`jdbc:sqlserver://host:1433;databaseName=...;user=...;password=...;trustServerCertificate=true;`) or a SQLAlchemy URL. See [Database](#database) |
| `ODBC_DRIVER` | newest installed "ODBC Driver N for SQL Server" | Override the SQL Server ODBC driver name |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. `DEBUG` adds per-scene progress details and the ffmpeg commands. See [Logging](#logging) |
| `LOG_MAX_BYTES` | `5000000` | Largest a single job's `job.log` may grow; after that it stops with a note |
| `JOBS_DIR` | `output/jobs` | Where each job's generated files (audio, video, markdown) are stored |
| `PIPELINE_CONFIG` | `content_creator_media/src/content_creator_media/config/pipeline.yaml` | Path to the voiceover and video settings file. See [Pipeline settings](#pipeline-settings-pipelineyaml) |
| `LLM_PROVIDER` | `auto` | `anthropic` (API key) or `claude_cli` (your logged-in Claude Code, no API key). `auto` uses the API when `ANTHROPIC_API_KEY` is set, otherwise the `claude` CLI |
| `ANTHROPIC_API_KEY` | _(optional)_ | Claude API key. Not needed if you use the `claude_cli` provider |
| `CLAUDE_CLI_PATH` | _(auto-detected)_ | Full path to the `claude` executable if it is not on `PATH` |
| `ELEVENLABS_API_KEY` | _(optional)_ | Voiceover; skipped if unset |
| `ELEVENLABS_VOICE_ID` | `21m00Tcm4TlvDq8ikWAM` ("Rachel") | Voice used for the voiceover step. A `voice_id` written in `pipeline.yaml` wins over this |
| `ELEVENLABS_MODEL` | `eleven_multilingual_v2` | ElevenLabs model. A `model` written in `pipeline.yaml` wins over this |
| `PEXELS_API_KEY` | _(optional)_ | Pexels stock footage. Pexels has paused issuing new keys at times; existing keys keep working |
| `PIXABAY_API_KEY` | _(optional)_ | Pixabay stock footage, an alternative to Pexels. Free key from pixabay.com; it is sent as a `key` query parameter and is stripped from error messages and logs |
| `FAL_KEY` | _(optional)_ | fal.ai key, for `visuals: ai_image` / `ai_video` when `visuals.provider` is `fal` (the default) |
| `REPLICATE_API_TOKEN` | _(optional)_ | Replicate token, when `visuals.provider` is `replicate` |
| `LLM_MODEL` | `anthropic/claude-sonnet-5-5` (API), `sonnet` (CLI) | Override the model. With the CLI provider use an alias such as `sonnet` or `opus`, or a full model name |

## Pipeline settings (`pipeline.yaml`)

The voiceover and video steps are plain code, not AI agents, so they are not in `agents.yaml` or `tasks.yaml` (those are only prompts for Claude). Their settings are in the media app, in **`content_creator_media/src/content_creator_media/config/pipeline.yaml`**. The shipped values are the defaults, so the file changes nothing until you edit it. API keys are not set here; they stay in `.env`.

| Section | Settings |
|---|---|
| `voiceover` | `voice_id`, `model`, `stability`, `similarity_boost`, `style`, `speed`, `use_speaker_boost`. A value left `null` is not sent, and ElevenLabs uses its own default. |
| `video` | `width`, `height` (even numbers), `fps`, `background_color`, `stock_footage` (turn Pexels off even if a key is set), `footage_brightness`, `scene_padding_seconds`, `encoder_preset`, `quality_crf` |
| `video.caption` | `enabled`, `font_size`, `font_path`, `max_chars_per_line`, `text_color`, `band_color`, `band_opacity`, `position` (`bottom`, `center` or `top`), `margin` |
| `visuals` | `default` (`plain`, `stock`, `own`, `ai_image`, `ai_video`; shipped as `plain`), `stock_source` (`auto`, `pexels` or `pixabay`; `auto` uses Pexels when its key is set, otherwise Pixabay), `footage_folder`, `provider` (`fal` or `replicate`), `style` (appended to every picture prompt), `fallback` (`stock`, `plain` or `fail`), `max_ai_scenes`, `image_motion` (`ken_burns` or `none`), `timeout_seconds`, `concurrency` |
| `visuals.fal` / `visuals.replicate` | `image_model`, `image_input`, `video_model`, `video_input`: the model to run and extra input passed to it as-is |

**Media layer.** Audio, visuals and video assembly live in the media app (`content_creator_media`), behind one orchestrator (`studio.py`). Visuals are provider based: stock footage (Pexels), fal.ai and Replicate each take a scene and return a picture or clip, saved in `visuals/` with a `manifest.json`. AI pictures get a slow zoom so they are not frozen on screen; clips are looped to the narration. The model names and inputs in `pipeline.yaml` are starting points: check them against the provider's current model list before relying on them, especially the video models. The fal.ai and Replicate adapters follow the services' documented REST APIs and are covered by tests against a faked network, but have not been run against the live services.

How it behaves:

- **No restart needed.** The file is read at the start of each job and each resume, so an edit applies to the next run.
- **Precedence for voice and model:** a value in `pipeline.yaml`, then `ELEVENLABS_VOICE_ID` / `ELEVENLABS_MODEL` in `.env`, then the built-in default.
- **Mistakes are caught early.** Every value is range-checked and unknown names are rejected (so `fpss: 30` is an error, not ignored). A bad file fails the job at the voiceover or video step, before any paid call, with a message naming the setting, for example `pipeline.yaml: video.fps: Input should be less than or equal to 60`. Fix the file and [resume](#post-jobsidresume) the job.
- **Dashboard overrides.** The `visuals` section can also be changed from the dashboard's Settings page. Those values are saved in the database (table `app_settings`) and laid over the file, key by key; `pipeline.yaml` itself is never rewritten. A model's `*_input` dict is replaced whole, not merged. Reset on the page (or `DELETE /settings/pipeline/visuals`) deletes the saved values so the file applies again. See [Settings](#settings).
- **Missing file** means all defaults. Use `PIPELINE_CONFIG` to keep the file somewhere else.

## Authentication

If `API_KEY` is set on the server, send it on every request except `/health`:

```
X-API-Key: <your key>
```

A missing or wrong key returns `401`. If `API_KEY` is not set, the API is open, so only expose it on localhost.

## Job lifecycle

```
                                  ┌─► completed
queued ─► running ─┬─ (no approval)┘
                   │
                   └─ (a pause) ─► awaiting_approval ─┬─ approve ─► running ─► completed (or the next pause)
                                                      ├─ reject ──► rejected      (draft pause only)
                                                      └─ finish ──► completed     (audio pause only)
                 any running phase can end in ─► failed ── resume ─► queued ─► running ─► ...
```

- `queued`: accepted, waiting for a free worker.
- `running`: the pipeline is executing. A full run takes a few minutes.
- `awaiting_approval`: the job is paused for you at one of two places, and `awaiting_step` on the job says which. It stays paused until you act, and survives a server restart.
  - `review` (needs `require_approval`): the **draft** (script, storyboard, title/description) is ready, before any paid voiceover or video. Call `approve` to continue or `reject` to stop.
  - `audio_review` (needs `require_video_approval`): the **voiceover** is done and the video has not started. Call `approve` to render the video, or `finish` to stop with just the audio.
- `completed`: finished; output files are available. This includes a job you finished with audio only, which has no video.
- `cancelled`: you stopped the job with [`POST /jobs/{id}/stop`](#post-jobsidstop). Everything it had finished is kept, no error is recorded, and it can be [resumed](#post-jobsidresume) like a failed job.
- `rejected`: you rejected the draft. The script and storyboard files remain; voiceover and video were never run.
- `failed`: see the `error` field. A job also becomes `failed` if the server restarts while it is `queued` or `running`. A failed job can be [resumed](#post-jobsidresume).

Poll `GET /jobs/{id}` until the status is `completed`, `failed`, `cancelled` or `rejected`, or `awaiting_approval` if you asked for approval.

## Step-level progress

`GET /jobs/{id}` (and the `POST /jobs` response) includes a `steps` array, so you can show exactly where a job is:

```json
"steps": [
  { "key": "research",  "label": "Researching the topic", "status": "done",   "detail": null, "attempts": 1,
    "started_at": "2026-11-21T10:05:01+00:00", "finished_at": "2026-11-21T10:05:40+00:00" },
  { "key": "script",    "label": "Writing the script",    "status": "failed", "detail": "ValueError: ...", "attempts": 1,
    "started_at": "2026-11-21T10:05:40+00:00", "finished_at": "2026-11-21T10:05:55+00:00" },
  { "key": "voiceover", "label": "Recording the voiceover", "status": "pending", "detail": null, "attempts": 0,
    "started_at": null, "finished_at": null }
]
```
(shortened; a job lists every planned step: `research`, `factcheck`, `script`, `storyboard`, `packaging`, then `review`, `voiceover`, `video` as applicable.)

- Step `status` is `pending`, `running`, `done`, `skipped` or `failed`.
- `attempts` counts how many times the step has started, so a resumed step shows 2 or more.
- `detail` carries extra info, such as `"Scene 3 of 12"` during voiceover and video, or the failure message.
- The list only contains steps that apply: `review` appears only with `require_approval`, `voiceover` only if `voiceover` is true, `audio_review` only with `require_video_approval` and when both voiceover and video are on, and `visuals` only for the AI modes (`ai_image`, `ai_video`) with `make_video`, and `video` only if `make_video` is true. The order is `review`, `voiceover`, `audio_review`, `visuals`, `video`. Stock footage is fetched inside the `video` step.

## Checkpoints and resume

Each step saves its result when it finishes, so a failure never costs you the steps before it.

- **Draft steps** (`research`, `script`, `storyboard`, `packaging`): the output text is saved to the database the moment the step completes.
- **Voiceover:** each scene's MP3 is saved as soon as it is made. A retry reuses scenes that already exist, so only the missing ones are billed again.
- **Video:** each rendered scene clip is kept, and a retry only renders the scenes that are missing before joining them.

`POST /jobs/{id}/resume` on a `failed` job puts the failed (and any interrupted) steps back to `pending` and runs the job again. Steps already `done` are skipped, and later steps receive the saved outputs of earlier ones. For example, if the voiceover fails after the script was written, a resume starts at the voiceover and makes no new Claude calls. If the job had already been approved, it does not ask for approval again.

## Database

Job state lives in a database; generated files stay on disk under `JOBS_DIR`. Tables are created automatically on startup (only missing tables are created; nothing is altered or dropped).

| Table | Holds |
|---|---|
| `jobs` | One row per job: id, status, topic, the request as JSON, timestamps, error, `resume_count` |
| `job_steps` | One row per step: status, detail, `attempts`, start and finish times |
| `job_artifacts` | The saved output of each draft step (`research`, `script`, `storyboard`, `packaging`) |

`DATABASE_URL` accepts a JDBC SQL Server string, which is converted automatically, e.g. `jdbc:sqlserver://localhost:1433;databaseName=CONTENT_CREATOR;user=admin;password=...;trustServerCertificate=true;`. It requires the Microsoft "ODBC Driver 17 or 18 for SQL Server". Without `DATABASE_URL`, a local SQLite file is used, so the app still runs with no database set up. If the database cannot be reached, the server refuses to start and says why.

---

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/health` | No | Liveness check |
| `GET` | `/pipeline` | Yes | The pipeline: agents, tasks and every step in order (see [Pipeline overview](#get-pipeline)) |
| `POST` | `/brief/chat` | Yes | One turn of the chat that builds a job request (see [Brief chat](#post-briefchat)) |
| `POST` | `/jobs` | Yes | Start a job |
| `GET` | `/jobs` | Yes | List all jobs, newest first |
| `GET` | `/jobs/{id}` | Yes | One job, with its steps and output files |
| `POST` | `/jobs/{id}/approve` | Yes | Approve a draft; voiceover and video then run |
| `POST` | `/jobs/{id}/reject` | Yes | Reject a draft; nothing more is spent |
| `POST` | `/jobs/{id}/finish` | Yes | At the audio review: stop with just the audio |
| `POST` | `/jobs/{id}/resume` | Yes | Resume a failed job from the step that failed |
| `GET` | `/jobs/{id}/files/{path}` | Yes | Download an output file |

### `GET /health`

**200**
```json
{ "status": "ok" }
```

### `GET /pipeline`

Describes the pipeline for display (the dashboard's **Pipeline** page): the agents, their tasks and every step in order. It is read from the real config, `crews/content_crew/config/agents.yaml` and `tasks.yaml`, so it always matches what jobs actually run.

**Response `200`** (shortened)

```json
{
  "llm": { "provider": "claude_cli", "label": "Claude via your Claude Code login", "model": "sonnet" },
  "agents": [
    { "key": "topic_researcher", "role": "Subject Researcher", "goal": "...", "backstory": "...", "tasks": ["research_topic_task"] }
  ],
  "tasks": [
    { "key": "script_task", "step": "script", "agent": "scriptwriter", "description": "...", "expected_output": "...",
      "receives_brief": ["topic", "duration_minutes", "audience", "notes"], "receives_steps": ["research"],
      "produces": "script", "structured_output": false }
  ],
  "pipeline": [
    { "key": "brief", "kind": "input", "label": "Your brief" },
    { "key": "research", "kind": "agent", "label": "Researching the topic", "agent": "topic_researcher", "task": "research_topic_task",
      "team": [ { "agent": "topic_researcher", "task": "research_topic_task" }, { "agent": "data_researcher", "task": "research_data_task" }, { "agent": "myth_buster", "task": "research_myths_task" } ] },
    { "key": "factcheck", "kind": "agent", "label": "Fact-checking the research", "agent": "fact_checker", "task": "factcheck_task" },
    { "key": "review", "kind": "human", "optional": true },
    { "key": "voiceover", "kind": "service", "tool": "ElevenLabs", "optional": true, "settings": { "Voice ID": "...", "Model": "...", "API key": "set" } },
    { "key": "outputs", "kind": "output", "files": ["script.md", "..."] }
  ]
}
```

- `receives_brief` and `receives_steps` are found from the `{placeholders}` in each task's description, so they show exactly what data an agent is given: your brief fields, and the saved output of earlier steps.
- `pipeline` lists every stage in order, including the ones that are not agents (your approval, ElevenLabs, ffmpeg). `kind` is `input`, `agent`, `human`, `service` or `output`.
- Service `settings` report the current configuration, taken from [`pipeline.yaml`](#pipeline-settings-pipelineyaml) (voice, model, video size, captions, whether keys are set), and never include a key.
- `config_files` gives the relative path of `agents.yaml`, `tasks.yaml` and `pipeline.yaml`, so a UI can say where each step is configured.
- `settings_error` is `null`, or a message naming the mistake when `pipeline.yaml` is invalid; the overview then shows the defaults instead of failing.

**Errors:** `401`.

### `POST /brief/chat`

Talk an idea into a complete job request. A short conversation with Claude fills in the topic, audience, length and specifics, and says when the brief is ready. The endpoint is **stateless**: send the whole conversation and the current brief every time, and you get back the reply, the updated brief and a `ready` flag. When `ready` is true, post `brief` to `POST /jobs`.

**Request body**

```json
{
  "messages": [
    { "role": "user", "content": "A video on how vaccines train the immune system, for high schoolers" },
    { "role": "assistant", "content": "Great topic! Is 4 minutes about right?" },
    { "role": "user", "content": "Yes. Keep it upbeat and use a baking analogy." }
  ],
  "brief": { "topic": "", "audience": "", "duration_minutes": 5, "notes": "",
             "voiceover": true, "make_video": true, "require_approval": true,
             "require_video_approval": true }
}
```

- `messages`: 1 to 40 messages with `role` of `user` or `assistant`, each up to 4000 characters. A leading assistant message (such as a greeting) is ignored.
- `brief`: the current draft; optional (defaults to empty). Fields you edit by hand are respected on the next turn.

**Response `200`**

```json
{
  "reply": "Plan locked in: a 4-minute upbeat explainer for high school students. Press Create job when ready.",
  "brief": { "topic": "How Vaccines Train the Immune System", "audience": "high school students",
             "duration_minutes": 4, "notes": "- Upbeat, engaging tone\n- Use a baking analogy",
             "voiceover": true, "make_video": true, "require_approval": true,
             "require_video_approval": true },
  "ready": true
}
```

- `brief.notes` is a **compact running context** (at most about 8 short bullets) that the assistant rewrites on every turn from the whole conversation: key message, tone, vocabulary, pacing, points to cover, analogies, things to avoid, call to action. It merges new information into the existing bullets and keeps wording you edited by hand. The writers receive this text and not the chat, so it is exactly what the job will use.
- `ready` is true only when the topic (3+ characters) and audience are set **and** the user has confirmed the plan. `duration_minutes` is always clamped to 1 to 30.
- `brief` has the same fields as `POST /jobs`, so it can be sent there directly (an empty `audience` becomes "a general audience").
- Each turn is one Claude call (about 5 to 10 seconds), using the same provider as the pipeline.

**Errors:** `401`; `422` (empty or oversized conversation); `502` if the model could not be reached or answered (the `detail` says why).

### `POST /jobs`

Starts a job and returns immediately.

**Request body** (`Content-Type: application/json`)

| Field | Type | Required | Default | Rules |
|---|---|---|---|---|
| `topic` | string | **yes** | | 3 to 300 characters |
| `audience` | string | no | `"a general audience"` | Who the video is for |
| `duration_minutes` | integer | no | `5` | 1 to 30 |
| `notes` | string | no | `""` | Up to 2000 characters of specifics: tone, points to cover, things to avoid, style. Every agent (research, script, storyboard, packaging) is told to follow them |
| `voiceover` | boolean | no | `true` | Generate MP3s with ElevenLabs. Skipped (not an error) if `ELEVENLABS_API_KEY` is unset |
| `make_video` | boolean | no | `true` | Assemble `video/final.mp4`. Without voiceover audio, scenes use their estimated duration and are silent |
| `require_approval` | boolean | no | `false` | Pause after the draft (script, storyboard, title/description) with status `awaiting_approval`, until you call `approve` or `reject`. Ignored if both `voiceover` and `make_video` are false, since there is nothing to approve before |
| `require_video_approval` | boolean | no | `false` | Pause after the voiceover and before the video, so you can listen first. Then call `approve` to render the video, or `finish` to stop with just the audio. Independent of `require_approval`. Ignored unless both `voiceover` and `make_video` are true. If the voiceover is skipped (no ElevenLabs key) there is nothing to hear, so this pause is skipped too |
| `visuals` | string | no | `"default"` | What the video shows behind the narration: `default` (use `visuals.default` from `pipeline.yaml`, normally `plain`), `stock` (Pexels or Pixabay footage), `own` (your own clips, see below), `ai_image` (one AI picture per scene, slowly zoomed), `ai_video` (one AI clip per scene), or `plain` (colour background). AI modes add a `visuals` step and write `visuals/` files plus `visuals/manifest.json` (provider, model, prompt and any fallback note per scene). If the service fails or its key is missing, the scene falls back as set by `visuals.fallback` (`stock`, `plain`, or `fail` to stop the job). No more than `visuals.max_ai_scenes` scenes are generated. On resume, scenes already generated are reused, not paid for again |

Minimal example:
```json
{ "topic": "How RAG works" }
```

Full example:
```json
{
  "topic": "How RAG works",
  "audience": "beginners",
  "duration_minutes": 8,
  "voiceover": true,
  "make_video": true,
  "require_approval": true
}
```

**Response `202 Accepted`**
```json
{
  "id": "3f9a1c0b7e21",
  "status": "queued",
  "request": {
    "topic": "How RAG works",
    "audience": "beginners",
    "duration_minutes": 8,
    "voiceover": true,
    "make_video": true,
    "require_approval": true
  },
  "created_at": "2026-11-21T10:05:00+00:00",
  "started_at": null,
  "finished_at": null,
  "error": null,
  "steps": [ { "key": "research", "label": "Researching the topic", "status": "pending", "detail": null } ]
}
```
(`steps` lists every planned step; shortened here.)

**Errors**
- `401`: missing or invalid API key.
- `422`: invalid body, for example `topic` too short or `duration_minutes` above 30.

### `GET /jobs`

Returns an array of job objects (same shape as above, without `files`), newest first.

### `GET /jobs/{id}`

Returns the job object plus a `files` array. `id` is the 12-character value returned by `POST /jobs`.

**Response `200`**
```json
{
  "id": "3f9a1c0b7e21",
  "status": "completed",
  "request": { "topic": "How RAG works", "audience": "beginners", "duration_minutes": 8, "voiceover": true, "make_video": true },
  "created_at": "2026-11-21T10:05:00+00:00",
  "started_at": "2026-11-21T10:05:01+00:00",
  "finished_at": "2026-11-21T10:09:42+00:00",
  "error": null,
  "files": [
    "audio/narration.mp3",
    "audio/scene_01.mp3",
    "script.md",
    "storyboard.json",
    "video/final.mp4",
    "youtube_package.md"
  ]
}
```

**Errors:** `401`, `404` (`Job not found`).

#### Job object fields

| Field | Type | Notes |
|---|---|---|
| `id` | string | 12 hex characters |
| `status` | string | `queued`, `running`, `awaiting_approval`, `completed`, `failed`, `cancelled` or `rejected` |
| `request` | object | The payload you submitted, with defaults filled in |
| `created_at` | string | ISO 8601, UTC |
| `started_at` | string or null | Set when the job starts running |
| `finished_at` | string or null | Set on `completed` or `failed` |
| `error` | string or null | Failure message, for example `TypeError: ...` |
| `awaiting_step` | string or null | Only on `GET /jobs/{id}` and action responses: while `awaiting_approval`, `review` (the draft) or `audio_review` (the audio); otherwise `null` |
| `resume_count` | integer | How many times the job has been resumed |
| `resumable` | boolean | Only on `GET /jobs/{id}` and action responses: `true` when the job is `failed` |
| `resume_from` | string or null | Only on the same responses: key of the step a resume would start from |
| `steps` | object[] | Only on `GET /jobs/{id}` and the create/approve/reject/resume responses; see Step-level progress |
| `files` | string[] | Only on `GET /jobs/{id}`; relative paths of output files |

### `POST /jobs/{id}/approve`

Approves a job whose status is `awaiting_approval`, at whichever pause it is waiting at (`awaiting_step`). After the draft pause the voiceover (and video) run; after the audio pause the video renders. They run in the background, and the status becomes `running` immediately. No body is needed.

**Response `200`:** the full job object, as from `GET /jobs/{id}`.

**Errors:** `401`; `404` (unknown job); `409` if the job is not `awaiting_approval` (already approved, rejected, finished, or still drafting).

### `POST /jobs/{id}/reject`

Rejects a draft. The job becomes `rejected`, the `review` step is marked done with detail `Rejected`, and the remaining steps are `skipped`. The script, storyboard and title/description files are kept. No voiceover or video credits are spent.

**Response `200`:** the full job object. **Errors:** `401`, `404`, `409` (same as `approve`; also `409` at the audio review, where you use `finish` instead).

### `POST /jobs/{id}/finish`

Use at the **audio review** (`awaiting_step` is `audio_review`) when the audio is all you need. The job becomes `completed`, the `audio_review` step is marked done with detail `You chose audio only`, and the `video` step is `skipped`. The narration (`audio/narration.mp3` and the per-scene clips) is kept, and no video is rendered. No body is needed.

**Response `200`:** the full job object. **Errors:** `401`; `404`; `409` if the job is not waiting at the audio review (for example it is waiting at the draft review, or already finished). If you know from the start that you only want audio, set `make_video` to `false` instead.

### `POST /jobs/{id}/stop`

Stops a job. A `queued` job or one waiting at an approval becomes `cancelled` at once. A `running` job cannot be killed safely, so the request is noted and the job stops at the next safe point: when the next step or scene starts, or straight away if it is waiting for a Claude answer (that call is cancelled). Until then `GET /jobs/{id}` shows `"stopping": true`. A scene that is already being rendered or generated finishes first, and a paid AI image that was already requested may still be billed. Whatever was finished is kept, the step it was on goes back to `pending`, and the job can be resumed. Asking twice is harmless.

**Response `200`:** the full job object. **Errors:** `401`; `404`; `409` if the job is `completed`, `failed`, `rejected` or already `cancelled`.

### `POST /jobs/{id}/resume`

Resumes a `failed` or `cancelled` job. The status becomes `queued` immediately, `error` is cleared, `resume_count` goes up by one, and the job continues from its first unfinished step (see [Checkpoints and resume](#checkpoints-and-resume)). No body is needed.

**Response `200`:** the full job object. **Errors:** `401`; `404` (unknown job); `409` if the job is not `failed` or `cancelled`. If it fails again, resume it again.

`GET /jobs/{id}` tells you in advance: it includes `"resumable": true` and `"resume_from": "voiceover"` (the key of the step it would continue from) for failed and cancelled jobs.

### `GET /jobs/{id}/logs`

A job's log, in complete lines. Poll it to follow a running job. See [Logging](#logging) for what is recorded.

| Query | Default | Meaning |
|---|---|---|
| `offset` | `0` | Byte position to continue from: the `next_offset` of the previous response |
| `tail` | _(none)_ | Return only the last N lines (1 to 5000), for the first load |

**Response `200`**

```json
{
  "job_id": "3f9a1c0b7e21",
  "lines": [
    "2026-11-21 10:05:01 INFO    [3f9a1c0b7e21] jobs.service: Job started (attempt 1)",
    "2026-11-21 10:05:01 INFO    [3f9a1c0b7e21] steps: research: started (attempt 1)"
  ],
  "next_offset": 4182,
  "size": 4182
}
```

- Only finished lines are returned, so you never see half of one. Pass `next_offset` back as `offset` to get just what is new (an empty `lines` means nothing new yet).
- A job with no log yet returns an empty `lines` and `next_offset` 0.

**Errors:** `401`; `404` (unknown job); `422` (negative `offset`, or `tail` outside 1 to 5000).

### `GET /jobs/{id}/files/{path}`

Downloads one output file. `path` is a value from the job's `files` array and may contain slashes, for example `video/final.mp4`.

- **Response `200`:** the raw file, with a content type guessed from the extension.
- HTTP range requests are supported, so `video/final.mp4` can be streamed and seeked in a `<video>` tag.
- **Errors:** `401`, `404` (`File not found`, or a path that escapes the job folder).

## Output files

| File | When | Contents |
|---|---|---|
| `script.md` | always | Full spoken narration script |
| `storyboard.json` | always | Scenes: narration, on-screen text, visual direction, footage keywords, duration |
| `youtube_package.md` | always | 5 title options, description with chapters, tags, thumbnail concept |
| `audio/scene_NN.mp3` | `voiceover` on and ElevenLabs key set | One voiceover clip per scene |
| `audio/narration.mp3` | same | All scenes joined |
| `video/final.mp4` | `make_video` on | 1920x1080, 30 fps H.264 + AAC |
| `job.log` | always | The job's log: every step, decision, timing and error. See [Logging](#logging) |

## Logging

Every job has its own log, `job.log`, in its folder (`<JOBS_DIR>/<id>/job.log`), and the same lines go to the console where the server runs. Each line says when it happened, the level, which job it belongs to, and which part of the code wrote it:

```
2026-11-21 10:05:03 INFO    [3f9a1c0b7e21] steps: voiceover: started (attempt 1)
2026-11-21 10:05:03 INFO    [3f9a1c0b7e21] services.production: Voiceover scene 1 of 9: 412 chars of narration
2026-11-21 10:05:07 INFO    [3f9a1c0b7e21] services.voiceover: ElevenLabs answered in 3.6s with 52.4 KB of audio
2026-11-21 10:06:01 WARNING [3f9a1c0b7e21] steps: video: failed after 12.0s (RuntimeError: ffmpeg failed ...)
```

What is recorded, per job:

- **Lifecycle:** created (with the options and planned steps), started (attempt number), paused for approval, approved, rejected, finished with audio only, resumed (and which step it continues from), completed, failed (with the full traceback).
- **Every step:** when it starts, how long it took, whether it was skipped because an earlier attempt already finished it.
- **Agents:** which agent was asked, how much input it was given, how long the answer was and how long it took. Sizes only: prompts and answers are not written to the log.
- **Voiceover and video:** each ElevenLabs request and response (size, time, any error), each scene rendered or reused, the Pexels search, and the ffmpeg error output if it fails.
- **Claude calls:** model, sizes and timing, and errors.
- **After a restart:** a warning on each job that was interrupted.

Notes:

- **Resumes append to the same file**, so one `job.log` is the whole history of the job, across attempts.
- **Secrets are never written.** API keys and the database password are replaced with `***`, including inside error messages and tracebacks.
- **Level:** `LOG_LEVEL=DEBUG` adds per-scene progress and the exact ffmpeg commands.
- **Size:** a log stops growing at `LOG_MAX_BYTES` and says so.
- **Reading it:** `GET /jobs/{id}/logs`, the **Logs** panel on the job page (it follows a running job and opens by itself for a failed one), or download `job.log` from the job's files.
- **Not included:** CrewAI's own colored progress panels, which it prints to the console, are not copied into `job.log`.

### `storyboard.json` shape
```json
{
  "scenes": [
    {
      "number": 1,
      "narration": "Exact spoken text for this scene.",
      "on_screen_text": "Max 8 words",
      "visual_direction": "What the viewer sees",
      "footage_keywords": ["robot", "office"],
      "duration_seconds": 12
    }
  ]
}
```

## Error format

Errors use FastAPI's standard body:

```json
{ "detail": "Invalid or missing X-API-Key" }
```

`422` validation errors return a `detail` array, one entry per invalid field:

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "topic"],
      "msg": "String should have at least 3 characters",
      "input": "a"
    }
  ]
}
```

## Examples

Use `curl.exe` on Windows PowerShell, because plain `curl` is an alias for `Invoke-WebRequest`.

**Start a job that pauses for approval**
```powershell
curl.exe -X POST http://127.0.0.1:8000/jobs `
  -H "Content-Type: application/json" `
  -H "X-API-Key: YOUR_KEY" `
  -d '{\"topic\":\"How RAG works\",\"audience\":\"beginners\",\"duration_minutes\":5,\"require_approval\":true}'
```

**Approve or reject it once the status is `awaiting_approval`**
```powershell
curl.exe -X POST http://127.0.0.1:8000/jobs/3f9a1c0b7e21/approve -H "X-API-Key: YOUR_KEY"
curl.exe -X POST http://127.0.0.1:8000/jobs/3f9a1c0b7e21/reject  -H "X-API-Key: YOUR_KEY"
```

**Check status**
```powershell
curl.exe http://127.0.0.1:8000/jobs/3f9a1c0b7e21 -H "X-API-Key: YOUR_KEY"
```

**Download the video**
```powershell
curl.exe -o final.mp4 http://127.0.0.1:8000/jobs/3f9a1c0b7e21/files/video/final.mp4 -H "X-API-Key: YOUR_KEY"
```

**PowerShell-native**
```powershell
$h = @{ "X-API-Key" = "YOUR_KEY" }
$job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/jobs -Headers $h `
  -ContentType "application/json" -Body '{"topic":"How RAG works"}'
do { Start-Sleep 10; $s = Invoke-RestMethod "http://127.0.0.1:8000/jobs/$($job.id)" -Headers $h; $s.status }
while ($s.status -in "queued","running")
```

## Notes

- Jobs run inside the server process. Restarting the server marks `queued` and `running` jobs as `failed` (with their finished steps intact, so they can be resumed); jobs in `awaiting_approval` are kept and can still be approved afterwards.
- The approval gate sits before the paid voiceover and video steps, but after the Claude calls for the draft, which have already been made.
- Each job writes to its own folder, `<JOBS_DIR>/<id>/`, so concurrent jobs never overwrite each other.
- Every job spends Claude usage, and ElevenLabs credits if `voiceover` is on. With the API provider that is billed per token; with the `claude_cli` provider it counts against your Claude plan limits. Set `API_KEY` before exposing the server beyond localhost.
- The `claude_cli` provider starts one `claude -p` process per LLM call, so it suits personal use on your own machine. A 1-minute video's draft took about 2.5 minutes in testing. For a shared or hosted service, use an Anthropic API key instead.
- The web app (`content_creator_web`) calls this API from its server side, so the browser never sees `API_KEY`.

## Your own footage (`visuals: own`)

Set `visuals.footage_folder` (in `pipeline.yaml` or on the Settings page) to a folder on the machine running the backend, then create jobs with `visuals: "own"` or make `own` the default. Clips are matched to scenes **by number only**: `scene_01.mp4`, `scene_2.mov`, `03.mp4` and `4.png` belong to scenes 1 to 4. Video (`mp4`, `mov`, `mkv`, `webm`, `m4v`) and pictures (`png`, `jpg`, `jpeg`, `webp`) both work; other files are ignored. Each clip is copied into the job's `visuals/` folder, so the job keeps working if the original moves, and files are copied again on a resume in case you replaced them.

There is no separate step and nothing is paid for: the clips go straight to the video step, which trims or loops each one to its narration, dims it slightly for caption legibility (`video.footage_brightness`), adds captions and replaces the clip's own sound with the narration. A scene with no matching file uses `visuals.fallback` (`stock`, `plain`, or `fail` to stop the job), and `max_ai_scenes` does not apply. The scene gallery on the job page shows which file each scene used.

## Settings

Visuals settings that can be changed without editing `pipeline.yaml`. Saved values are kept in the database and win over the file.

| Method | Path | |
|---|---|---|
| GET | `/settings/pipeline` | The settings and where they come from |
| PUT | `/settings/pipeline/visuals` | Save overrides |
| DELETE | `/settings/pipeline/visuals` | Remove all saved overrides |

`GET` returns `visuals` (what jobs will use), `file` (what `pipeline.yaml` says), `overrides` (what is saved), `keys` (`fal`, `replicate`, `stock`: whether the API key is set; the key itself is never returned), `key_names`, `config_file`, `footage` (the footage folder, a `problem` message if it is unusable, and the scene numbers it has clips for), and `error` (a message if the file or saved values are invalid, otherwise `null`).

`PUT` takes any of the `visuals` settings (see the table above), for example `{"provider": "replicate", "default": "ai_image", "fal": {"image_model": "fal-ai/flux/dev"}}`. The keys sent replace what was saved before; keys left out fall back to the file. The values are validated against the file first, and a bad value returns `422` with a message naming the setting; nothing is saved then. Both `PUT` and `DELETE` return the same body as `GET`. Only `visuals` can be changed this way, and API keys always stay in `.env`.

### API keys

Provider keys can be saved from the dashboard instead of `.env`. They are stored **encrypted** in the database (`app_settings`, rows `credential:<NAME>`) and loaded into the backend's memory when it starts and whenever one is saved. Everything else in the app keeps reading them from the environment, so nothing else changes. A saved key wins over the same name in `.env`; removing it brings the `.env` value back.

| Method | Path | |
|---|---|---|
| GET | `/settings/credentials` | Which keys are set and where from |
| PUT | `/settings/credentials/{name}` | Save a key. Body: `{"value": "..."}` |
| DELETE | `/settings/credentials/{name}` | Remove the saved key |

Names: `ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `FAL_KEY`, `REPLICATE_API_TOKEN`, `ANTHROPIC_API_KEY` (setting it switches the LLM from the Claude Code CLI to the Claude API). Any other name returns `404`; `DATABASE_URL` and `API_KEY` can only be set in `.env`, since they are needed before the database is available.

`GET` returns `{"keys": [{"name", "purpose", "set", "source"}], "api_protected": bool}` where `source` is `database`, `env` or `null`. **Values are write-only:** no endpoint ever returns a key, and error messages never echo one. `api_protected` is false when `API_KEY` is not set; then anyone who can reach the API can replace or remove keys, so set `API_KEY` if the backend is reachable beyond your own computer.

**The encryption key** is generated on first use and stored in `output/credentials.key` (next to the local database; git-ignored), or taken from `CREDENTIALS_KEY` if you set that to a Fernet key. It is deliberately not in the database, so a copy of the database alone does not reveal the keys. Keep that file safe and back it up with the database: if it is lost, saved keys cannot be decrypted. The backend then ignores them with a warning, and you enter them again. Saved keys are also redacted from job logs.

## Saved chats

The dashboard's planning chat saves itself as you go, so a chat can be reopened later. Chats are stored in the database (table `chats`): the messages, the brief as it stands, whether it was ready, and the job created from it, if any.

| Method | Path | |
|---|---|---|
| GET | `/chats` | Saved chats, newest first, without their messages |
| POST | `/chats` | Save a new chat. Body: `{"messages": [...], "brief": {...}, "ready": false}`. Returns `201` |
| GET | `/chats/{id}` | One chat with its messages and brief |
| PUT | `/chats/{id}` | Replace its messages and brief. Add `"job_id"` to link the job made from it (kept by later saves) |
| DELETE | `/chats/{id}` | Delete it (`204`). A job made from the chat is not affected |

`messages` takes up to 100 items shaped `{"role": "user" | "assistant", "content": "..."}`. The title is the brief's topic once there is one, otherwise the first thing the user said. Unknown ids return `404`. Jobs also keep their own copy of the chat in `request.conversation`, so deleting a chat does not remove it from its job.

## Publishing

Finished videos (a completed job with `video/final.mp4`) can be sent to platforms. YouTube is built; TikTok and Instagram are listed as coming soon. Each platform is a small provider class (`publish/youtube.py` is the model), so adding one means writing one file and listing it in `publish/registry.py`. Uploads run in the background, one at a time. This first version publishes immediately; there is no scheduling.

**Setup (YouTube).** Create an OAuth client in the Google Cloud console (a Web application client, with the YouTube Data API v3 enabled), add the redirect URI shown on the dashboard's Settings, Connectors page, then save the client ID and secret there (`PUT /settings/credentials/YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET`; they are encrypted like API keys). Then connect your account on the Publish page, Connections. The redirect URI is `PUBLIC_API_URL` + `/publish/callback/youtube`; `PUBLIC_API_URL` defaults to `http://localhost:8000`, and `WEB_APP_URL` (default `http://localhost:3000`) is where the browser is sent back afterwards. The access this app receives is stored encrypted in the database (`credential:token:youtube`).

| Method | Path | |
|---|---|---|
| GET | `/publish` | Finished videos with what was published of each, and the platforms |
| GET | `/publish/platforms` | Each platform: `available`, `configured` (OAuth client saved), `connected`, `account`, `redirect_uri` |
| POST | `/publish/platforms/{name}/connect?return_to=` | `{"url": ...}`: the platform's sign-in page. Send the browser there |
| DELETE | `/publish/platforms/{name}/connection` | Disconnect (also revokes the access at the platform) |
| GET | `/publish/jobs/{job_id}` | What the publish form needs: `defaults` (title, description, tags read from the packaging step), platforms, earlier uploads. `404` if the job has no finished video |
| POST | `/publish/jobs/{job_id}` | Publish now. Body: `{"platforms": ["youtube"], "title": "...", "description": "", "tags": [], "visibility": "private" \| "unlisted" \| "public", "made_for_kids": false}`. Returns `202` with one publication per platform |
| GET | `/publish/publications/{id}` | One upload: `status` (`queued`, `uploading`, `published`, `failed`), `progress`, `external_url`, `error` |
| POST | `/publish/publications/{id}/retry` | Retry a `failed` upload. YouTube uploads are resumable, so it continues where it stopped |
| GET | `/publish/callback/{name}` | Where the platform sends the browser after sign-in. Needs no API key; a one-time `state` value protects it |
| GET | `/settings/connectors` | Each platform's OAuth client fields (set or not, never the values), `redirect_uri` and `setup_url` |

**Errors:** `409` with a message when the platform is not connected or not available yet, or the video is already being sent to it; `422` for invalid fields; `404` for unknown ids. Uploads interrupted by a restart become `failed` and can be retried. Upload progress and results are written to the job's log.

**Limits to know about** (check Google's current rules): the YouTube API has a daily quota; while the Google app is in testing mode the connection may expire after about a week; videos from an unverified API project may be restricted to private; YouTube requires saying whether a video is made for kids.
