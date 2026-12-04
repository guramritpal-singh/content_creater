import pytest

from content_creater_flow.testing import Fakes, install_fakes


@pytest.fixture
def fakes(monkeypatch) -> Fakes:
    """The paid calls (Claude, ElevenLabs, ffmpeg) replaced by recording fakes."""
    return install_fakes(monkeypatch)
