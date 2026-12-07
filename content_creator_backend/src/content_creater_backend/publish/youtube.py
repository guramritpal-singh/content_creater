"""YouTube, through the Data API: Google sign-in (OAuth) and resumable uploads.

The app's own OAuth client (ID and secret from the Google Cloud console) is saved on the Settings
page. The user's sign-in produces a refresh token, which is kept encrypted in the database.
"""

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlencode

import requests

from content_creater_backend.settings import credentials
from content_creater_backend.publish.types import (
    NotConnected,
    PublishError,
    PublishMeta,
    UploadResult,
)

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
TOKEN_KEY = "token:youtube"
CHUNK = 8 * 1024 * 1024  # must be a multiple of 256 KiB
CATEGORY = "22"  # People and Blogs
MAX_ATTEMPTS = 5

sleep = time.sleep  # tests replace this so retries do not wait

REASONS = {
    "quotaExceeded": "YouTube's daily upload quota for this app is used up. Try again tomorrow.",
    "uploadLimitExceeded": "Your channel has reached YouTube's upload limit for now.",
    "forbidden": "YouTube refused the upload. Check that the channel is allowed to upload videos.",
    "youtubeSignupRequired": "The Google account has no YouTube channel yet.",
    "invalidTitle": "YouTube did not accept the title.",
    "invalidDescription": "YouTube did not accept the description.",
    "invalidTags": "YouTube did not accept the tags.",
}


def _clean(text: str) -> str:
    return text.replace("<", "(").replace(">", ")")  # YouTube rejects angle brackets


def _error_text(response: requests.Response) -> str:
    try:
        data = response.json().get("error", {})
        reason = (data.get("errors") or [{}])[0].get("reason", "")
        return REASONS.get(reason) or data.get("message") or f"YouTube answered {response.status_code}"
    except (ValueError, AttributeError):
        return f"YouTube answered {response.status_code}"


def _call(method: str, url: str, **kwargs) -> requests.Response:
    try:
        return requests.request(method, url, timeout=kwargs.pop("timeout", 60), **kwargs)
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise PublishError("Could not reach Google. Check the connection and try again.") from exc


