"""The media layer: everything that turns a storyboard into audio, visuals and a finished video.

    studio.py     decides what to make and in what order (the only thing the workflow talks to)
    audio/        voiceover providers (ElevenLabs)
    visuals/      where each scene's picture or clip comes from (stock footage, AI image or video)
    video/        ffmpeg: stitches scenes, audio and captions into the final MP4

The workflow only calls `studio.produce()`. Providers sit behind small interfaces, so a new
voice or video service is one new file, not a change to the workflow.
"""
