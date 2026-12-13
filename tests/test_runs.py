"""HTTP tests for test execution (FR-18 and FR-19)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
from app.models import Project, StepResult, TestRun


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'runs.db'}")
    with TestClient(main.app) as test_client:
        yield test_client


def new_project(client, name="Project"):
    response = client.post("/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def new_sprint(client, project_id, name="Sprint"):
    response = client.post(
        "/sprints",
        json={
            "project_id": project_id,
            "name": name,
            "goal": "Run tests",
            "start_date": "2026-12-01",
            "end_date": "2026-12-07",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def new_case(client, project_id, *, title="Login", step_count=2, requirement_ids=None):
    response = client.post(
        "/test-cases",
        json={
            "project_id": project_id,
            "title": title,
            "requirement_ids": requirement_ids or [],
        },
    )
    assert response.status_code == 201, response.text
    case = response.json()
    for index in range(step_count):
        step = client.post(
            f"/test-cases/{case['id']}/steps",
            json={
                "action": f"Action {index + 1}",
                "expected_result": f"Expected {index + 1}",
            },
        )
        assert step.status_code == 201, step.text
    return client.get(f"/test-cases/{case['id']}").json()


def new_run(client, test_case_id, *, sprint_id=None, executed_by="QA Analyst"):
    response = client.post(
        "/runs",
        json={
            "test_case_id": test_case_id,
            "executed_by": executed_by,
            "sprint_id": sprint_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def requirement_for(client, project_id):
    epic = client.post("/epics", json={"project_id": project_id, "title": "Epic"})
    assert epic.status_code == 201, epic.text
    response = client.post(
        "/requirements",
        json={
            "title": "Successful login",
            "epic_id": epic.json()["id"],
            "acceptance_criteria": ["User can log in"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_start_and_get_run_returns_ordered_steps_and_utc_times(client):
    project = new_project(client)
    sprint = new_sprint(client, project["id"])
    case = new_case(client, project["id"])

    run = new_run(client, case["id"], sprint_id=sprint["id"])
    response = client.get(f"/runs/{run['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["test_case_id"] == case["id"]
    assert body["sprint_id"] == sprint["id"]
    assert body["executed_by"] == "QA Analyst"
    assert body["status"] == "in_progress"
    assert [step["position"] for step in body["steps"]] == [1, 2]
    assert [step["result"] for step in body["steps"]] == [None, None]
    assert body["finished_at"] is None
    assert body["started_at"].endswith(("Z", "+00:00"))

    no_sprint_run = new_run(client, case["id"])
    assert no_sprint_run["sprint_id"] is None
    assert client.get("/runs/999").status_code == 404


@pytest.mark.parametrize(
    "body", [{"test_case_id": 1}, {"test_case_id": 1, "executed_by": "  "}]
)
def test_run_requires_nonblank_executor(client, body):
    response = client.post("/runs", json=body)
    assert response.status_code == 422


def test_start_run_not_found_and_business_conflicts(client):
    assert (
        client.post(
            "/runs", json={"test_case_id": 999, "executed_by": "QA"}
        ).status_code
        == 404
    )

    project = new_project(client)
    no_steps = new_case(client, project["id"], step_count=0)
    assert (
        client.post(
            "/runs", json={"test_case_id": no_steps["id"], "executed_by": "QA"}
        ).status_code
        == 409
    )

    archived_case = new_case(client, project["id"], title="Archived case")
    with client.app.state.session_factory() as db:
        db.get(Project, project["id"]).archived = True
        db.commit()
    assert (
        client.post(
            "/runs", json={"test_case_id": archived_case["id"], "executed_by": "QA"}
        ).status_code
        == 409
    )


def test_start_run_validates_sprint(client):
    project = new_project(client, "First")
    other_project = new_project(client, "Second")
    case = new_case(client, project["id"])
    sprint = new_sprint(client, project["id"])
    other_sprint = new_sprint(client, other_project["id"])

    assert (
        client.post(
            "/runs",
            json={"test_case_id": case["id"], "executed_by": "QA", "sprint_id": 999},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/runs",
            json={
                "test_case_id": case["id"],
                "executed_by": "QA",
                "sprint_id": other_sprint["id"],
            },
        ).status_code
        == 409
    )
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
        client.post(
            "/runs",
            json={
                "test_case_id": case["id"],
                "executed_by": "QA",
                "sprint_id": sprint["id"],
            },
        ).status_code
        == 409
    )


def test_record_and_correct_step_results_and_finish_run(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    run = new_run(client, case["id"])
    first, second = run["steps"]
    path = f"/runs/{run['id']}/results/{first['id']}"

    response = client.put(
        path,
        json={"result": "failed", "actual_result": "Error", "note": "First attempt"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["steps"][0]["actual_result"] == "Error"
    assert response.json()["finished_at"] is None

    response = client.put(
        path, json={"result": "passed", "actual_result": "OK", "note": "Corrected"}
    )
    assert response.status_code == 200
    assert len([step for step in response.json()["steps"] if step["result"]]) == 1
    assert response.json()["steps"][0]["note"] == "Corrected"

    response = client.put(
        f"/runs/{run['id']}/results/{second['id']}",
        json={"result": "passed", "actual_result": "OK", "note": ""},
    )
    assert response.json()["status"] == "passed"
    finished_at = response.json()["finished_at"]
    assert finished_at is not None and finished_at.endswith(("Z", "+00:00"))

    response = client.put(
        path,
        json={
            "result": "failed",
            "actual_result": "Regression",
            "note": "Corrected after finish",
        },
    )
    assert response.json()["status"] == "failed"
    assert response.json()["finished_at"] == finished_at

    with client.app.state.session_factory() as db:
        saved_run = db.get(TestRun, run["id"])
        assert saved_run.finished_at is not None
        assert (
            db.query(StepResult)
            .filter_by(test_run_id=run["id"], test_step_id=first["id"])
            .count()
            == 1
        )


def test_result_rejects_unknown_run_step_and_outcome(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    other_case = new_case(client, project["id"], title="Other case")
    run = new_run(client, case["id"])
    result = {"result": "passed", "actual_result": "OK", "note": ""}

    assert (
        client.put(
            f"/runs/999/results/{run['steps'][0]['id']}", json=result
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/runs/{run['id']}/results/{other_case['steps'][0]['id']}", json=result
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/runs/{run['id']}/results/{run['steps'][0]['id']}",
            json={**result, "result": "skipped"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/runs/{run['id']}/results/{run['steps'][0]['id']}",
            json={"actual_result": "OK", "note": ""},
        ).status_code
        == 422
    )


def test_result_details_are_optional_but_outcome_is_required(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    run = new_run(client, case["id"])
    step_id = run["steps"][0]["id"]

    response = client.put(
        f"/runs/{run['id']}/results/{step_id}", json={"result": "passed"}
    )
    assert response.status_code == 200
    assert response.json()["steps"][0]["actual_result"] == ""
    assert response.json()["steps"][0]["note"] == ""

    response = client.put(
        f"/runs/{run['id']}/results/{step_id}",
        json={"actual_result": "OK", "note": "No outcome"},
    )
    assert response.status_code == 422


def test_result_conflicts_for_archived_project_or_closed_sprint(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    archived_run = new_run(client, case["id"])
    with client.app.state.session_factory() as db:
        db.get(Project, project["id"]).archived = True
        db.commit()
    payload = {"result": "passed", "actual_result": "OK", "note": ""}
    assert (
        client.put(
            f"/runs/{archived_run['id']}/results/{archived_run['steps'][0]['id']}",
            json=payload,
        ).status_code
        == 409
    )

    other_project = new_project(client, "Writable project")
    other_case = new_case(client, other_project["id"])
    sprint = new_sprint(client, other_project["id"])
    closed_run = new_run(client, other_case["id"], sprint_id=sprint["id"])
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
        client.put(
            f"/runs/{closed_run['id']}/results/{closed_run['steps'][0]['id']}",
            json=payload,
        ).status_code
        == 409
    )


def test_run_results_drive_linked_requirement_status(client):
    project = new_project(client)
    requirement = requirement_for(client, project["id"])
    case = new_case(client, project["id"], requirement_ids=[requirement["id"]])

    failed_run = new_run(client, case["id"])
    failed = client.put(
        f"/runs/{failed_run['id']}/results/{failed_run['steps'][0]['id']}",
        json={"result": "failed", "actual_result": "Denied", "note": ""},
    )
    assert failed.status_code == 200
    assert client.get(f"/requirements/{requirement['id']}").json()["status"] == "failed"

    passed_run = new_run(client, case["id"])
    for step in passed_run["steps"]:
        response = client.put(
            f"/runs/{passed_run['id']}/results/{step['id']}",
            json={"result": "passed", "actual_result": "Accepted", "note": ""},
        )
        assert response.status_code == 200
    assert (
        client.get(f"/requirements/{requirement['id']}").json()["status"] == "verified"
    )


def test_run_history_filters_and_keeps_each_runs_own_status(client):
    project = new_project(client)
    first_requirement = requirement_for(client, project["id"])
    second_requirement = requirement_for(client, project["id"])
    first_case = new_case(
        client, project["id"], requirement_ids=[first_requirement["id"]]
    )
    second_case = new_case(
        client,
        project["id"],
        title="Other case",
        requirement_ids=[second_requirement["id"]],
    )

    failed_run = new_run(client, first_case["id"])
    failed_result = client.put(
        f"/runs/{failed_run['id']}/results/{failed_run['steps'][0]['id']}",
        json={"result": "failed"},
    )
    assert failed_result.status_code == 200

    passed_run = new_run(client, first_case["id"])
    for step in passed_run["steps"]:
        response = client.put(
            f"/runs/{passed_run['id']}/results/{step['id']}",
            json={"result": "passed"},
        )
        assert response.status_code == 200

    other_run = new_run(client, second_case["id"])
    base_time = datetime(2026, 1, 1, tzinfo=UTC)
    with client.app.state.session_factory() as db:
        db.get(TestRun, failed_run["id"]).started_at = base_time
        db.get(TestRun, passed_run["id"]).started_at = base_time + timedelta(days=1)
        db.get(TestRun, other_run["id"]).started_at = base_time
        db.commit()

    history = client.get("/runs")
    assert history.status_code == 200
    items = history.json()
    assert [item["id"] for item in items] == [
        passed_run["id"],
        other_run["id"],
        failed_run["id"],
    ]
    assert [item["status"] for item in items] == ["passed", "in_progress", "failed"]
    old_failure = next(item for item in items if item["id"] == failed_run["id"])
    assert old_failure["status"] == "failed"
    assert old_failure["test_case_code"] == first_case["code"]
    assert old_failure["test_case_title"] == first_case["title"]
    assert old_failure["sprint_id"] is None
    assert old_failure["executed_by"] == "QA Analyst"
    assert old_failure["started_at"].endswith(("Z", "+00:00"))
    assert client.get(f"/test-cases/{first_case['id']}").json()["status"] == "passed"

    case_filter = client.get("/runs", params={"test_case_id": first_case["id"]})
    assert [item["id"] for item in case_filter.json()] == [
        passed_run["id"],
        failed_run["id"],
    ]
    requirement_filter = client.get(
        "/runs", params={"requirement_id": first_requirement["id"]}
    )
    assert [item["id"] for item in requirement_filter.json()] == [
        passed_run["id"],
        failed_run["id"],
    ]
    both_filters = client.get(
        "/runs",
        params={
            "test_case_id": first_case["id"],
            "requirement_id": first_requirement["id"],
        },
    )
    assert [item["id"] for item in both_filters.json()] == [
        passed_run["id"],
        failed_run["id"],
    ]
    assert (
        client.get(
            "/runs",
            params={
                "test_case_id": first_case["id"],
                "requirement_id": second_requirement["id"],
            },
        ).json()
        == []
    )


def test_run_history_unknown_filters_and_existing_objects_without_runs(client):
    assert client.get("/runs", params={"test_case_id": 999}).status_code == 404
    assert client.get("/runs", params={"requirement_id": 999}).status_code == 404

    project = new_project(client)
    requirement = requirement_for(client, project["id"])
    case = new_case(client, project["id"])
    assert client.get("/runs", params={"test_case_id": case["id"]}).json() == []
    assert (
        client.get("/runs", params={"requirement_id": requirement["id"]}).json() == []
    )


def test_run_history_filters_by_project_sprint_status_and_text(client):
    project = new_project(client)
    other_project = new_project(client, "Other")
    sprint = new_sprint(client, project["id"])
    login = new_case(client, project["id"], title="Login")
    search = new_case(client, project["id"], title="Search 100%_done")
    elsewhere = new_case(client, other_project["id"], title="Login elsewhere")

    failed = new_run(client, login["id"], sprint_id=sprint["id"], executed_by="Ayşe")
    failed_result = client.put(
        f"/runs/{failed['id']}/results/{failed['steps'][0]['id']}",
        json={"result": "failed"},
    )
    assert failed_result.status_code == 200
    passed = new_run(client, search["id"], sprint_id=sprint["id"], executed_by="Mert")
    for step in passed["steps"]:
        response = client.put(
            f"/runs/{passed['id']}/results/{step['id']}", json={"result": "passed"}
        )
        assert response.status_code == 200
    open_run = new_run(client, login["id"], executed_by="Mert")
    other = new_run(client, elsewhere["id"], executed_by="Ayşe")

    def ids(**params):
        response = client.get("/runs", params=params)
        assert response.status_code == 200, response.text
        return sorted(item["id"] for item in response.json())

    assert ids() == sorted([failed["id"], passed["id"], open_run["id"], other["id"]])
    assert ids(project_id=project["id"]) == sorted(
        [failed["id"], passed["id"], open_run["id"]]
    )
    assert ids(project_id=other_project["id"]) == [other["id"]]
    assert ids(sprint_id=sprint["id"]) == sorted([failed["id"], passed["id"]])
    assert ids(status="failed") == [failed["id"]]
    assert ids(status="passed") == [passed["id"]]
    assert ids(status="in_progress") == sorted([open_run["id"], other["id"]])
    assert ids(status="not_run") == []
    # q matches who ran it, the test case code and its title, case-insensitively.
    assert ids(q="ayşe") == sorted([failed["id"], other["id"]])
    assert ids(q=login["code"], project_id=project["id"]) == sorted(
        [failed["id"], open_run["id"]]
    )
    assert ids(q="ELSEWHERE") == [other["id"]]
    # % and _ are plain characters, not wildcards.
    assert ids(q="100%_") == [passed["id"]]
    assert ids(q="%") == [passed["id"]]
    assert ids(q="   ") == ids()
    assert ids(project_id=project["id"], status="in_progress", q="mert") == [
        open_run["id"]
    ]
    assert ids(sprint_id=sprint["id"], test_case_id=login["id"]) == [failed["id"]]


def test_run_history_rejects_unknown_project_sprint_and_bad_values(client):
    assert client.get("/runs", params={"project_id": 999}).status_code == 404
    assert client.get("/runs", params={"sprint_id": 999}).status_code == 404
    assert client.get("/runs", params={"status": "broken"}).status_code == 422
    assert client.get("/runs", params={"q": "x" * 201}).status_code == 422
    assert client.get("/runs", params={"project_id": "abc"}).status_code == 422

    project = new_project(client)
    sprint = new_sprint(client, project["id"])
    assert client.get("/runs", params={"project_id": project["id"]}).json() == []
    assert client.get("/runs", params={"sprint_id": sprint["id"]}).json() == []
