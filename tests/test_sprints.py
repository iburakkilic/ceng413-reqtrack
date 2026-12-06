"""HTTP tests for the sprint planning API."""

import pytest
from fastapi.testclient import TestClient

import main
from app.models import Project, Sprint


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'sprints.db'}")
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def payload(client):
    with client.app.state.session_factory() as db:
        project = Project(name="ReqTrack")
        db.add(project)
        db.commit()
        project_id = project.id
    return {
        "project_id": project_id,
        "name": "Sprint 1",
        "goal": "Verify login",
        "start_date": "2026-12-07",
        "end_date": "2026-12-11",
    }


def test_create_sprint(client, payload):
    response = client.post("/sprints", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body == {"id": body["id"], **payload, "state": "planned"}
    with client.app.state.session_factory() as db:
        assert db.get(Sprint, body["id"]).project_id == payload["project_id"]


def test_unknown_project(client, payload):
    response = client.post("/sprints", json={**payload, "project_id": 999})
    assert response.status_code == 404


def test_archived_project(client, payload):
    with client.app.state.session_factory() as db:
        db.get(Project, payload["project_id"]).archived = True
        db.commit()

    assert client.post("/sprints", json=payload).status_code == 409


@pytest.mark.parametrize("changes", [{"name": ""}, {"end_date": "2026-12-06"}])
def test_invalid_sprint(client, payload, changes):
    response = client.post("/sprints", json={**payload, **changes})
    assert response.status_code == 422
