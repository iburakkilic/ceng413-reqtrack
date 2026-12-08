"""Sprint pages inside the shared ReqTrack layout."""

import pytest
from fastapi.testclient import TestClient

import main
from app.models import Epic, Project, Requirement, Sprint, SprintState


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "sprints-ui.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def records(client):
    with client.app.state.session_factory() as db:
        project = Project(name="Sprint demo")
        other = Project(name="Other project")
        epic = Epic(project=project, title="Account")
        requirement = Requirement(
            project=project, epic=epic, title="Login", code="REQ-001"
        )
        sprint = Sprint(project=project, name="Sprint one", requirements=[requirement])
        db.add_all([project, sprint, Sprint(project=other, name="Sprint two")])
        db.commit()
        return project.id, sprint.id


def test_sprints_with_no_project(client):
    response = client.get("/ui/sprints")
    assert response.status_code == 200
    assert "No project yet" in response.text


def test_sprint_list_respects_project_picker(client, records):
    project_id, sprint_id = records
    response = client.get("/ui/sprints", params={"project_id": project_id})
    assert response.status_code == 200
    menu_link = f'href="/ui/sprints?project_id={project_id}" aria-current="page"'
    assert menu_link in response.text
    assert f'href="/ui/sprints/{sprint_id}"' in response.text
    assert "Sprint one" in response.text
    assert "Sprint two" not in response.text
    assert "1 waiting" in response.text
    assert "data-sprint-create" in response.text


def test_sprint_detail_controls_and_progress(client, records):
    _, sprint_id = records
    path = f"/ui/sprints/{sprint_id}"
    response = client.get(path)
    assert response.status_code == 200
    assert "1 waiting" in response.text
    assert "REQ-001" in response.text
    assert "Start sprint" in response.text
    assert "data-delete=" in response.text

    with client.app.state.session_factory() as db:
        db.get(Sprint, sprint_id).state = SprintState.CLOSED.value
        db.commit()

    response = client.get(path)
    assert response.status_code == 200
    assert "This sprint is read-only" in response.text
    assert "data-delete=" not in response.text
    assert "data-sprint-state=" not in response.text


@pytest.mark.parametrize("sprint_id", ["unknown", "999"])
def test_missing_sprint_uses_shared_not_found_page(client, sprint_id):
    response = client.get(f"/ui/sprints/{sprint_id}")
    assert response.status_code == 404
    assert "This sprint does not exist." in response.text
