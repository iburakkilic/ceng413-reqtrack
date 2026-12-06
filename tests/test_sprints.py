"""HTTP tests for the sprint planning API."""

import pytest
from fastapi.testclient import TestClient

import main
from app.models import Epic, Project, Requirement, Sprint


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


@pytest.fixture
def sprint_path(client, payload):
    response = client.post("/sprints", json=payload)
    assert response.status_code == 201
    return f"/sprints/{response.json()['id']}"


@pytest.fixture
def requirement_id(client, payload):
    with client.app.state.session_factory() as db:
        project = db.get(Project, payload["project_id"])
        epic = Epic(project=project, title="Login")
        requirement = Requirement(
            project=project, epic=epic, code="REQ-001", title="Login"
        )
        db.add(requirement)
        db.commit()
        return requirement.id


def test_requirement_membership_and_progress(
    client, payload, sprint_path, requirement_id
):
    path = f"{sprint_path}/requirements/{requirement_id}"
    for _ in range(2):
        response = client.put(path)
        assert response.status_code == 200
        assert response.json()["requirement_ids"] == [requirement_id]

    progress = {"verified": 0, "failed": 0, "waiting": 1}
    assert client.get(sprint_path).json()["progress"] == progress
    items = client.get("/sprints", params={"project_id": payload["project_id"]}).json()
    assert items[0]["progress"] == progress
    assert client.get("/sprints", params={"project_id": 999}).json() == []
    assert client.delete(path).json()["requirement_ids"] == []
    assert client.delete(path).status_code == 404
    assert client.put(f"{sprint_path}/requirements/999").status_code == 404


def test_only_one_active_sprint_per_project(client, payload, sprint_path):
    response = client.post("/sprints", json={**payload, "name": "Sprint 2"})
    other_state = f"/sprints/{response.json()['id']}/state"
    state = f"{sprint_path}/state"

    assert client.patch(state, json={"state": "closed"}).status_code == 409
    assert client.patch(state, json={"state": "active"}).json()["state"] == "active"
    assert client.patch(other_state, json={"state": "active"}).status_code == 409
    assert client.patch(state, json={"state": "closed"}).json()["state"] == "closed"
    response = client.patch(other_state, json={"state": "active"})
    assert response.json()["state"] == "active"
    assert client.patch(state, json={"state": "active"}).status_code == 409


def test_closed_sprint_membership_is_read_only(client, sprint_path, requirement_id):
    path = f"{sprint_path}/requirements/{requirement_id}"
    assert client.put(path).status_code == 200
    response = client.patch(f"{sprint_path}/state", json={"state": "active"})
    assert response.status_code == 200
    response = client.patch(f"{sprint_path}/state", json={"state": "closed"})
    assert response.status_code == 200
    assert client.put(path).status_code == 409
    assert client.delete(path).status_code == 409
    assert client.get(sprint_path).json()["requirement_ids"] == [requirement_id]


def test_unknown_sprint_and_invalid_state(client, sprint_path):
    assert client.get("/sprints/999").status_code == 404
    assert client.put("/sprints/999/requirements/1").status_code == 404
    response = client.patch(f"{sprint_path}/state", json={"state": "invalid"})
    assert response.status_code == 422
