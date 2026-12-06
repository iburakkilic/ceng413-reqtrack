"""HTTP tests for the sprint board API (FR-22 and FR-23)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'board.db'}")
    with TestClient(main.app) as test_client:
        yield test_client


def new_project(client, name="Board project"):
    response = client.post("/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def new_epic(client, project_id):
    response = client.post("/epics", json={"project_id": project_id, "title": "Epic"})
    assert response.status_code == 201, response.text
    return response.json()


def new_requirement(client, epic_id, title):
    response = client.post(
        "/requirements",
        json={
            "title": title,
            "epic_id": epic_id,
            "acceptance_criteria": ["It works"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def new_sprint(client, project_id, name="Sprint"):
    response = client.post(
        "/sprints",
        json={
            "project_id": project_id,
            "name": name,
            "goal": "Verify requirements",
            "start_date": "2026-12-01",
            "end_date": "2026-12-07",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_requirement_to_sprint(client, sprint_id, requirement_id):
    response = client.put(f"/sprints/{sprint_id}/requirements/{requirement_id}")
    assert response.status_code == 200, response.text


def test_board_status_moves_waiting_failed_verified_and_is_not_cached(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirement = new_requirement(client, epic["id"], "Login works")
    test_case_response = client.post(
        "/test-cases",
        json={
            "project_id": project["id"],
            "title": "Login test",
            "requirement_ids": [requirement["id"]],
        },
    )
    assert test_case_response.status_code == 201, test_case_response.text
    test_case_id = test_case_response.json()["id"]
    step_response = client.post(
        f"/test-cases/{test_case_id}/steps",
        json={"action": "Log in", "expected_result": "Dashboard appears"},
    )
    assert step_response.status_code == 201, step_response.text
    step_id = step_response.json()["steps"][0]["id"]
    sprint = new_sprint(client, project["id"])
    add_requirement_to_sprint(client, sprint["id"], requirement["id"])

    board_path = f"/sprints/{sprint['id']}/board"
    waiting = client.get(board_path)
    assert waiting.status_code == 200
    assert waiting.headers["cache-control"] == "no-store"
    assert set(waiting.json()["columns"]) == {"waiting", "failed", "verified"}
    assert [item["code"] for item in waiting.json()["columns"]["waiting"]] == [
        requirement["code"]
    ]
    assert waiting.json()["columns"]["waiting"][0] == {
        "id": requirement["id"],
        "code": requirement["code"],
        "title": requirement["title"],
        "priority": requirement["priority"],
        "status": "waiting",
    }
    assert waiting.json()["columns"]["failed"] == []
    assert waiting.json()["columns"]["verified"] == []

    failed_run = client.post(
        "/runs",
        json={"test_case_id": test_case_id, "executed_by": "QA Analyst"},
    )
    assert failed_run.status_code == 201, failed_run.text
    failed_result = client.put(
        f"/runs/{failed_run.json()['id']}/results/{step_id}",
        json={"result": "failed"},
    )
    assert failed_result.status_code == 200, failed_result.text
    failed = client.get(board_path).json()["columns"]
    assert failed["waiting"] == []
    assert [item["status"] for item in failed["failed"]] == ["failed"]
    assert failed["verified"] == []

    passed_run = client.post(
        "/runs",
        json={"test_case_id": test_case_id, "executed_by": "QA Analyst"},
    )
    assert passed_run.status_code == 201, passed_run.text
    passed_result = client.put(
        f"/runs/{passed_run.json()['id']}/results/{step_id}",
        json={"result": "passed"},
    )
    assert passed_result.status_code == 200, passed_result.text
    verified = client.get(board_path).json()["columns"]
    assert verified["waiting"] == []
    assert verified["failed"] == []
    assert [item["status"] for item in verified["verified"]] == ["verified"]


def test_board_always_has_empty_columns_and_is_readable_when_archived_or_closed(
    client,
):
    project = new_project(client)
    sprint = new_sprint(client, project["id"])
    assert (
        client.patch(
            f"/sprints/{sprint['id']}/state", json={"state": "active"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/sprints/{sprint['id']}/state", json={"state": "closed"}
        ).status_code
        == 200
    )
    assert (
        client.patch(f"/projects/{project['id']}", json={"archived": True}).status_code
        == 200
    )

    response = client.get(f"/sprints/{sprint['id']}/board")
    assert response.status_code == 200
    assert response.json()["sprint"]["state"] == "closed"
    assert response.json()["columns"] == {"waiting": [], "failed": [], "verified": []}
    assert response.headers["cache-control"] == "no-store"
    unknown = client.get("/sprints/999/board")
    assert unknown.status_code == 404


def test_board_requirements_are_sorted_by_code(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirements = [
        new_requirement(client, epic["id"], f"Requirement {index}")
        for index in range(3)
    ]
    sprint = new_sprint(client, project["id"])
    for requirement in reversed(requirements):
        add_requirement_to_sprint(client, sprint["id"], requirement["id"])

    response = client.get(f"/sprints/{sprint['id']}/board")
    assert response.status_code == 200
    assert [item["code"] for item in response.json()["columns"]["waiting"]] == sorted(
        item["code"] for item in requirements
    )


def test_board_query_count_does_not_grow_with_requirement_count(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirements = [
        new_requirement(client, epic["id"], f"Requirement {index}")
        for index in range(9)
    ]
    test_case = client.post(
        "/test-cases",
        json={
            "project_id": project["id"],
            "title": "Shared test case",
            "requirement_ids": [item["id"] for item in requirements],
        },
    )
    assert test_case.status_code == 201, test_case.text
    small_sprint = new_sprint(client, project["id"], "Small board")
    large_sprint = new_sprint(client, project["id"], "Large board")
    add_requirement_to_sprint(client, small_sprint["id"], requirements[0]["id"])
    for requirement in requirements:
        add_requirement_to_sprint(client, large_sprint["id"], requirement["id"])

    def query_count(sprint_id):
        statements = []

        def record_select(_conn, _cursor, statement, _parameters, _context, _many):
            if statement.lstrip().lower().startswith("select"):
                statements.append(statement)

        engine = client.app.state.engine
        event.listen(engine, "before_cursor_execute", record_select)
        try:
            response = client.get(f"/sprints/{sprint_id}/board")
        finally:
            event.remove(engine, "before_cursor_execute", record_select)
        assert response.status_code == 200, response.text
        return len(statements)

    one_requirement_queries = query_count(small_sprint["id"])
    nine_requirement_queries = query_count(large_sprint["id"])
    assert nine_requirement_queries == one_requirement_queries
