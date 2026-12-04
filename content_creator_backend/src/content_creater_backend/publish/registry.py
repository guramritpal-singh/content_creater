"""The platforms that can be published to. To add one, write a PublishProvider and list it here."""

from content_creater_backend.publish.types import CATALOG, PublishProvider
from content_creater_backend.publish.youtube import YouTubeProvider

_PROVIDERS: dict[str, type] = {"youtube": YouTubeProvider}


def get_provider(name: str) -> PublishProvider:
    """The provider for a platform. KeyError if it does not exist (yet)."""
    return _PROVIDERS[name]()


def platforms() -> list[dict]:
    """Every platform in the catalog, with whether it is set up and connected."""
    rows = []
    for entry in CATALOG:
        row = {**entry, "configured": False, "connected": False, "account": None, "problem": None}
        if entry["available"] and entry["name"] in _PROVIDERS:
            provider = get_provider(entry["name"])
            connection = provider.connection()
            row.update(
                configured=provider.setup_status()["configured"],
                connected=connection["connected"], account=connection["account"],
                problem=connection["problem"],
            )
        rows.append(row)
    return rows
