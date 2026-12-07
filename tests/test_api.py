"""HTTP tests for main.py: health probes and app startup.

The requirements endpoints are tested in test_requirements.py.
"""

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def db_url(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'api.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    return url


@pytest.fixture
def client(db_url):
    with TestClient(main.app) as c:  # "with" runs the startup (creates the tables)
        yield c


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.text == "ok"


def test_readyz_ok_when_database_answers(client):
    assert client.get("/readyz").status_code == 200


def test_readyz_503_when_database_is_down(client, monkeypatch):
    monkeypatch.setattr(main, "check_db", lambda engine: False)
    r = client.get("/readyz")
    assert r.status_code == 503


def test_data_survives_an_app_restart(db_url):
    """Stateless app: data lives in the database, not in the process."""
    with TestClient(main.app) as c:
        r = c.post(
            "/requirements", json={"title": "Persisted", "acceptance_criteria": ["c"]}
        )
        assert r.status_code == 201
    with TestClient(main.app) as c:  # a fresh start, like a pod restart
        titles = [i["title"] for i in c.get("/requirements").json()]
    assert titles == ["Persisted"]


def test_no_vibehub_demo_endpoints(client):
    """The demo chat and mail endpoints were open to everyone; they must stay away."""
    for path in ("/chat", "/mail/test", "/app", "/login", "/logout"):
        assert client.get(path).status_code == 404
        assert client.post(path, json={}).status_code == 404
