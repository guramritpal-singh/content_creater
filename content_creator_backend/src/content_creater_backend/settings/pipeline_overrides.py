"""Pipeline settings saved from the dashboard, kept in the database and laid over pipeline.yaml.

The engine's settings loader does not know about the database. It asks a registered "overrides
source" for saved values; `install()` registers this module's database-backed one.
"""

from content_creator_media.config import pipeline
from content_creater_backend.persistence.repositories import settings as setting_repo

OVERRIDES_KEY = "pipeline_overrides"


def read() -> dict | None:
    return setting_repo.get_setting(OVERRIDES_KEY)


def save(value: dict) -> None:
    setting_repo.set_setting(OVERRIDES_KEY, value)


def clear() -> None:
    setting_repo.delete_setting(OVERRIDES_KEY)


def install() -> None:
    """Make the engine read saved overrides from the database. Call once at startup."""
    pipeline.set_overrides_source(read)
