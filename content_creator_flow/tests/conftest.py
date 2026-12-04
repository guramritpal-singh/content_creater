import pytest

from content_creator_media.testing import MediaFakes, install_media_fakes
from content_creater_flow.testing import EngineFakes, install_fakes


class Fakes(EngineFakes, MediaFakes):
    """Every paid call (agents, voice, ffmpeg) faked at once, with one object to inspect."""

    def __init__(self) -> None:
        EngineFakes.__init__(self)
        MediaFakes.__init__(self)


@pytest.fixture
def fakes(monkeypatch) -> Fakes:
    fake = Fakes()
    install_fakes(monkeypatch, fake)
    install_media_fakes(monkeypatch, fake)
    return fake
