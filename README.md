# Content Creator

A YouTube content studio: AI agents (CrewAI with Claude) turn a topic into a researched script, a storyboard and a title package. The app then adds an ElevenLabs voiceover, per-scene visuals (stock footage, your own clips, or AI-generated), speech-synced subtitles and an ffmpeg-assembled video, and can publish the result to YouTube. A dashboard drives it all: plan a video by chatting, approve each stage, stop or resume jobs, and manage settings and keys.

This is a monorepo with two projects that talk to each other over HTTP:

| Folder | What it is | Stack |
|---|---|---|
| [`content_creator_flow/`](content_creator_flow) | The backend: agents, media pipeline, job queue, publishing, and the REST API. Jobs and settings live in a database. | Python 3.12, CrewAI, FastAPI, SQLAlchemy, ffmpeg |
| [`content_creator_web/`](content_creator_web) | The dashboard. It calls the backend from the server side, so the API key never reaches the browser. | Next.js, React, Tailwind |

Each folder has its own README with the details. The API is documented in [`content_creator_flow/docs/API.md`](content_creator_flow/docs/API.md).

## Running it locally

Backend (port 8000):

```powershell
cd content_creator_flow
uv sync
uv run serve
```

Dashboard (port 3000), in a second terminal:

```powershell
cd content_creator_web
npm install
npm run dev
```

Open http://localhost:3000. The dashboard finds the backend at `http://127.0.0.1:8000`; set `API_BASE_URL` (and `API_KEY`, if you protect the API) in `content_creator_web/.env.local` to change that. The backend's own settings go in `content_creator_flow/.env`. Neither `.env` file is committed.

## Working in the monorepo

- Each project keeps its own dependencies, lockfile, tests and `.gitignore`; there is no shared tooling at the root.
- A change that touches both (a new API field and the screen that uses it) is one commit and one pull request.
- Run each project's tests from its own folder: `uv run pytest` in the backend, `npm run lint` in the dashboard.
