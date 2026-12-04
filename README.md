# Content Creator

A YouTube content studio: AI agents (CrewAI with Claude) turn a topic into a researched script, a storyboard and a title package. The app then adds an ElevenLabs voiceover, per-scene visuals (stock footage, your own clips, or AI-generated), speech-synced subtitles and an ffmpeg-assembled video, and can publish the result to YouTube. A dashboard drives it all: plan a video by chatting, approve each stage, stop or resume jobs, and manage settings and keys.

This is a monorepo with four projects:

| Folder | What it is | Stack |
|---|---|---|
| [`content_creator_flow/`](content_creator_flow) | The engine: the CrewAI agents that write the script, storyboard and title package. Lean: only CrewAI. | Python 3.12, CrewAI |
| [`content_creator_media/`](content_creator_media) | The media app: voiceover, visuals (stock, your own, AI) and the video with subtitles. No CrewAI, no web, no database. | Python 3.12, ffmpeg |
| [`content_creator_backend/`](content_creator_backend) | The web operations layer: REST API, job queue, database, credentials, publishing. It runs the engine and then the media app as a service. | FastAPI, SQLAlchemy |
| [`content_creator_web/`](content_creator_web) | The dashboard. It calls the backend from the server side, so the API key never reaches the browser. | Next.js, React, Tailwind |

The backend depends on the engine and the media app; they know nothing about it, or about each other. Each folder has its own README. The API is documented in [`content_creator_backend/docs/API.md`](content_creator_backend/docs/API.md).

## Running it locally

The two Python projects share one environment (a uv workspace). Backend (port 8000):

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

Open http://localhost:3000. The dashboard finds the backend at `http://127.0.0.1:8000`; set `API_BASE_URL` (and `API_KEY`, if you protect the API) in `content_creator_web/.env.local` to change that. Each Python app reads only its own `.env`, by explicit path, whatever folder you start it from: `content_creator_backend/.env` for the server (next to its `output/` folder with the jobs, database and encryption key), `content_creator_flow/.env` for `uv run engine`, and `content_creator_media/.env` for `uv run media`. Each folder has a `.env.example`. The engine and media app run inside the server's process, so the server's `.env` is the only one that matters when you use the dashboard. None of them is committed.

To try the pieces alone, without a server or a database: `uv run engine '{"topic": "Why the sky is blue"}'` writes a script and storyboard, and `uv run media <that storyboard.json>` makes the audio and video.

## Working in the monorepo

- The Python projects keep their own dependencies and tests but share the root `uv.lock` and `.venv`. Run each project's tests from its own folder: `uv run pytest` in the engine (about 10 seconds), the media app (about 5 seconds) and the backend (about 3 minutes), and `npm run lint` in the dashboard.
- A change that touches several projects (a new engine step, the API field that exposes it, the screen that shows it) is one commit and one pull request.
