"""Tests for reading DATABASE_URL from the environment."""

from app.config import LOCAL_SQLITE_URL, load_settings, normalize_database_url


def test_missing_url_falls_back_to_local_sqlite():
    assert normalize_database_url(None) == LOCAL_SQLITE_URL
    assert normalize_database_url("") == LOCAL_SQLITE_URL


def test_postgres_scheme_gets_the_psycopg_driver():
    url = normalize_database_url("postgres://u:p@db:5432/app")
    assert url == "postgresql+psycopg://u:p@db:5432/app"


def test_postgresql_scheme_gets_the_psycopg_driver():
    url = normalize_database_url("postgresql://u:p@db/app")
    assert url == "postgresql+psycopg://u:p@db/app"


def test_url_with_driver_is_kept():
    url = "postgresql+psycopg://u:p@db/app"
    assert normalize_database_url(url) == url


def test_load_settings_reads_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db/app")
    settings = load_settings()
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.using_local_db is False


def test_load_settings_without_database_url_uses_sqlite(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert load_settings().using_local_db is True
