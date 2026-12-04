"""fal.ai: text to image and text to video through its queue REST API.

Protocol (from fal's docs): POST the model input to queue.fal.run/{model}, then poll the returned
status_url until the request is COMPLETED, then GET the response_url. A failed request is also
reported as COMPLETED, with `error` / `error_type` on the status. Results are only kept for a short
time, so the file is downloaded straight away.
"""

import logging
import os
import time
from pathlib import Path

from content_creater_flow.config.pipeline import PipelineSettings
from content_creater_flow.media.visuals import http
from content_creater_flow.media.visuals.prompts import build_prompt
from content_creater_flow.media.visuals.types import Kind, ProviderUnavailable, Visual, VisualError
from content_creater_flow.models import Scene

log = logging.getLogger(__name__)

QUEUE_URL = "https://queue.fal.run/{model}"


class FalProvider:
    name = "fal"

    def __init__(self, settings: PipelineSettings, kind: Kind) -> None:
        self.cfg = settings.visuals
        self.kind = kind
        fal = settings.visuals.fal
        self.model = fal.image_model if kind == "image" else fal.video_model
        self.extra_input = dict(fal.image_input if kind == "image" else fal.video_input)

    def unavailable_reason(self) -> str | None:
        return None if os.getenv("FAL_KEY") else "FAL_KEY is not set"

    def _headers(self) -> dict:
        return {"Authorization": f"Key {os.environ['FAL_KEY']}", "Content-Type": "application/json"}

    def generate(self, scene: Scene, dest_dir: Path) -> Visual:
        if reason := self.unavailable_reason():
            raise ProviderUnavailable(reason)

        prompt = build_prompt(scene, self.cfg.style)
        log.info("fal.ai %s for scene %s: model %s, prompt %d chars", self.kind, scene.number, self.model, len(prompt))
        started = time.monotonic()

        submitted = http.request(
            "POST",
            QUEUE_URL.format(model=self.model),
            headers=self._headers(),
            json={**self.extra_input, "prompt": prompt},
        )
        if not submitted.ok:
            raise VisualError(f"fal.ai refused the request ({submitted.status_code}): {submitted.text[:200]}")
        queued = submitted.json()
        status_url, response_url = queued.get("status_url"), queued.get("response_url")
        if not status_url or not response_url:
            raise VisualError("fal.ai did not return links to follow the request")

        self._wait(status_url, started)

        result = http.request("GET", response_url, headers=self._headers())
        if not result.ok:
            raise VisualError(f"fal.ai could not return the result ({result.status_code}): {result.text[:200]}")
        media_url = http.find_media_url(result.json())
        if not media_url:
            raise VisualError("fal.ai answered without an image or video link")

        # fal's file links are public, so the key is deliberately not sent to the file host.
        path = http.download(media_url, dest_dir / f"scene_{scene.number:02d}")
        if self.kind == "image":
            path = http.normalize_image(path)
        log.info("fal.ai scene %s ready in %.0fs (%s)", scene.number, time.monotonic() - started, path.name)
        return Visual(scene.number, self.kind, path, self.name, self.model, prompt)

    def _wait(self, status_url: str, started: float) -> None:
        delay = 2.0
        while True:
            if time.monotonic() - started > self.cfg.timeout_seconds:
                raise VisualError(f"fal.ai did not finish within {self.cfg.timeout_seconds}s")
            response = http.request("GET", status_url, headers=self._headers())
            if response.status_code == 202:
                pass  # queued or running
            elif response.ok:
                body = response.json()
                if body.get("error"):
                    raise VisualError(f"fal.ai failed: {body.get('error_type', 'error')}: {body['error']}")
                if body.get("status") == "COMPLETED":
                    return
            else:
                raise VisualError(f"fal.ai status check failed ({response.status_code}): {response.text[:200]}")
            http.sleep(delay)
            delay = min(delay * 1.5, 8)