class YouTubeProvider:
    name = "youtube"
    label = "YouTube"

    # ---- setup and connection ----

    def _client(self) -> tuple[str, str] | None:
        client_id, secret = os.getenv("YOUTUBE_CLIENT_ID"), os.getenv("YOUTUBE_CLIENT_SECRET")
        return (client_id, secret) if client_id and secret else None

    def setup_status(self) -> dict:
        if self._client() is None:
            return {
                "configured": False,
                "problem": "Add the YouTube OAuth client ID and secret under Settings, Connectors.",
            }
        return {"configured": True, "problem": None}

    def _tokens(self) -> dict | None:
        return credentials.load_json(TOKEN_KEY)

    def connection(self) -> dict:
        setup = self.setup_status()
        if not setup["configured"]:
            return {"connected": False, "account": None, "problem": setup["problem"]}
        tokens = self._tokens()
        if not tokens:
            return {"connected": False, "account": None, "problem": None}
        return {"connected": True, "account": tokens.get("account"), "problem": None}

    # ---- sign-in ----

    def auth_url(self, state: str, redirect_uri: str) -> str:
        client = self._client()
        if client is None:
            raise NotConnected(self.setup_status()["problem"])
        query = urlencode({
            "client_id": client[0], "redirect_uri": redirect_uri, "response_type": "code",
            "scope": SCOPES, "access_type": "offline", "prompt": "consent", "state": state,
        })
        return f"{AUTH_URL}?{query}"

    def finish_auth(self, code: str, redirect_uri: str) -> str:
        client = self._client()
        if client is None:
            raise NotConnected(self.setup_status()["problem"])
        response = _call("POST", TOKEN_URL, data={
            "code": code, "client_id": client[0], "client_secret": client[1],
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
        })
        if not response.ok:
            raise PublishError(f"Google did not accept the sign-in: {_error_text(response)}")
        data = response.json()
        if not data.get("refresh_token"):
            raise PublishError(
                "Google did not give long-term access. Remove this app at myaccount.google.com/permissions and connect again."
            )
        tokens = {
            "access_token": data["access_token"],
            "refresh_token": data["refresh_token"],
            "expires_at": time.time() + int(data.get("expires_in", 3600)),
            "account": "YouTube account",
        }
        tokens["account"] = self._channel_name(tokens["access_token"]) or tokens["account"]
        credentials.save_json(TOKEN_KEY, tokens)
        log.info("Connected YouTube account %r", tokens["account"])
        return tokens["account"]

    def _channel_name(self, access_token: str) -> str | None:
        response = _call("GET", CHANNELS_URL, params={"part": "snippet", "mine": "true"},
                         headers={"Authorization": f"Bearer {access_token}"})
        if response.ok:
            items = response.json().get("items") or []
            if items:
                return items[0].get("snippet", {}).get("title")
        return None

    def disconnect(self) -> None:
        tokens = self._tokens()
        if tokens:
            try:  # best effort: tell Google too, so the access really is gone
                requests.request("POST", REVOKE_URL, params={"token": tokens.get("refresh_token", "")}, timeout=15)
            except requests.RequestException:
                pass
        credentials.delete_json(TOKEN_KEY)
        log.info("Disconnected the YouTube account")

    def _access_token(self) -> str:
        tokens = self._tokens()
        client = self._client()
        if not tokens or client is None:
            raise NotConnected("YouTube is not connected. Connect it under Publish, Connections.")
        if tokens["expires_at"] - time.time() > 60:
            return tokens["access_token"]
        response = _call("POST", TOKEN_URL, data={
            "refresh_token": tokens["refresh_token"], "client_id": client[0],
            "client_secret": client[1], "grant_type": "refresh_token",
        })
        if not response.ok:
            raise NotConnected("YouTube access has expired or was removed. Connect it again under Publish, Connections.")
        data = response.json()
        tokens = {**tokens, "access_token": data["access_token"],
                  "expires_at": time.time() + int(data.get("expires_in", 3600))}
        credentials.save_json(TOKEN_KEY, tokens)
        return tokens["access_token"]

    # ---- upload ----

    def _start_session(self, size: int, meta: PublishMeta) -> str:
        body = {
            "snippet": {
                "title": _clean(meta.title)[:100], "description": _clean(meta.description)[:5000],
                "tags": _tags(meta.tags), "categoryId": CATEGORY,
            },
            "status": {"privacyStatus": meta.visibility, "selfDeclaredMadeForKids": meta.made_for_kids},
        }
        response = _call(
            "POST", UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
            headers={
                "Authorization": f"Bearer {self._access_token()}",
                "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4",
            },
        )
        if not response.ok or not response.headers.get("Location"):
            raise PublishError(_error_text(response))
        return response.headers["Location"]

    def _ask_offset(self, session_url: str, size: int) -> tuple[int, UploadResult | None]:
        """How much of the file YouTube already has. Returns (offset, result if it was complete)."""
        response = _call("PUT", session_url, headers={"Content-Length": "0", "Content-Range": f"bytes */{size}"})
        if response.status_code in (200, 201):
            return size, _result(response)
        if response.status_code == 308:
            return _offset_from(response), None
        raise PublishError(_error_text(response))

    def upload(self, video: Path, meta: PublishMeta, progress: Callable[[int], None],
               resume_url: str | None, on_session: Callable[[str], None]) -> UploadResult:
        size = video.stat().st_size
        if size == 0:
            raise PublishError("The video file is empty.")
        session, offset = resume_url, 0
        if session:
            try:
                offset, done = self._ask_offset(session, size)
                if done:
                    return done
                log.info("Resuming the YouTube upload at %.0f%%", 100 * offset / size)
            except PublishError:
                session = None  # the session expired: start over
        if not session:
            session, offset = self._start_session(size, meta), 0
            on_session(session)

        failures = 0
        with video.open("rb") as handle:
            while True:
                handle.seek(offset)
                chunk = handle.read(CHUNK)
                end = offset + len(chunk) - 1
                try:
                    response = _call(
                        "PUT", session, data=chunk, timeout=300,
                        headers={"Content-Length": str(len(chunk)),
                                 "Content-Range": f"bytes {offset}-{end}/{size}"},
                    )
                    retry = response.status_code >= 500
                except PublishError:
                    retry = True
                if retry:
                    failures += 1
                    if failures >= MAX_ATTEMPTS:
                        raise PublishError("The upload kept failing. Retry to continue from where it stopped.")
                    sleep(min(2 ** failures, 30))
                    try:
                        offset, done = self._ask_offset(session, size)
                    except PublishError:
                        continue  # could not even ask; try the chunk again (the failure count keeps rising)
                    if done:
                        return done
                    continue
                failures = 0
                if response.status_code in (200, 201):
                    progress(100)
                    return _result(response)
                if response.status_code == 308:
                    offset = _offset_from(response)
                    progress(min(99, round(100 * offset / size)))
                    continue
                raise PublishError(_error_text(response))


def _tags(tags: list[str]) -> list[str]:
    kept, total = [], 0
    for tag in (t.strip() for t in tags):
        if tag and total + len(tag) + 1 <= 480:  # YouTube allows about 500 characters in all
            kept.append(_clean(tag)[:100])
            total += len(tag) + 1
    return kept


def _offset_from(response: requests.Response) -> int:
    """The next byte YouTube wants, from a `Range: bytes=0-N` header (none means nothing yet)."""
    header = response.headers.get("Range", "")
    return int(header.split("-")[-1]) + 1 if header.startswith("bytes=") else 0


def _result(response: requests.Response) -> UploadResult:
    video_id = response.json().get("id")
    if not video_id:
        raise PublishError("YouTube finished the upload but did not return a video.")
    return UploadResult(video_id, f"https://www.youtube.com/watch?v={video_id}")
