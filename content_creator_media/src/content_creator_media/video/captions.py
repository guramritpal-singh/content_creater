"""Subtitles that follow the narration: short phrases, shown while they are spoken.

The scene's narration text is cut into phrases at sentence ends and commas, and each phrase is
shown from the moment it is spoken until the next one starts. Exact word timings are not available
from the voice service, so they are estimated: every word gets a share of the audio's length in
proportion to its length, with extra time after punctuation, where a speaker pauses. That is
close enough to read as synchronised, and costs nothing extra.
"""

import textwrap
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from content_creator_media.config.pipeline import VideoSettings

SPEECH_FONTS = [
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

LEAD = 0.12  # speech starts a moment into the audio
TAIL = 0.12
# Extra "length" a punctuation mark adds to the word before it, to model the pause after it.
PAUSE = {".": 6.0, "!": 6.0, "?": 6.0, "…": 5.0, ";": 3.5, ":": 3.5, ",": 2.5, "—": 2.5}
SENTENCE_END = ".!?…"
SOFT_BREAK = ",;:—"


@dataclass(frozen=True)
class Phrase:
    text: str
    start: float
    end: float


def _weight(word: str) -> float:
    core = word.strip(".!?…,;:—\"'()[]")
    return len(core) + 1.5 + PAUSE.get(word[-1], 0.0)


def split_phrases(narration: str, duration: float, cfg: VideoSettings) -> list[Phrase]:
    """The narration as timed phrases, for audio that lasts `duration` seconds."""
    words = narration.split()
    if not words or duration <= 0:
        return []
    cap = cfg.caption
    line = cap.speech_max_chars_per_line
    hard_limit = line * 2 - 4  # two lines at most
    soft_floor = line * 0.6  # break at a comma only once there is something worth showing

    groups: list[list[str]] = []
    current: list[str] = []
    for word in words:
        if current and len(" ".join(current + [word])) > hard_limit:
            groups.append(current)
            current = []
        current.append(word)
        last = word[-1]
        if last in SENTENCE_END or (last in SOFT_BREAK and len(" ".join(current)) >= soft_floor):
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    speaking = max(duration - LEAD - TAIL, duration * 0.5)
    offset = min(LEAD, duration * 0.2)
    weights = [sum(_weight(w) for w in g) for g in groups]
    total = sum(weights)
    phrases, elapsed = [], 0.0
    for i, (group, weight) in enumerate(zip(groups, weights)):
        start = offset + speaking * elapsed / total
        elapsed += weight
        end = offset + speaking * elapsed / total
        if i == len(groups) - 1:
            end = duration  # the last phrase stays until the scene ends
        phrases.append(Phrase(" ".join(group), start, end))
    return phrases


def _font(size: int, custom_path: str | None) -> ImageFont.ImageFont:
    for candidate in ([custom_path] if custom_path else []) + SPEECH_FONTS:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def render_phrase(text: str, path: Path, cfg: VideoSettings) -> tuple[Path, int, int]:
    """A small transparent PNG: the phrase on a rounded, semi-transparent box. Returns its size."""
    cap = cfg.caption
    size = max(12, round(cap.speech_font_size * cfg.height / 1080))  # looks the same at any resolution
    font = _font(size, cap.font_path)
    lines = textwrap.wrap(text, width=cap.speech_max_chars_per_line) or [text]
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    line_height = round(size * 1.3)
    pad_x, pad_y, radius = round(size * 0.55), round(size * 0.3), round(size * 0.35)
    text_width = max(probe.textlength(line, font=font) for line in lines)
    width = int(text_width + 2 * pad_x)
    height = line_height * len(lines) + 2 * pad_y

    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    box = (*ImageColor.getrgb(cap.band_color), round(255 * cap.speech_box_opacity))
    draw.rounded_rectangle([0, 0, width - 1, height - 1], radius=radius, fill=box)
    color = (*ImageColor.getrgb(cap.text_color), 255)
    shadow = (0, 0, 0, 150)
    for i, line in enumerate(lines):
        x = (width - probe.textlength(line, font=font)) / 2
        y = pad_y + i * line_height + (line_height - size) / 2 - size * 0.08
        draw.text((x + 1, y + 1), line, font=font, fill=shadow)
        draw.text((x, y), line, font=font, fill=color)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path, width, height


def overlay_y(height: int, box_height: int, cfg: VideoSettings) -> int:
    cap = cfg.caption
    margin = round(cap.speech_margin * cfg.height / 1080)
    if cap.position == "top":
        return margin
    if cap.position == "center":
        return (cfg.height - box_height) // 2
    return cfg.height - box_height - margin
