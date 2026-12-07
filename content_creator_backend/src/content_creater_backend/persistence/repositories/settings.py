"""The app_settings table: small JSON values kept apart from the config files (saved settings, keys, sign-in state)."""

import json
from typing import Any

from sqlalchemy import delete, insert, select, update

from content_creater_backend.persistence.engine import get_engine
from content_creater_backend.persistence.repositories.common import utcnow
from content_creater_backend.persistence.schema import app_settings


def get_setting(key: str) -> Any | None:
    with get_engine().connect() as conn:
        row = conn.execute(select(app_settings.c.value).where(app_settings.c.key == key)).first()
    return None if row is None else json.loads(row.value)


def set_setting(key: str, value: Any) -> None:
    with get_engine().begin() as conn:
        updated = conn.execute(
            update(app_settings)
            .where(app_settings.c.key == key)
            .values(value=json.dumps(value), updated_at=utcnow())
        )
        if updated.rowcount == 0:
            conn.execute(
                insert(app_settings).values(key=key, value=json.dumps(value), updated_at=utcnow())
            )


def delete_setting(key: str) -> None:
    with get_engine().begin() as conn:
        conn.execute(delete(app_settings).where(app_settings.c.key == key))
