import os

import pytest

from content_creater_flow.testing import EngineFakes, install_fakes


@pytest.fixture(autouse=True)
def keep_the_environment():
    """`main.run()` reads the project's own .env into the process. Undo that after each test, so a developer's
    real settings (a gateway address, keys) cannot reach the tests that follow."""
    before = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(before)


@pytest.fixture
def fakes(monkeypatch) -> EngineFakes:
    """The paid agent calls (Claude) replaced by a recording fake."""
    return install_fakes(monkeypatch)
