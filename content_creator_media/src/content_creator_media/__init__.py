"""Media production: turns a storyboard into a voiceover, per-scene visuals and a finished video.

    studio.py     decides what to make and in what order (the one entry point: `produce`)
    audio/        voiceover providers (ElevenLabs)
    visuals/      where each scene's picture or clip comes from (stock, your own footage, fal.ai, Replicate)
    video/        ffmpeg: stitches scenes, audio and subtitles into the final MP4
    config/       the settings schema and pipeline.yaml (voiceover, visuals and video settings)
    models.py     the storyboard this app consumes
    ports.py      what it needs from whoever runs it: a progress sink

It knows nothing about CrewAI, the web API or the database. Providers sit behind small interfaces,
so a new voice or video service is one new file.
"""

from dotenv import load_dotenv

# Load .env once, before any module reads configuration from the environment.
load_dotenv()
