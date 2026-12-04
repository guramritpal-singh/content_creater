"""Stock footage, behind the same interface as the AI providers.

Two free sources are supported: Pexels and Pixabay. `visuals.stock_source` picks one; with "auto"
(the default) Pexels is used when PEXELS_API_KEY is set, otherwise Pixabay when PIXABAY_API_KEY is.
"""

import logging
import os
from pathlib import Path

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.types import ProviderUnavailable, Visual, VisualError
from content_creater_flow.models import Scene

log = logging.getLogger(__name__)

PEXELS_URL = "https://api.pexels.com/videos/search"
PIXABAY_URL = "https://pixabay.com/api/videos/"
KEY_ENV = {"pexels": "PEXELS_API_KEY", "pixabay": "PIXABAY_API_KEY"}


def _search_pexels(query: str) -> str | None:
    response = http.request(
        "GET",
        PEXELS_URL,
        headers={"Authorization": os.environ[KEY_ENV["pexels"]]},
        params={"query": query, "orientation": "landscape", "per_page": 5},
    )
    if not response.ok:
        raise VisualError(f"Pexels answered {response.status_code}")
    for video in response.json().get("videos", []):
        for f in video.get("video_files", []):
            if f.get("file_type") == "video/mp4" and 1280 <= (f.get("width") or 0) <= 1920:
                return f["link"]
    return None


def _search_pixabay(query: str) -> str | None:
    # Pixabay takes the key as a query parameter; it is never logged (see http.request).
    response = http.request(
        "GET",
        PIXABAY_URL,
        params={"key": os.environ[KEY_ENV["pixabay"]], "q": query[:100], "per_page": 10, "safesearch": "true"},
    )
    if not response.ok:
        raise VisualError(f"Pixabay answered {response.status_code}")
    for hit in response.json().get("hits", []):
        renditions = [hit.get("videos", {}).get(name) or {} for name in ("large", "medium", "small", "tiny")]
        usable = [r for r in renditions if r.get("url") and (r.get("width") or 0) > (r.get("height") or 0)]
        # Prefer a full-HD-ish file; failing that the largest landscape one that is at least 1280 wide.
        for r in usable:
            if 1280 <= r["width"] <= 1920:
                return r["url"]
        wide = [r for r in usable if r["width"] >= 1280]
        if wide:
            return min(wide, key=lambda r: r["width"])["url"]
    return None


SEARCH = {"pexels": _search_pexels, "pixabay": _search_pixabay}


class StockProvider:
    name = "stock"

    def __init__(self, settings: PipelineSettings) -> None:
        self.enabled = settings.video.stock_footage  # the master switch in pipeline.yaml
        self.source = settings.visuals.stock_source

    def _chosen(self) -> str | None:
        """The source that will be used, or None if its key is missing."""
        if self.source == "auto":
            return next((s for s, env in KEY_ENV.items() if os.getenv(env)), None)
        return self.source if os.getenv(KEY_ENV[self.source]) else None

    def unavailable_reason(self) -> str | None:
        if not self.enabled:
            return "stock footage is switched off in pipeline.yaml"
        if self._chosen() is None:
            if self.source == "auto":
                return "neither PEXELS_API_KEY nor PIXABAY_API_KEY is set"
            return f"{KEY_ENV[self.source]} is not set"
        return None

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        if reason := self.unavailable_reason():
            raise ProviderUnavailable(reason)
        if not scene.footage_keywords:
            raise VisualError("the scene has no footage keywords to search for")

        source = self._chosen()
        label = source.capitalize()  # type: ignore[union-attr]
        query = " ".join(scene.footage_keywords[:3])
        log.info("%s: searching for %r (scene %s)", label, query, scene.number)
        link = SEARCH[source](query)  # type: ignore[index]
        if link is None:
            raise VisualError(f"{label} had no suitable clip for {query!r}")
        path = http.download(link, dest_dir / f"scene_{scene.number:02d}")
        log.info("%s: downloaded a %.1f MB clip for scene %s", label, path.stat().st_size / 1_000_000, scene.number)
        return Visual(scene.number, "video", path, self.name, source, query)
