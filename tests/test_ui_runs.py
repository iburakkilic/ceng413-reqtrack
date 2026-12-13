"""Tests for the Block 5 pages: board, run detail and run history."""

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'ui-runs.db').as_posix()}"
    )
    with TestClient(main.app) as test_client:
        yield test_client


def post(client, path, **body):
    response = client.post(path, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def new_project(client, name="Runs UI"):
    return post(client, "/projects", name=name)


def new_epic(client, project_id):
    return post(client, "/epics", project_id=project_id, title="Account")


def new_requirement(client, epic_id, title="Sign in"):
    return post(
        client,
        "/requirements",
        title=title,
        epic_id=epic_id,
        acceptance_criteria=["The user can sign in"],
    )


def new_case(
    client, project_id, *, title="Login test", requirements=(), steps=("Sign in",)
):
    case = post(
        client,
        "/test-cases",
        project_id=project_id,
        title=title,
        requirement_ids=list(requirements),
    )
    for action in steps:
        added = post(client, f"/test-cases/{case['id']}/steps", action=action)
        case = added
    return case


def new_sprint(client, project_id, name="Sprint"):
    return post(
        client,
        "/sprints",
        project_id=project_id,
        name=name,
        goal="Run the tests",
        start_date="2026-12-01",
        end_date="2026-12-07",
    )


def add_to_sprint(client, sprint_id, requirement_id):
    response = client.put(f"/sprints/{sprint_id}/requirements/{requirement_id}")
    assert response.status_code == 200, response.text


def page(client, path, status=200):
    response = client.get(path)
    assert response.status_code == status, response.text
    assert response.headers["content-type"].startswith("text/html")
    return response


def test_board_page_defaults_to_active_sprint_and_shows_live_columns(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirement = new_requirement(client, epic["id"])
    case = new_case(client, project["id"], requirements=[requirement["id"]])
    active = new_sprint(client, project["id"], "Active sprint")
    response = client.patch(f"/sprints/{active['id']}/state", json={"state": "active"})
    assert response.status_code == 200
    add_to_sprint(client, active["id"], requirement["id"])
    newer = new_sprint(client, project["id"], "Newer planned sprint")

    run = post(client, "/runs", test_case_id=case["id"], executed_by="QA")
    step_id = run["steps"][0]["id"]
    result = client.put(
        f"/runs/{run['id']}/results/{step_id}", json={"result": "passed"}
    )
    assert result.status_code == 200

    response = page(client, f"/ui/board?project_id={project['id']}")
    html = response.text
    sprint_picker = html.split('id="board-sprint"', 1)[1].split("</select>", 1)[0]
    assert "Active sprint" in html
    assert f'value="{active["id"]}" selected' in sprint_picker
    assert f"/ui/requirements/{requirement['id']}" in html
    assert requirement["code"] in html and requirement["title"] in html
    assert "Waiting" in html and "Failed" in html and "Verified" in html
    assert 'id="board-waiting" data-live' in html
    # Column titles carry their status colour (yellow, red, green in app.css).
    assert '<h2 class="column-title-waiting">Waiting</h2>' in html
    assert '<h2 class="column-title-failed">Failed</h2>' in html
    assert '<h2 class="column-title-verified">Verified</h2>' in html
    assert 'id="board-failed" data-live' in html
    assert 'id="board-verified" data-live' in html
    assert 'id="main" data-poll' in html

    explicit = page(
        client,
        f"/ui/board?project_id={project['id']}&sprint_id={newer['id']}",
    ).text
    assert "Newer planned sprint" in explicit


def test_board_empty_states_and_archived_board_has_no_controls(client):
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
    response = page(
        client, f"/ui/board?project_id={project['id']}&sprint_id={sprint['id']}"
    )
    assert "No requirements in this sprint." in response.text
    assert 'id="board-waiting"' in response.text
    assert 'id="board-failed"' in response.text
    assert 'id="board-verified"' in response.text

    assert (
        client.patch(f"/projects/{project['id']}", json={"archived": True}).status_code
        == 200
    )
    archived = page(
        client, f"/ui/board?project_id={project['id']}&sprint_id={sprint['id']}"
    ).text
    assert "Archived" in archived
    assert 'id="start-run-form"' not in archived
    assert 'data-result="passed"' not in archived
    assert 'data-result="failed"' not in archived
    assert 'name="actual_result"' not in archived
    assert 'name="note"' not in archived
    assert "/static/run-pages.js" not in archived

    no_sprint_project = new_project(client, "No sprint project")
    no_sprint = page(client, f"/ui/board?project_id={no_sprint_project['id']}")
    assert "No sprint is available" in no_sprint.text
    older = new_sprint(client, no_sprint_project["id"], "Older sprint")
    newest = new_sprint(client, no_sprint_project["id"], "Newest sprint")
    newest_board = page(client, f"/ui/board?project_id={no_sprint_project['id']}").text
    sprint_picker = newest_board.split('id="board-sprint"', 1)[1].split("</select>", 1)[
        0
    ]
    assert f'value="{newest["id"]}" selected' in sprint_picker
    assert f'value="{older["id"]}" selected' not in sprint_picker


def test_test_case_start_run_form_and_run_page(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    open_sprint = new_sprint(client, project["id"], "Open sprint")
    closed_sprint = new_sprint(client, project["id"], "Closed sprint")
    assert (
        client.patch(
            f"/sprints/{closed_sprint['id']}/state", json={"state": "active"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/sprints/{closed_sprint['id']}/state", json={"state": "closed"}
        ).status_code
        == 200
    )

    detail = page(client, f"/ui/test-cases/{case['id']}").text
    assert 'id="start-run-form"' in detail
    assert "Your name" in detail
    assert "Open sprint" in detail
    assert "Closed sprint" not in detail
    assert "/static/run-pages.js" in detail
    assert "Run history" in detail and "No runs yet" in detail

    run = post(
        client,
        "/runs",
        test_case_id=case["id"],
        executed_by="Yeşim",
        sprint_id=open_sprint["id"],
    )
    response = page(client, f"/ui/runs/{run['id']}")
    html = response.text
    assert 'id="main" data-poll' in html
    assert 'id="run-status" data-live' in html
    assert f'id="run-step-{run["steps"][0]["id"]}" data-live' in html
    assert "Login test" in html and "Yeşim" in html and "Open sprint" in html
    assert "Expected result" in html and "Passed" in html and "Failed" in html
    assert "/static/run-pages.js" in html

    result = client.put(
        f"/runs/{run['id']}/results/{run['steps'][0]['id']}",
        json={"result": "failed", "actual_result": "Denied", "note": "Retry"},
    )
    assert result.status_code == 200
    saved = page(client, f"/ui/runs/{run['id']}").text
    assert "<h3>Actual result</h3>" not in saved
    assert "<h3>Note</h3>" not in saved
    assert (
        '<textarea name="actual_result" rows="2" maxlength="5000">Denied</textarea>'
        in saved
    )
    assert '<textarea name="note" rows="2" maxlength="5000">Retry</textarea>' in saved
    assert "Failed" in saved

    no_steps = new_case(client, project["id"], title="No steps", steps=())
    no_steps_page = page(client, f"/ui/test-cases/{no_steps['id']}").text
    assert 'id="start-run-form"' not in no_steps_page


def test_test_case_and_requirement_history_use_saved_run_data(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirement = new_requirement(client, epic["id"])
    case = new_case(client, project["id"], requirements=[requirement["id"]])
    sprint = new_sprint(client, project["id"], "History sprint")
    run = post(
        client,
        "/runs",
        test_case_id=case["id"],
        executed_by="QA Analyst",
        sprint_id=sprint["id"],
    )
    saved = client.put(
        f"/runs/{run['id']}/results/{run['steps'][0]['id']}",
        json={"result": "failed"},
    )
    assert saved.status_code == 200

    case_html = page(client, f"/ui/test-cases/{case['id']}").text
    requirement_html = page(client, f"/ui/requirements/{requirement['id']}").text
    for html in (case_html, requirement_html):
        assert 'id="run-history" data-live' in html
        assert "Run history" in html
        assert "QA Analyst" in html
        assert "History sprint" in html
        assert "Failed" in html
        assert f"/ui/runs/{run['id']}" in html
    assert "No runs yet" not in case_html
    assert "No runs yet" not in requirement_html


def test_archived_run_pages_have_no_mutation_controls_or_page_scripts(client):
    project = new_project(client)
    case = new_case(client, project["id"])
    run = post(client, "/runs", test_case_id=case["id"], executed_by="QA")
    result = client.put(
        f"/runs/{run['id']}/results/{run['steps'][0]['id']}",
        json={"result": "failed", "actual_result": "Denied", "note": "Retry"},
    )
    assert result.status_code == 200
    archived = client.patch(f"/projects/{project['id']}", json={"archived": True})
    assert archived.status_code == 200

    case_html = page(client, f"/ui/test-cases/{case['id']}").text
    run_html = page(client, f"/ui/runs/{run['id']}").text
    for html in (case_html, run_html):
        assert "/static/run-pages.js" not in html
    assert 'id="start-run-form"' not in case_html
    for html in (case_html, run_html):
        assert 'data-result="passed"' not in html
        assert 'data-result="failed"' not in html
        assert 'name="actual_result"' not in html
        assert 'name="note"' not in html
    assert "<h3>Actual result</h3>" in run_html
    assert "Denied" in run_html
    assert "<h3>Note</h3>" in run_html
    assert "Retry" in run_html
    assert "read-only" in run_html


@pytest.mark.parametrize(
    "path",
    [
        "/ui/board?project_id=invalid",
        "/ui/board?project_id=1&sprint_id=invalid",
        "/ui/runs/invalid",
        "/ui/runs/999",
        "/ui/test-cases/invalid",
        "/ui/requirements/invalid",
    ],
)
def test_invalid_page_ids_return_html_404(client, path):
    response = page(client, path, status=404)
    assert "This " in response.text
    assert "application/json" not in response.headers["content-type"]


def test_board_with_invalid_sprint_id_returns_html_404(client):
    project = new_project(client)
    response = page(
        client,
        f"/ui/board?project_id={project['id']}&sprint_id=invalid",
        status=404,
    )
    assert "This project or sprint does not exist." in response.text


def test_run_history_empty_state_on_test_case_and_requirement_pages(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirement = new_requirement(client, epic["id"])
    case = new_case(client, project["id"], requirements=[requirement["id"]])

    case_page = page(client, f"/ui/test-cases/{case['id']}").text
    requirement_page = page(client, f"/ui/requirements/{requirement['id']}").text
    assert "No runs yet" in case_page
    assert "No runs yet" in requirement_page


def finish(client, run, outcome):
    for step in run["steps"]:
        response = client.put(
            f"/runs/{run['id']}/results/{step['id']}", json={"result": outcome}
        )
        assert response.status_code == 200, response.text


def test_test_runs_list_page_shows_filters_and_live_rows(client):
    project = new_project(client)
    epic = new_epic(client, project["id"])
    requirement = new_requirement(client, epic["id"])
    sprint = new_sprint(client, project["id"], "Sprint 1")
    login = new_case(client, project["id"], requirements=[requirement["id"]])
    other = new_case(client, project["id"], title="Logout test")
    failed = post(
        client,
        "/runs",
        test_case_id=login["id"],
        executed_by="Yeşim",
        sprint_id=sprint["id"],
    )
    finish(client, failed, "failed")
    passed = post(client, "/runs", test_case_id=other["id"], executed_by="Melike")
    finish(client, passed, "passed")
    open_run = post(client, "/runs", test_case_id=other["id"], executed_by="Burak")

    html = page(client, f"/ui/runs?project_id={project['id']}").text
    assert '<a href="/ui/runs?project_id=' in html and 'aria-current="page"' in html
    assert 'id="main" data-poll' in html
    assert 'id="summary" data-live' in html and 'id="run-rows" data-live' in html
    assert "3 runs · 1 in progress · 1 passed · 1 failed" in html
    for run in (failed, passed, open_run):
        assert f'href="/ui/runs/{run["id"]}"' in html
    assert login["code"] in html and requirement["code"] in html
    assert "Sprint 1" in html and "Yeşim" in html and "Melike" in html
    # Newest first: the open run was started last.
    assert html.index(f"Run #{open_run['id']}") < html.index(f"Run #{failed['id']}")
    assert '<option value="not_run"' not in html

    by_sprint = page(
        client, f"/ui/runs?project_id={project['id']}&sprint_id={sprint['id']}"
    ).text
    assert f"Run #{failed['id']}" in by_sprint
    assert f"Run #{passed['id']}" not in by_sprint
    assert "Clear" in by_sprint

    by_status = page(client, f"/ui/runs?project_id={project['id']}&status=passed").text
    assert f"Run #{passed['id']}" in by_status
    assert f"Run #{open_run['id']}" not in by_status

    by_case = page(
        client, f"/ui/runs?project_id={project['id']}&test_case_id={other['id']}"
    ).text
    assert f"Run #{passed['id']}" in by_case and f"Run #{failed['id']}" not in by_case

    by_text = page(client, f"/ui/runs?project_id={project['id']}&q=burak").text
    assert f"Run #{open_run['id']}" in by_text and f"Run #{passed['id']}" not in by_text

    none = page(client, f"/ui/runs?project_id={project['id']}&q=nobody").text
    assert "No run matches these filters." in none

    # Empty and unknown choices are ignored, like on the other list pages.
    ignored = page(
        client,
        f"/ui/runs?project_id={project['id']}&sprint_id=&status=not_run&test_case_id=x",
    ).text
    assert "3 runs" in ignored and "Clear" not in ignored

    run_page = page(client, f"/ui/runs/{failed['id']}").text
    assert f'href="/ui/runs?project_id={project["id"]}">← All runs' in run_page
    assert f'href="/ui/test-cases/{login["id"]}"' in run_page


def test_test_runs_list_page_empty_states_archived_and_escaping(client):
    empty = page(client, "/ui/runs").text
    assert "No project yet" in empty

    project = new_project(client, "Runs <b>page</b>")
    no_runs = page(client, f"/ui/runs?project_id={project['id']}").text
    assert "No runs yet" in no_runs and "0 runs" in no_runs
    assert "Runs &lt;b&gt;page&lt;/b&gt;" in no_runs

    case = new_case(client, project["id"], title="<script>alert(1)</script>")
    post(client, "/runs", test_case_id=case["id"], executed_by="<i>QA</i>")
    html = page(client, f"/ui/runs?project_id={project['id']}").text
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;i&gt;QA&lt;/i&gt;" in html

    assert client.patch(
        f"/projects/{project['id']}", json={"archived": True}
    ).status_code in (200, 204)
    archived = page(client, f"/ui/runs?project_id={project['id']}").text
    assert "This project is archived" in archived
