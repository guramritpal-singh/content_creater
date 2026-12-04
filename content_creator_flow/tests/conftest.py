import pytest

from content_creater_flow.testing import EngineFakes, install_fakes


@pytest.fixture
def fakes(monkeypatch) -> EngineFakes:
    """The paid agent calls (Claude) replaced by a recording fake."""
    return install_fakes(monkeypatch)
