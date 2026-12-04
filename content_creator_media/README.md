# Content Creator Media

Turns a storyboard into a voiceover, per-scene visuals and a finished video with subtitles. It has no CrewAI
dependency and no web server or database: a storyboard goes in, files come out. The
[engine](../content_creator_flow) writes the storyboard, and the [backend](../content_creator_backend) runs the two
one after the other and adds the job queue, approvals and resume.

```
src/content_creator_media/
├── studio.py    the one entry point, produce(): voiceover, audio approval, visuals, video, in order
├── audio/       voiceover providers (ElevenLabs)
├── visuals/     where each scene's picture or clip comes from: stock footage, your own clips, fal.ai, Replicate,
│                with fallbacks, a cost cap and resume
├── video/       ffmpeg: stitches scenes, audio and speech-synced subtitles into the final MP4
├── config/      the settings schema and pipeline.yaml (voice, visuals, video, subtitles)
├── models.py    the storyboard this app consumes
├── ports.py     what it needs from whoever runs it: a progress sink
├── steps.py     the steps it has, in order, and which one is an approval gate
├── testing.py   stand-ins for the paid calls (voice service, ffmpeg), shared with the backend's tests
└── main.py      `uv run media`: run it on its own
tests/           120 tests, about 5 seconds, no network
```

Dependencies: ffmpeg (bundled via `imageio-ffmpeg`), Pillow, mutagen, requests, PyYAML and pydantic.

## Using it

Install from the repo root (`uv sync`), then:

```bash
uv run media storyboard.json                                   # files go next to the storyboard
uv run media storyboard.json --out my_video --visuals own      # choose where, and what the video shows
uv run media storyboard.json --no-voiceover                    # or --no-video to stop after the audio
uv run pytest                                                  # from this folder: this app's tests
```

`storyboard.json` is what the engine writes. Each scene has `narration`, `visual_direction`, `footage_keywords`,
`visual_prompt`, `on_screen_text` and `duration_seconds` (see `models.py`). Visuals can be `plain`, `stock`, `own`
(clips named by scene number), `ai_image` or `ai_video`.

## Settings and keys

Voice, visuals, video size, subtitles and quality are in `src/content_creator_media/config/pipeline.yaml`. Keys come
from the environment (`ELEVENLABS_API_KEY`, `PEXELS_API_KEY`, `PIXABAY_API_KEY`, `FAL_KEY`, `REPLICATE_API_TOKEN`):
put them in this folder's own `.env` (see `.env.example`). `uv run media` reads that file and no other, and the media app never reads a `.env` when it is used as a library. Without an ElevenLabs key the voiceover is skipped; without a stock or AI key
those scenes fall back as `visuals.fallback` says.

## How a host plugs in

`produce(out_dir, storyboard, voiceover, make_video, progress, visuals_mode)` reports each step through a
`ProgressSink` (`ports.py`): `status`, `is_done`, `start`, `done`, `skip`. The backend passes a database-backed one,
which is what makes the audio approval pause and a resume after a failure possible: steps already done are skipped
and scenes already generated are reused, so nothing is paid for twice. Saved settings work the same way:
`config.pipeline.set_overrides_source(fn)` registers where they come from.
