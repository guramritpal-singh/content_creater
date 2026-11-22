"""HTTP helpers shared by the visual providers: retries, finding a file URL, saving downloads."""

import logging
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image

from content_creater_flow.media.visuals.types import VisualError

log = logging.getLogger(__name__)

sleep = time.sleep  # a name of our own, so tests can skip the waiting
RETRY_STATUSES = {429, 500, 502, 503, 504}
MEDIA_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov")
CONTENT_SUFFIX = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}


_KEY_PARAM = re.compile(r"(key=)[^&\s'\"]+", re.IGNORECASE)


def _safe(exc: Exception) -> str:
    """An error's text without any `key=` value (Pixabay takes its key in the URL)."""
    return _KEY_PARAM.sub(r"\1***", str(exc))


def _retry_after(response: requests.Response) -> float | None:
    try:
        return min(float(response.headers.get("Retry-After", "")), 60)
    except ValueError:
        return None


def request(method: str, url: str, *, retries: int = 3, timeout: float = 60, **kwargs) -> requests.Response:
    """Like requests.request, but retries rate limits, server errors and network hiccups."""
    host = urlparse(url).netloc
    for attempt in range(retries + 1):
        try:
            response = requests.request(method, url, timeout=timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt == retries:
                raise VisualError(f"could not reach {host}: {_safe(exc)}") from None
            log.warning("%s unreachable (%s); retrying", host, _safe(exc))
            sleep(min(2**attempt * 2, 30))
            continue
        if response.status_code in RETRY_STATUSES and attempt < retries:
            wait = _retry_after(response) or min(2**attempt * 2, 30)
            log.warning("%s answered %s; retrying in %.0fs", host, response.status_code, wait)
            sleep(wait)
            continue
        return response
    raise AssertionError("unreachable")  # pragma: no cover


def find_media_url(data: object) -> str | None:
    """The first file URL anywhere in an API answer, whatever its shape.

    fal.ai answers {"images": [{"url": ...}]} or {"video": {"url": ...}}, and Replicate's output is
    a string, a list or an object depending on the model, so we look for the URL instead of
    assuming a layout. A URL that ends like a media file wins over other links.
    """
    urls: list[str] = []

    def walk(value: object) -> None:
        if isinstance(value, str):
            if value.startswith(("http://", "https://")):
                urls.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    for url in urls:
        if urlparse(url).path.lower().endswith(MEDIA_SUFFIXES):
            return url
    return urls[0] if urls else None


def download(url: str, dest_base: Path, headers: dict | None = None, timeout: float = 180) -> Path:
    """Save a file next to `dest_base`, choosing the extension from what the server says it is.

    Written to a temporary name first, so an interrupted run never leaves a half file that
    looks finished.
    """
    response = request("GET", url, headers=headers or {}, timeout=timeout)
    if not response.ok:
        raise VisualError(f"download failed ({response.status_code}) from {urlparse(url).netloc}")
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    suffix = CONTENT_SUFFIX.get(content_type) or Path(urlparse(url).path).suffix.lower() or ".bin"
    final = dest_base.with_suffix(suffix)
    final.parent.mkdir(parents=True, exist_ok=True)
    partial = final.with_name(final.name + ".part")
    partial.write_bytes(response.content)
    partial.replace(final)
    return final


def normalize_image(path: Path) -> Path:
    """ffmpeg is happiest with PNG or JPEG; convert anything else (such as WebP) to PNG."""
    if path.suffix.lower() in (".png", ".jpg", ".jpeg"):
        return path
    converted = path.with_suffix(".png")
    try:
        with Image.open(path) as image:
            image.convert("RGB").save(converted)
    except Exception as exc:  # noqa: BLE001 - any decoding failure means a bad image
        path.unlink(missing_ok=True)
        raise VisualError(f"the generated image could not be read: {exc}") from exc
    path.unlink(missing_ok=True)
    return converted
