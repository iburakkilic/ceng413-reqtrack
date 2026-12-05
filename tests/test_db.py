"""Tests for the database helpers used by /readyz and by routers."""

from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.db import check_db, get_db, make_engine


def test_check_db_true_when_database_answers(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'ok.db').as_posix()}")
    assert check_db(engine) is True
    engine.dispose()


def test_check_db_false_when_database_is_unreachable(tmp_path):
    missing_folder = tmp_path / "does-not-exist" / "x.db"
    engine = make_engine(f"sqlite:///{missing_folder.as_posix()}")
    assert check_db(engine) is False
    engine.dispose()


def test_get_db_yields_a_session_and_closes_it(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 's.db').as_posix()}")
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(session_factory=sessionmaker(bind=engine))
        )
    )
    gen = get_db(request)
    session = next(gen)
    assert session.execute(text("SELECT 1")).scalar() == 1
    gen.close()  # what FastAPI does after the response
    assert not session.in_transaction()
    engine.dispose()
