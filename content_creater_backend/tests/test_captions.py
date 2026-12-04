"""Speech subtitles: phrases cut from the narration, timed to the audio, drawn small."""

import subprocess

from PIL import Image

from content_creater_flow.config.pipeline import VideoSettings
from content_creater_flow.media.video import assemble, captions
from content_creater_flow.models import Scene

TEXT = "Light from the sun looks white, but it hides every colour. When it hits our air, blue bounces the most!"


def test_phrases_follow_sentences_and_cover_the_audio():
    cfg = VideoSettings()
    phrases = captions.split_phrases(TEXT, 8.0, cfg)
    assert " ".join(p.text for p in phrases) == TEXT
    assert len(phrases) >= 3 and all(len(p.text) <= 80 for p in phrases)
    assert phrases[0].start < 0.3 and phrases[-1].end == 8.0
    assert all(a.end == b.start for a, b in zip(phrases, phrases[1:]))  # no gaps, no flicker


def test_nothing_to_show_for_empty_narration():
    assert captions.split_phrases("  ", 5.0, VideoSettings()) == []


def test_the_caption_box_is_small_not_a_full_width_band(tmp_path):
    cfg = VideoSettings()
    _, w, h = captions.render_phrase("Blue bounces the most!", tmp_path / "p.png", cfg)
    assert w < cfg.width * 0.6 and h < 140
    assert Image.open(tmp_path / "p.png").size == (w, h)


def test_a_real_scene_shows_each_phrase_only_while_it_is_spoken(tmp_path):
    cfg = VideoSettings(width=640, height=360, fps=10)
    scene = Scene(number=1, narration="First phrase here. Second phrase there.", visual_direction="v", duration_seconds=4)
    out = assemble.render_scene(scene, None, tmp_path, tmp_path / "s.mp4", cfg)

    def bottom_brightness(t):
        png = tmp_path / f"f{t}.png"
        subprocess.run([assemble.FFMPEG, "-y", "-loglevel", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", str(png)], check=True)
        return Image.open(png).convert("L").crop((0, 250, 640, 340)).getextrema()[1]

    assert bottom_brightness(0.6) > 150  # first phrase on screen
    assert bottom_brightness(3.5) > 150  # second phrase on screen
    first = Image.open(tmp_path / "f0.6.png").convert("L").crop((0, 250, 640, 340)).tobytes()
    second = Image.open(tmp_path / "f3.5.png").convert("L").crop((0, 250, 640, 340)).tobytes()
    assert first != second  # the words changed
