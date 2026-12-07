"""Run the media app on its own: a storyboard in, a voiceover, visuals and a video out.

    uv run media storyboard.json
    uv run media storyboard.json --out my_video --visuals own --no-voiceover
    uv run media storyboard.json --visuals ai_video --model bytedance/seedance-1-lite

The storyboard is the `storyboard.json` the engine writes (or any file of the same shape). Progress is
kept in memory for the run; the files are written to --out (default: next to the storyboard). There is
nobody to approve the audio here, so the run goes straight on to the video. The web backend is what
adds the job queue, resume and the approval pause.
"""

import argparse
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

from content_creator_media import studio
from content_creator_media.config.pipeline import SettingsError, load_settings
from content_creator_media.models import Storyboard
from content_creator_media.ports import MemoryProgress
from content_creator_media.steps import plan_steps

PROJECT_DIR = Path(__file__).resolve().parents[2]  # .../content_creator_media
ENV_FILE = PROJECT_DIR / ".env"


def load_env() -> bool:
    """Read this app's own .env (next to its pyproject), and no other. Values already in the environment win."""
    return load_dotenv(ENV_FILE)


def run(argv: list[str] | None = None) -> dict:
    """Produce the media for a storyboard file. Returns the steps' statuses and the output folder."""
    parser = argparse.ArgumentParser(prog="media", description="Make a voiceover, visuals and a video from a storyboard.")
    parser.add_argument("storyboard", type=Path, help="a storyboard.json file")
    parser.add_argument("--out", type=Path, help="where to write the files (default: the storyboard's folder)")
    parser.add_argument("--no-voiceover", action="store_true", help="skip the voiceover")
    parser.add_argument("--no-video", action="store_true", help="stop after the voiceover")
    parser.add_argument("--visuals", choices=["plain", "stock", "own", "ai_image", "ai_video"],
                        help="what the video shows (default: the setting in pipeline.yaml)")
    parser.add_argument("--model", help="the AI model for ai_image or ai_video, instead of pipeline.yaml's")
    args = parser.parse_args(argv)
    load_env()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", stream=sys.stderr)
    try:
        storyboard = Storyboard.model_validate_json(args.storyboard.read_text(encoding="utf-8"))
        visuals = args.visuals or load_settings().visuals.default
        load_settings().with_ai_model(visuals, args.model)  # a bad --model name stops here, not mid-run
    except (OSError, ValueError, SettingsError) as exc:
        parser.exit(2, f"media: {exc}\n")
    out = args.out or args.storyboard.resolve().parent
    voiceover, make_video = not args.no_voiceover, not args.no_video

    progress = MemoryProgress(plan_steps(voiceover, make_video, False, visuals))
    studio.produce(out, storyboard, voiceover, make_video, progress, visuals, args.model)

    print(f"\nMedia for {len(storyboard.scenes)} scene(s), visuals: {visuals}")
    for key, status in progress.steps.items():
        detail = progress.details.get(key)
        print(f"  {status:<8} {key}" + (f"  ({detail})" if detail else ""))
    print(f"Files: {out.resolve()}")
    return {"steps": dict(progress.steps), "output_dir": str(out), "visuals": visuals}


if __name__ == "__main__":
    run()
