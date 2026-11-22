# Content Flow API

REST API for starting and tracking YouTube content jobs. A job runs the full pipeline: research, script, storyboard, packaging, then optional voiceover and video.

- **Source:** `src/content_creater_flow/api/` (`routes.py` endpoints, `jobs.py` job logic, `schemas.py` payloads, `security.py` auth)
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
| `JOBS_DIR` | `output/jobs` | Where each job's generated files (audio, video, markdown) are stored |
| `PIPELINE_CONFIG` | `src/content_creater_flow/config/pipeline.yaml` | Path to the voiceover and video settings file. See [Pipeline settings](#pipeline-settings-pipelineyaml) |
| `LLM_PROVIDER` | `auto` | `anthropic` (API key) or `claude_cli` (your logged-in Claude Code, no API key). `auto` uses the API when `ANTHROPIC_API_KEY` is set, otherwise the `claude` CLI |
| `ANTHROPIC_API_KEY` | _(optional)_ | Claude API key. Not needed if you use the `claude_cli` provider |
| `CLAUDE_CLI_PATH` | _(auto-detected)_ | Full path to the `claude` executable if it is not on `PATH` |
| `ELEVENLABS_API_KEY` | _(optional)_ | Voiceover; skipped if unset |
| `ELEVENLABS_VOICE_ID` | `21m00Tcm4TlvDq8ikWAM` ("Rachel") | Voice used for the voiceover step. A `voice_id` written in `pipeline.yaml` wins over this |
| `ELEVENLABS_MODEL` | `eleven_multilingual_v2` | ElevenLabs model. A `model` written in `pipeline.yaml` wins over this |
| `PEXELS_API_KEY` | _(optional)_ | Stock footage; plain background if unset |
| `LLM_MODEL` | `anthropic/claude-sonnet-5-5` (API), `sonnet` (CLI) | Override the model. With the CLI provider use an alias such as `sonnet` or `opus`, or a full model name |

## Pipeline settings (`pipeline.yaml`)

The voiceover and video steps are plain code, not AI agents, so they are not in `agents.yaml` or `tasks.yaml` (those are only prompts for Claude). Their settings are in **`src/content_creater_flow/config/pipeline.yaml`**. The shipped values are the defaults, so the file changes nothing until you edit it. API keys are not set here; they stay in `.env`.

| Section | Settings |
|---|---|
| `voiceover` | `voice_id`, `model`, `stability`, `similarity_boost`, `style`, `speed`, `use_speaker_boost`. A value left `null` is not sent, and ElevenLabs uses its own default. |
| `video` | `width`, `height` (even numbers), `fps`, `background_color`, `stock_footage` (turn Pexels off even if a key is set), `footage_brightness`, `scene_padding_seconds`, `encoder_preset`, `quality_crf` |
| `video.caption` | `enabled`, `font_size`, `font_path`, `max_chars_per_line`, `text_color`, `band_color`, `band_opacity`, `position` (`bottom`, `center` or `top`), `margin` |

How it behaves:

- **No restart needed.** The file is read at the start of each job and each resume, so an edit applies to the next run.
- **Precedence for voice and model:** a value in `pipeline.yaml`, then `ELEVENLABS_VOICE_ID` / `ELEVENLABS_MODEL` in `.env`, then the built-in default.
- **Mistakes are caught early.** Every value is range-checked and unknown names are rejected (so `fpss: 30` is an error, not ignored). A bad file fails the job at the voiceover or video step, before any paid call, with a message naming the setting, for example `pipeline.yaml: video.fps: Input should be less than or equal to 60`. Fix the file and [resume](#post-jobsidresume) the job.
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
- `rejected`: you rejected the draft. The script and storyboard files remain; voiceover and video were never run.
- `failed`: see the `error` field. A job also becomes `failed` if the server restarts while it is `queued` or `running`. A failed job can be [resumed](#post-jobsidresume).

Poll `GET /jobs/{id}` until the status is `completed`, `failed` or `rejected`, or `awaiting_approval` if you asked for approval.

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
(shortened; a job lists every planned step: `research`, `script`, `storyboard`, `packaging`, then `review`, `voiceover`, `video` as applicable.)

- Step `status` is `pending`, `running`, `done`, `skipped` or `failed`.
- `attempts` counts how many times the step has started, so a resumed step shows 2 or more.
- `detail` carries extra info, such as `"Scene 3 of 12"` during voiceover and video, or the failure message.
- The list only contains steps that apply: `review` appears only with `require_approval`, `voiceover` only if `voiceover` is true, `audio_review` only with `require_video_approval` and when both voiceover and video are on, and `video` only if `make_video` is true. The order is `review`, `voiceover`, `audio_review`, `video`.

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
    { "key": "researcher", "role": "YouTube Topic Researcher", "goal": "...", "backstory": "...", "tasks": ["research_task"] }
  ],
  "tasks": [
    { "key": "script_task", "step": "script", "agent": "scriptwriter", "description": "...", "expected_output": "...",
      "receives_brief": ["topic", "duration_minutes", "audience", "notes"], "receives_steps": ["research"],
      "produces": "script", "structured_output": false }
  ],
  "pipeline": [
    { "key": "brief", "kind": "input", "label": "Your brief" },
    { "key": "research", "kind": "agent", "label": "Researching the topic", "agent": "researcher", "task": "research_task" },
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
| `status` | string | `queued`, `running`, `awaiting_approval`, `completed`, `failed` or `rejected` |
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

### `POST /jobs/{id}/resume`

Resumes a `failed` job. The status becomes `queued` immediately, `error` is cleared, `resume_count` goes up by one, and the job continues from its first unfinished step (see [Checkpoints and resume](#checkpoints-and-resume)). No body is needed.

**Response `200`:** the full job object. **Errors:** `401`; `404` (unknown job); `409` if the job is not `failed`. If it fails again, resume it again.

`GET /jobs/{id}` tells you in advance: it includes `"resumable": true` and `"resume_from": "voiceover"` (the key of the step it would continue from) for failed jobs.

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
