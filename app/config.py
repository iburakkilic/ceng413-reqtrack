"""Settings. Every value comes from environment variables, never from source code.

VibeHub injects DATABASE_URL when a Postgres component is linked to the service.
Without it (local development) we fall back to a SQLite file in the temp folder.
That file is NOT durable: on VibeHub a pod restart deletes it.
"""

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

LOCAL_SQLITE_URL = (
    "sqlite:///" + (Path(tempfile.gettempdir()) / "reqtrack-local.db").as_posix()
)


def normalize_database_url(url: str | None) -> str:
    """Turn the URL from the environment into one SQLAlchemy understands.

    Postgres URLs usually start with postgres:// or postgresql://. SQLAlchemy needs
    the driver name too (postgresql+psycopg://) to use psycopg 3.
    """
    if not url:
        return LOCAL_SQLITE_URL
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str

    @property
    def using_local_db(self) -> bool:
        return self.database_url.startswith("sqlite")


def load_settings() -> Settings:
    return Settings(database_url=normalize_database_url(os.getenv("DATABASE_URL")))
