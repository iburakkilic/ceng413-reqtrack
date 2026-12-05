"""HTTP tests for main.py: health probes and the database-backed requirements API."""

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


# ---------------------------------------------------------------- probes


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


# ---------------------------------------------------------------- requirements


def test_list_starts_empty(client):
    r = client.get("/requirements")
    assert r.status_code == 200
    assert r.json() == []


def test_create_returns_201_with_code_and_waiting_status(client):
    r = client.post("/requirements", json={"title": "User can log in"})
    assert r.status_code == 201
    body = r.json()
    assert body["code"] == "REQ-001"
    assert body["title"] == "User can log in"
    assert body["description"] == ""
    assert body["priority"] == "medium"
    assert body["status"] == "waiting"  # no linked tests yet


def test_created_requirement_is_listed_and_codes_increase(client):
    client.post("/requirements", json={"title": "First"})
    client.post("/requirements", json={"title": "Second", "priority": "high"})
    items = client.get("/requirements").json()
    assert [(i["code"], i["title"], i["priority"]) for i in items] == [
        ("REQ-001", "First", "medium"),
        ("REQ-002", "Second", "high"),
    ]


def test_get_one_requirement(client):
    created = client.post("/requirements", json={"title": "X"}).json()
    r = client.get(f"/requirements/{created['id']}")
    assert r.status_code == 200
    assert r.json() == created


def test_get_unknown_requirement_is_404(client):
    assert client.get("/requirements/999").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"description": "no title"},
        {"title": ""},
        {"title": "x", "priority": "urgent"},
    ],
)
def test_invalid_payload_is_422(client, payload):
    assert client.post("/requirements", json=payload).status_code == 422


def test_unknown_epic_is_404(client):
    r = client.post("/requirements", json={"title": "x", "epic_id": 999})
    assert r.status_code == 404


def test_data_survives_an_app_restart(db_url):
    """Stateless app: data lives in the database, not in the process."""
    with TestClient(main.app) as c:
        c.post("/requirements", json={"title": "Persisted"})
    with TestClient(main.app) as c:  # a fresh start, like a pod restart
        titles = [i["title"] for i in c.get("/requirements").json()]
    assert titles == ["Persisted"]
