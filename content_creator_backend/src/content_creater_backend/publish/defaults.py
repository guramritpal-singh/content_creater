"""A starting title, description and tags for a video, read from the packaging step's markdown.

The packaging agent writes free-form markdown, so this looks for the usual headings and falls back
to the topic when it cannot find something. Everything is editable before publishing.
"""

import re

_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s*(.+?)|\*\*(.+?)\*\*:?)\s*$")


def _strip(text: str) -> str:
    return text.strip().strip("*_`\"'“”").strip()


def _sections(markdown: str) -> list[tuple[str, list[str]]]:
    """(heading text, the lines under it) for each heading or bold line standing on its own."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in markdown.splitlines():
        match = _HEADING.match(line)
        text = (match.group(1) or match.group(2)) if match else ""
        if match and len(text) < 80:
            sections.append((text.rstrip(":").lower(), []))
        else:
            sections[-1][1].append(line)
    return sections


def _find(sections: list[tuple[str, list[str]]], *words: str) -> list[str]:
    for heading, lines in sections:
        if any(w in heading for w in words):
            return lines
    return []


def from_package(markdown: str, topic: str) -> dict:
    sections = _sections(markdown or "")

    title = ""
    for line in _find(sections, "best title", "chosen title", "recommended title"):
        text = re.sub(r"^\s*(?:[-*>]|\d+[.)])\s*", "", line)
        if _strip(text):
            title = _strip(text.split(" - ")[0].split(" — ")[0])
            break
    if not title:
        for line in _find(sections, "title"):
            match = re.match(r"^\s*(?:[-*]|1[.)])\s*(.+)$", line)
            if match:
                title = _strip(match.group(1))
                break

    description = "\n".join(_find(sections, "description")).strip()

    tags: list[str] = []
    for line in _find(sections, "tags"):
        cleaned = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).replace("#", "")
        tags += [_strip(t) for t in cleaned.split(",") if _strip(t)]

    return {
        "title": (title or topic)[:100],
        "description": description[:5000],
        "tags": tags[:30],
    }
