"""Read a web page as plain text, safely.

An agent decides which addresses to open, and page text is untrusted, so this is strict: only public
web addresses (no localhost, private networks or cloud metadata addresses), only http and https on the
usual ports, every redirect checked again, a size limit, a time limit, and text only (no scripts).
"""

import ipaddress
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

MAX_BYTES = 300_000  # of the page that is downloaded
MAX_TEXT = 6_000  # characters of text handed to the agent
MAX_REDIRECTS = 3
TIMEOUT = 15
ALLOWED_PORTS = {None, 80, 443}
ALLOWED_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
REDIRECTS = {301, 302, 303, 307, 308}
USER_AGENT = "ContentCreatorResearchBot/1.0"
# Names that mean "this machine or this network", whatever a resolver says about them.
_LOCAL_NAMES = {"localhost"}
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")
_DROP = ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "iframe")


class FetchError(Exception):
    """A page could not be read. The message is meant to be read by the agent."""


class UnsafeURL(FetchError):
    """The address is not one an agent may open."""


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    truncated: bool


def _resolve(host: str) -> list[str]:
    """The IP addresses a host name points to."""
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})
    except socket.gaierror as exc:
        raise FetchError("That site could not be found.") from exc


def check_url(url: str) -> str:
    """The address if an agent may open it; UnsafeURL (or FetchError) otherwise."""
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL("Only http and https addresses can be read.")
    if not parts.hostname:
        raise UnsafeURL("That is not a complete web address.")
    if parts.username or parts.password:
        raise UnsafeURL("Addresses with a username or password are not allowed.")
    try:
        port = parts.port
    except ValueError as exc:
        raise UnsafeURL("That is not a valid web address.") from exc
    if port not in ALLOWED_PORTS:
        raise UnsafeURL("Only the standard web ports (80 and 443) can be used.")

    host = parts.hostname.rstrip(".").lower()
    if host in _LOCAL_NAMES or host.endswith(_LOCAL_SUFFIXES):
        raise UnsafeURL("That address is on a private or local network, which is not allowed.")
    try:
        addresses = [str(ipaddress.ip_address(host))]  # the address is already an IP
    except ValueError:
        addresses = _resolve(host)
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise UnsafeURL("That address is on a private or local network, which is not allowed.")
    return parts.geturl()


def _extract(url: str, source: str, content_type: str, truncated: bool) -> Page:
    if content_type == "text/plain":
        title, text = "", source
    else:
        soup = BeautifulSoup(source, "html.parser")
        title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
        for tag in soup(_DROP):
            tag.decompose()
        body = soup.find("article") or soup.find("main") or soup.body or soup
        text = body.get_text(" ")
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_TEXT:
        text, truncated = text[:MAX_TEXT].rstrip() + " ...", True
    return Page(url=url, title=re.sub(r"\s+", " ", title)[:200], text=text, truncated=truncated)


def fetch_page(url: str, client: httpx.Client | None = None) -> Page:
    """The page's text. Raises FetchError (UnsafeURL for addresses that are not allowed)."""
    owned = client is None
    client = client or httpx.Client(
        timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"}
    )
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            check_url(current)  # again for every redirect, so a public page cannot bounce us inside
            with client.stream("GET", current) as response:
                if response.status_code in REDIRECTS:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("The site redirected without saying where.")
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise FetchError(f"The site answered {response.status_code}.")
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type and content_type not in ALLOWED_TYPES:
                    raise FetchError(f"That is not a web page ({content_type}).")
                data, truncated = bytearray(), False
                for chunk in response.iter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        truncated = True
                        break
                source = bytes(data[:MAX_BYTES]).decode(response.encoding or "utf-8", errors="replace")
                return _extract(current, source, content_type or "text/html", truncated)
        raise FetchError("The site redirected too many times.")
    except httpx.TimeoutException as exc:
        raise FetchError("The site took too long to answer.") from exc
    except httpx.HTTPError as exc:
        raise FetchError("That site could not be read.") from exc
    finally:
        if owned:
            client.close()
