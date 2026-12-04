"""Footage you already have: a folder of clips (or pictures) named by scene number.

`scene_01.mp4`, `scene_1.mov`, `01.mp4` and `1.png` all belong to scene 1. Matching is by number
only. The file is copied into the job's own folder, so the job keeps working if the original moves.
"""

import logging
import re
import shutil
from pathlib import Path

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals.types import ProviderUnavailable, Visual, VisualError
from content_creater_flow.models import Scene

log = logging.getLogger(__name__)

VIDEO_TYPES = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
_NAME = re.compile(r"^(?:scene[ _-]*)?0*(\d+)$", re.IGNORECASE)


def folder_of(settings: PipelineSettings) -> Path | None:
    value = settings.visuals.footage_folder
    return Path(value).expanduser() if value else None


def scan(folder: Path) -> dict[int, Path]:
    """The clips in `folder`, keyed by the scene number in their name. Other files are ignored."""
    found: dict[int, Path] = {}
    try:
        files = sorted(p for p in folder.iterdir() if p.is_file())
    except OSError:
        return {}
    for path in files:
        match = _NAME.match(path.stem)
        if match and path.suffix.lower() in VIDEO_TYPES | IMAGE_TYPES:
            found.setdefault(int(match.group(1)), path)  # the first file wins if there are two
    return found


class OwnFootageProvider:
    name = "own"

    def __init__(self, settings: PipelineSettings) -> None:
        self.folder = folder_of(settings)

    def unavailable_reason(self) -> str | None:
        if self.folder is None:
            return "no footage folder is set (visuals.footage_folder)"
        if not self.folder.is_dir():
            return f"the footage folder {self.folder} does not exist"
        return None

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        if reason := self.unavailable_reason():
            raise ProviderUnavailable(reason)
        source = scan(self.folder).get(scene.number)  # type: ignore[arg-type]
        if source is None:
            raise VisualError(f"no clip named for scene {scene.number} in {self.folder}")
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = dest_dir / f"scene_{scene.number:02d}{source.suffix.lower()}"
        shutil.copy2(source, target)
        kind = "video" if source.suffix.lower() in VIDEO_TYPES else "image"
        log.info("Own footage: scene %s uses %s", scene.number, source.name)
        return Visual(scene.number, kind, target, self.name, None, source.name)
