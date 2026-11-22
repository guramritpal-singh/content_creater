"""Pexels stock footage, behind the same interface as the AI providers."""

import logging
import os
from pathlib import Path

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.types import ProviderUnavailable, Visual, VisualError
from content_creater_flow.models import Scene

log = logging.getLogger(__name__)

SEARCH_URL = "https://api.pexels.com/videos/search"


class StockProvider:
    name = "stock"

    def __init__(self, settings: PipelineSettings) -> None:
        self.enabled = settings.video.stock_footage  # the master switch in pipeline.yaml

    def unavailable_reason(self) -> str | None:
        if not self.enabled:
            return "stock footage is switched off in pipeline.yaml"
        if not os.getenv("PEXELS_API_KEY"):
            return "PEXELS_API_KEY is not set"
        return None

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        if reason := self.unavailable_reason():
            raise ProviderUnavailable(reason)
        if not scene.footage_keywords:
            raise VisualError("the scene has no footage keywords to search for")

        query = " ".join(scene.footage_keywords[:3])
        log.info("Pexels: searching for %r (scene %s)", query, scene.number)
        response = http.request(
            "GET",
            SEARCH_URL,
            headers={"Authorization": os.environ["PEXELS_API_KEY"]},
            params={"query": query, "orientation": "landscape", "per_page": 5},
        )
        if not response.ok:
            raise VisualError(f"Pexels answered {response.status_code}")

        for video in response.json().get("videos", []):
            files = [
                f
                for f in video.get("video_files", [])
                if f.get("file_type") == "video/mp4" and 1280 <= (f.get("width") or 0) <= 1920
            ]
            if not files:
                continue
            path = http.download(files[0]["link"], dest_dir / f"scene_{scene.number:02d}")
            log.info("Pexels: downloaded a %.1f MB clip for scene %s", path.stat().st_size / 1_000_000, scene.number)
            return Visual(scene.number, "video", path, self.name, None, query)
        raise VisualError(f"Pexels had no suitable clip for {query!r}")
