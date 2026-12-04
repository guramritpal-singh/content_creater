"""Replicate: text to image and text to video through its predictions API.

Protocol (from Replicate's docs): official models ("owner/name") are run with
POST /v1/models/{owner}/{name}/predictions, community models ("owner/name:version") with
POST /v1/predictions. The prediction is polled until it is succeeded, failed or canceled. Output
files are served from replicate.delivery and need the Authorization header.
"""

import logging
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.prompts import build_prompt
from content_creater_flow.media.visuals.types import Kind, ProviderUnavailable, Visual, VisualError
from content_creater_flow.models import Scene

log = logging.getLogger(__name__)

API = "https://api.replicate.com/v1"
WORKING = ("starting", "processing")


class ReplicateProvider:
    name = "replicate"

    def __init__(self, settings: PipelineSettings, kind: Kind) -> None:
        self.cfg = settings.visuals
        self.kind = kind
        replicate = settings.visuals.replicate
        self.model = replicate.image_model if kind == "image" else replicate.video_model
        self.extra_input = dict(replicate.image_input if kind == "image" else replicate.video_input)

    def unavailable_reason(self) -> str | None:
        return None if os.getenv("REPLICATE_API_TOKEN") else "REPLICATE_API_TOKEN is not set"

    def _headers(self, **extra: str) -> dict:
        return {
            "Authorization": f"Bearer {os.environ['REPLICATE_API_TOKEN']}",
            "Content-Type": "application/json",
            **extra,
        }

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        if reason := self.unavailable_reason():
            raise ProviderUnavailable(reason)

        prompt = build_prompt(scene, self.cfg.style)
        log.info("Replicate %s for scene %s: model %s, prompt %d chars", self.kind, scene.number, self.model, len(prompt))
        started = time.monotonic()

        body: dict = {"input": {**self.extra_input, "prompt": prompt}}
        if ":" in self.model:  # a community model pinned to a version
            url = f"{API}/predictions"
            body["version"] = self.model
        else:
            url = f"{API}/models/{self.model}/predictions"

        created = http.request(
            "POST", url, headers=self._headers(Prefer="wait=30"), json=body, timeout=45
        )
        if created.status_code not in (200, 201):
            raise VisualError(f"Replicate refused the request ({created.status_code}): {created.text[:200]}")
        prediction = self._wait(created.json(), started)

        media_url = http.find_media_url(prediction.get("output"))
        if not media_url:
            raise VisualError("Replicate finished without a file link")

        host = urlparse(media_url).hostname or ""
        needs_auth = host.endswith(("replicate.delivery", "replicate.com"))
        path = http.download(
            media_url, dest_dir / f"scene_{scene.number:02d}", headers=self._headers() if needs_auth else None
        )
        if self.kind == "image":
            path = http.normalize_image(path)
        log.info("Replicate scene %s ready in %.0fs (%s)", scene.number, time.monotonic() - started, path.name)
        return Visual(scene.number, self.kind, path, self.name, self.model, prompt)

    def _wait(self, prediction: dict, started: float) -> dict:
        delay = 2.0
        while prediction.get("status") in WORKING:
            if time.monotonic() - started > self.cfg.timeout_seconds:
                raise VisualError(f"Replicate did not finish within {self.cfg.timeout_seconds}s")
            http.sleep(delay)
            delay = min(delay * 1.5, 8)
            poll_url = (prediction.get("urls") or {}).get("get") or f"{API}/predictions/{prediction['id']}"
            response = http.request("GET", poll_url, headers=self._headers())
            if not response.ok:
                raise VisualError(f"Replicate status check failed ({response.status_code}): {response.text[:200]}")
            prediction = response.json()

        status = prediction.get("status")
        if status != "succeeded":
            raise VisualError(f"Replicate {status}: {prediction.get('error') or 'no reason given'}")
        return prediction
