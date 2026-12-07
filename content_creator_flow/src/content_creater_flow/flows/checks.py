"""Checks on what the agents write: plain code, no model involved.

Each check returns a list of problems in plain words (empty means fine). The flow feeds them back to
the agent as revision notes. A check complains only when it is sure: if it cannot find something to
measure (say, the title in free-form packaging text), it says nothing rather than risk a false alarm.
"""

import re
from collections import Counter

from content_creater_flow.models import Storyboard

WORDS_PER_MINUTE = 150
TOLERANCE = 0.15  # how far the script and the scenes may be from the requested length
MIN_COVERAGE = 0.85  # how much of the script must be spoken in the scenes
MAX_TITLE = 60
MIN_TAGS = 5
MAX_PREVIOUS = 12_000  # characters of the earlier attempt shown to the agent

_WORD = re.compile(r"[A-Za-z0-9À-ɏ']+")


def _words(text: str) -> list[str]:
    return [w.lower().strip("'") for w in _WORD.findall(text or "")]


def _numbers(values: list[int]) -> str:
    return ", ".join(str(v) for v in values)


def check_script(script: str, minutes: int) -> list[str]:
    count = len(_words(script))
    if count == 0:
        return ["The script is empty."]
    target = minutes * WORDS_PER_MINUTE
    low, high = round(target * (1 - TOLERANCE)), round(target * (1 + TOLERANCE))
    if count < low:
        return [f"The script is {count} words, but about {target} are needed for {minutes} minute(s) "
                f"(at {WORDS_PER_MINUTE} words a minute). Add about {target - count} words of substance, without padding."]
    if count > high:
        return [f"The script is {count} words, but about {target} are needed for {minutes} minute(s) "
                f"(at {WORDS_PER_MINUTE} words a minute). Cut about {count - target} words."]
    return []


def check_storyboard(storyboard: Storyboard, script: str, minutes: int) -> list[str]:
    scenes = storyboard.scenes
    if not scenes:
        return ["The storyboard has no scenes."]
    problems: list[str] = []

    numbers = [s.number for s in scenes]
    if numbers != list(range(1, len(scenes) + 1)):
        problems.append(f"Scene numbers must run 1 to {len(scenes)} in order; they are {_numbers(numbers)}.")

    for label, missing in (
        ("narration", [s.number for s in scenes if not s.narration.strip()]),
        ("visual direction", [s.number for s in scenes if not s.visual_direction.strip()]),
        ("footage keywords", [s.number for s in scenes if not s.footage_keywords]),
    ):
        if missing:
            problems.append(f"Scene(s) {_numbers(missing)} have no {label}.")

    target = minutes * 60
    total = sum(max(s.duration_seconds, 0) for s in scenes)
    if total < target * (1 - TOLERANCE) or total > target * (1 + TOLERANCE):
        problems.append(f"The scene durations add up to {total} seconds, but the video should run about {target} seconds "
                        f"({minutes} minute(s)). Adjust the durations.")

    script_words = Counter(_words(script))
    if script_words:
        spoken = Counter(_words(" ".join(s.narration for s in scenes)))
        covered = sum((script_words & spoken).values()) / sum(script_words.values())
        if covered < MIN_COVERAGE:
            problems.append(f"The scenes' narration covers only {round(covered * 100)}% of the script. Every line of the script "
                            "must be spoken in some scene, word for word; do not summarise or drop lines.")
    return problems


def _section(markdown: str, *words: str) -> list[str]:
    """The lines under the first heading (or bold line) that mentions one of `words`, up to the next heading."""
    lines, found = [], False
    for line in (markdown or "").splitlines():
        heading = re.match(r"^\s{0,3}(?:#{1,6}\s*(.+?)|\*\*(.+?)\*\*:?)\s*$", line)
        if heading:
            text = (heading.group(1) or heading.group(2)).lower()
            if found:
                break
            found = any(w in text for w in words)
            continue
        if found:
            lines.append(line)
    return lines


def check_package(package: str) -> list[str]:
    problems: list[str] = []
    for line in _section(package, "best title", "chosen title", "recommended title"):
        title = re.sub(r"^\s*(?:[-*>]|\d+[.)])\s*", "", line).strip().strip("*_`\"'")
        if title:
            title = re.split(r"\s[-–—]\s", title)[0].strip().strip("*_`\"'")
            if len(title) > MAX_TITLE:
                problems.append(f"The chosen title is {len(title)} characters; keep it under {MAX_TITLE}.")
            break
    tag_lines = _section(package, "tags")
    if tag_lines:
        tags = [t.strip(" #*-") for line in tag_lines for t in re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).split(",")]
        tags = [t for t in tags if t]
        if len(tags) < MIN_TAGS:
            problems.append(f"Only {len(tags)} tag(s) were given; give at least {MIN_TAGS} (10 to 15 is best).")
    return problems


_URL = re.compile(r"https?://[^\s<>\")\]]+")


def _normal_url(url: str) -> str:
    return url.rstrip(".,;:!?'*").rstrip("/").lower()


def urls_in(text: str) -> set[str]:
    return set(_URL.findall(text or ""))


def check_sources(brief: str, seen_urls: set[str]) -> list[str]:
    """Addresses in the brief that the agent never saw in a search or read. Those were made up."""
    seen = {_normal_url(u) for u in seen_urls}
    invented = []
    for url in _URL.findall(brief or ""):
        if _normal_url(url) not in seen and url not in invented:
            invented.append(url)
    if not invented:
        return []
    shown = ", ".join(invented[:3]) + (f" and {len(invented) - 3} more" if len(invented) > 3 else "")
    return [f"The brief cites web addresses that did not come from your searches: {shown}. "
            "Cite only addresses that web_search or read_web_page returned, or remove them."]


def check_step(key: str, result, *, script: str, minutes: int) -> list[str]:
    """The problems with one step's output. `result` is the storyboard for that step, text for the others."""
    if key == "script":
        return check_script(result, minutes)
    if key == "storyboard":
        return check_storyboard(result, script, minutes)
    if key == "packaging":
        return check_package(result)
    return []


def revision_notes(problems: list[str], previous: str) -> str:
    """What the agent is told when its answer was not accepted: the problems and its own earlier attempt."""
    shown = previous if len(previous) <= MAX_PREVIOUS else previous[:MAX_PREVIOUS] + "\n... (cut)"
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        "REVISION: your previous attempt was not accepted. Fix every problem listed below, keep what already works, "
        "and return the complete corrected answer in the same format as before.\n\n"
        f"PROBLEMS:\n{listed}\n\n"
        f"YOUR PREVIOUS ATTEMPT:\n{shown}"
    )
