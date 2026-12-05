"""Shared pytest setup.

- Puts the repository root on sys.path so tests can `import app...`.
- `db` fixture: a fresh SQLite database file per test, with all tables created.
"""

import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import init_db, make_engine


@pytest.fixture
def db(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    init_db(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()
