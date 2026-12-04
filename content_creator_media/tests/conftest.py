import pytest

from content_creator_media.testing import MediaFakes, install_media_fakes


@pytest.fixture
def fakes(monkeypatch) -> MediaFakes:
    """The voice service and ffmpeg replaced by recording fakes."""
    return install_media_fakes(monkeypatch)
