# Content Creator

A YouTube content studio: AI agents (CrewAI with Claude) turn a topic into a researched script, a storyboard and a title package. The app then adds an ElevenLabs voiceover, per-scene visuals (stock footage, your own clips, or AI-generated), speech-synced subtitles and an ffmpeg-assembled video, and can publish the result to YouTube. A dashboard drives it all: plan a video by chatting, approve each stage, stop or resume jobs, and manage settings and keys.

This is a monorepo with four projects. Each folder has its own README with the details, and the API is documented in [`content_creator_backend/docs/API.md`](content_creator_backend/docs/API.md).

## Which app does what

```
        you (browser)
             │
   content_creator_web          the dashboard
             │  HTTP
   content_creator_backend      the conductor: API, jobs, database, publishing
        │              │
        ▼              ▼
content_creator_flow   content_creator_media
 (the writers)          (the production crew)
```

| Folder | Role | Stack |
|---|---|---|
| [`content_creator_flow/`](content_creator_flow) | **The writers (the engine).** A research team, a fact-checker and three writing agents turn a topic into a script, a storyboard and a title package. | Python 3.12, CrewAI |
| [`content_creator_media/`](content_creator_media) | **The production crew.** Turns the storyboard into a voiceover, visuals and the finished video. | Python 3.12, ffmpeg |
| [`content_creator_backend/`](content_creator_backend) | **The conductor.** REST API, job queue, database, publishing. Runs the engine, then the media app. | FastAPI, SQLAlchemy |
| [`content_creator_web/`](content_creator_web) | **The dashboard.** The screens you click. | Next.js, React, Tailwind |

### `content_creator_flow`: the writers
- **Does:** takes a topic and uses seven agents (three researchers, a fact-checker, then script, storyboard and packaging) to produce a script, a storyboard (one entry per scene) and a title, description and tags.
- **Needs:** CrewAI and Claude. Nothing else.
- **Doesn't:** make audio or video, serve a web API, or touch a database.
- **On its own:** `uv run engine '{"topic": "..."}'`.

### `content_creator_media`: the production crew
- **Does:** takes the storyboard and makes the voiceover (ElevenLabs), a picture or clip for each scene (stock footage, your own clips, or AI-generated with fal.ai or Replicate), and the finished video with speech-synced subtitles (ffmpeg).
- **Also owns:** `pipeline.yaml`, the settings for voice, visuals, video size and subtitles.
- **Doesn't:** use CrewAI, a web server or a database.
- **On its own:** `uv run media storyboard.json`.

### `content_creator_backend`: the conductor
- **Does:** the REST API, plus everything that keeps state:
  - **Jobs:** creates, runs, approves, rejects, stops and resumes them.
  - **Database:** where each step's progress and saved results live, so a failed job continues from where it stopped.
  - **Settings and keys:** the settings page, and API keys stored encrypted.
  - **Publishing:** uploads finished videos to YouTube (TikTok and Instagram are planned).
  - **Chat:** the planning chat and its saved conversations.
- **In order, for each job:** it runs the engine, then the draft approval gate, then the media app. The audio approval gate is inside the media app, between the voiceover and the video.
- **On its own:** `uv run serve`.

### `content_creator_web`: the dashboard
- **Does:** plan a video by chatting, watch progress, approve, stop or resume, publish, and manage settings and keys.
- **Doesn't:** run any pipeline logic. It calls the backend from the server side, so the API key never reaches the browser.

### How they depend on each other
- The backend depends on the engine and the media app.
- The engine and the media app know nothing about the backend, or about each other. They share only the shape of the storyboard JSON, and a test in the backend fails if the two projects' models ever disagree.
- The dashboard knows only the backend's HTTP API.

### Why it is split this way
- **Lean agent code:** the engine has no database, web stack or media libraries. You can change prompts and agents without touching ffmpeg or the database.
- **Fast tests:** the engine's and the media app's tests run in seconds, because they need no database, no web stack and no real paid services.
- **Replaceable parts:** a new voice or video provider is one file in the media app. A new platform to publish to is one file in the backend. Neither touches the agents.

## Running it locally

The Python projects share one environment (a uv workspace). Backend (port 8000):

```powershell
uv sync
uv run serve
```

Dashboard (port 3000), in a second terminal:

```powershell
cd content_creator_web
npm install
npm run dev
```

Open http://localhost:3000. The dashboard finds the backend at `http://127.0.0.1:8000`; set `API_BASE_URL` (and `API_KEY`, if you protect the API) in `content_creator_web/.env.local` to change that.

To try the pieces alone, without a server or a database: `uv run engine '{"topic": "Why the sky is blue"}'` writes a script and storyboard, and `uv run media <that storyboard.json>` makes the audio and video.

## Which `.env` is used

Each Python app reads only its own `.env`, by explicit path, whatever folder you start it from:

| App | File | Used by |
|---|---|---|
| Backend | `content_creator_backend/.env` | `uv run serve` (the server), next to its `output/` folder with the jobs, database and encryption key |
| Engine | `content_creator_flow/.env` | `uv run engine` |
| Media app | `content_creator_media/.env` | `uv run media` |

Each folder has a `.env.example`. The engine and the media app run inside the server's process, so **the backend's `.env` is the only one that matters when you use the dashboard**. As libraries they never read a `.env` themselves, so a stray file in their folders can't override the server's values. None of these files is committed.

## Working in the monorepo

- The Python projects keep their own dependencies and tests but share the root `uv.lock` and `.venv`. Run each project's tests from its own folder: `uv run pytest` in the engine (about 10 seconds), the media app (about 5 seconds) and the backend (about 3 minutes), and `npm run lint` in the dashboard.
- A change that touches several projects (a new engine step, the API field that exposes it, the screen that shows it) is one commit and one pull request.
