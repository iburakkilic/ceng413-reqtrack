"""Tests for the dashboard (/ui/dashboard) and the project switcher in the sidebar."""

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}"
    )
    with TestClient(main.app) as test_client:
        yield test_client


def post(client, path, **body):
    response = client.post(path, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def page(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/html")
    return response.text


def new_requirement(client, epic_id, title):
    return post(
        client,
        "/requirements",
        title=title,
        epic_id=epic_id,
        acceptance_criteria=["It works"],
    )


def new_case(client, project_id, title, requirement_ids):
    case = post(
        client,
        "/test-cases",
        project_id=project_id,
        title=title,
        requirement_ids=requirement_ids,
    )
    return post(client, f"/test-cases/{case['id']}/steps", action="Do it")


def run(client, case, outcome):
    started = post(client, "/runs", test_case_id=case["id"], executed_by="Yeşim")
    for step in started["steps"]:
        response = client.put(
            f"/runs/{started['id']}/results/{step['id']}", json={"result": outcome}
        )
        assert response.status_code == 200, response.text
    return started


def test_site_opens_on_the_dashboard_with_menu_entry(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "<h1>Dashboard</h1>" in home.text
    assert '<a href="/ui/dashboard" aria-current="page">Dashboard</a>' in home.text


def test_dashboard_without_a_project(client):
    html = page(client, "/ui/dashboard")
    assert "No project yet" in html
    assert 'href="/ui/projects"' in html
    assert "project-switcher" not in html


def test_dashboard_counts_progress_attention_and_recent_runs(client):
    project = post(client, "/projects", name="Library App", description="Lending")
    epic = post(client, "/epics", project_id=project["id"], title="Lending")
    verified = new_requirement(client, epic["id"], "View book details")
    failed = new_requirement(client, epic["id"], "Borrow a book")
    waiting = new_requirement(client, epic["id"], "Return a book")
    untested = new_requirement(client, epic["id"], "Overdue reminder")
    passed_case = new_case(client, project["id"], "Open detail", [verified["id"]])
    failed_case = new_case(client, project["id"], "Borrow Dune", [failed["id"]])
    new_case(client, project["id"], "Return Dune", [waiting["id"]])
    sprint = post(
        client,
        "/sprints",
        project_id=project["id"],
        name="Sprint 1",
        goal="Core lending",
        start_date="2026-12-07",
        end_date="2026-12-20",
    )
    for requirement in (verified, failed, waiting):
        response = client.put(
            f"/sprints/{sprint['id']}/requirements/{requirement['id']}"
        )
        assert response.status_code == 200, response.text
    response = client.patch(f"/sprints/{sprint['id']}/state", json={"state": "active"})
    assert response.status_code == 200, response.text
    first = run(client, passed_case, "passed")
    last = run(client, failed_case, "failed")

    html = page(client, f"/ui/dashboard?project_id={project['id']}")
    assert 'id="main" data-poll' in html
    for part in ("dash-stats", "dash-sprints", "dash-attention", "dash-runs"):
        assert f'id="{part}" data-live' in html
    assert "Library App · Lending" in html
    # 4 requirements: 1 verified (25 %), 1 failed, 2 waiting (one has no tests).
    assert '<p class="stat-number">4</p>' in html
    assert "<strong>25 %</strong> verified" in html
    assert "2 waiting" in html and "1 failed" in html and "1 verified" in html
    # 3 test cases: 1 passed, 1 failed, 1 not run. 1 sprint, active.
    assert '<p class="stat-number">3</p>' in html and "1 not run" in html
    assert "1 active" in html
    assert "Sprint 1" in html and "Core lending" in html
    assert "07 Dec – 20 Dec 2026 · 3 requirements" in html
    assert 'class="seg seg-verified"' in html and 'class="seg seg-failed"' in html
    # Needs attention: the failed requirement and the one without tests.
    attention = html[html.index('id="dash-attention"') : html.index('id="dash-runs"')]
    assert f'href="/ui/requirements/{failed["id"]}"' in attention
    assert f'href="/ui/requirements/{untested["id"]}"' in attention
    assert "No tests" in attention
    assert f'href="/ui/requirements/{verified["id"]}"' not in attention
    assert f'href="/ui/requirements/{waiting["id"]}"' not in attention
    # Recent runs, newest first.
    runs = html[html.index('id="dash-runs"') :]
    assert runs.index(f"#{last['id']}") < runs.index(f"#{first['id']}")
    assert "Yeşim" in runs


def test_dashboard_empty_project_archived_project_and_escaping(client):
    project = post(client, "/projects", name="<b>Empty</b>")
    html = page(client, f"/ui/dashboard?project_id={project['id']}")
    assert "&lt;b&gt;Empty&lt;/b&gt;" in html and "<b>Empty</b>" not in html
    assert "<strong>0 %</strong> verified" in html
    assert "No active sprint" in html
    assert "Nothing failed and every requirement has a test." in html
    assert "No runs yet" in html

    response = client.patch(f"/projects/{project['id']}", json={"archived": True})
    assert response.status_code == 200, response.text
    archived = page(client, f"/ui/dashboard?project_id={project['id']}")
    assert "This project is archived" in archived


def test_project_switcher_lists_projects_and_keeps_the_page(client):
    first = post(client, "/projects", name="Alpha")
    second = post(client, "/projects", name="Beta")
    old = post(client, "/projects", name="Old")
    response = client.patch(f"/projects/{old['id']}", json={"archived": True})
    assert response.status_code == 200, response.text

    html = page(client, f"/ui/test-cases?project_id={second['id']}")
    assert '<details class="project-switcher">' in html
    assert '<span class="switcher-name">Beta' in html
    assert (
        f'<a href="/ui/test-cases?project_id={second["id"]}" aria-current="true">'
        in html
    )
    assert f'<a href="/ui/test-cases?project_id={first["id"]}">' in html
    # The last entry of the panel opens the new project form.
    assert f'<a href="/ui/projects/new?project_id={second["id"]}">' in html
    assert "Create project</span>" in html
    # Archived projects are listed only while one of them is being viewed.
    assert f'?project_id={old["id"]}"' not in html
    viewing_old = page(client, f"/ui/dashboard?project_id={old['id']}")
    assert f'<a href="/ui/dashboard?project_id={old["id"]}" aria-current="true">' in (
        viewing_old
    )
    assert '<span class="pill">archived</span>' in viewing_old


def test_unknown_project_falls_back_to_the_first_one(client):
    project = post(client, "/projects", name="Alpha")
    for value in ("", "abc", "999"):
        html = page(client, f"/ui/dashboard?project_id={value}")
        assert '<span class="switcher-name">Alpha' in html
        assert f'href="/ui/requirements?project_id={project["id"]}"' in html
