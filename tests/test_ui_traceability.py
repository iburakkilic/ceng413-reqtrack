"""Tests for the traceability page (/ui/traceability)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL", f"sqlite:///{(tmp_path / 'traceability.db').as_posix()}"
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


def new_case(client, project_id, title, requirement_ids, steps=("Open", "Check")):
    case = post(
        client,
        "/test-cases",
        project_id=project_id,
        title=title,
        requirement_ids=requirement_ids,
    )
    for action in steps:
        case = post(client, f"/test-cases/{case['id']}/steps", action=action)
    return case


def run(client, case, outcomes, executed_by="Yeşim"):
    started = post(client, "/runs", test_case_id=case["id"], executed_by=executed_by)
    for step, outcome in zip(started["steps"], outcomes, strict=False):
        response = client.put(
            f"/runs/{started['id']}/results/{step['id']}", json={"result": outcome}
        )
        assert response.status_code == 200, response.text
    return started


@pytest.fixture
def library(client):
    project = post(client, "/projects", name="Library App")
    catalogue = post(client, "/epics", project_id=project["id"], title="Catalogue")
    lending = post(client, "/epics", project_id=project["id"], title="Lending")
    search = new_requirement(client, catalogue["id"], "Search books")
    borrow = new_requirement(client, lending["id"], "Borrow a book")
    reminder = new_requirement(client, lending["id"], "Overdue reminder")
    by_title = new_case(client, project["id"], "Search by title", [search["id"]])
    by_author = new_case(client, project["id"], "Search by author", [search["id"]])
    borrow_case = new_case(
        client,
        project["id"],
        "Borrow Dune",
        [borrow["id"]],
        ("Open", "Borrow", "Limit"),
    )
    orphan = new_case(client, project["id"], "Smoke test", [])
    passed_run = run(client, by_title, ["passed", "passed"])
    failed_run = run(client, borrow_case, ["passed", "failed"], executed_by="Burak")
    return {
        "project": project,
        "catalogue": catalogue,
        "lending": lending,
        "search": search,
        "borrow": borrow,
        "reminder": reminder,
        "by_title": by_title,
        "by_author": by_author,
        "borrow_case": borrow_case,
        "orphan": orphan,
        "passed_run": passed_run,
        "failed_run": failed_run,
    }


def test_traceability_menu_entry_and_empty_site(client):
    html = page(client, "/ui/traceability")
    assert '<a href="/ui/traceability" aria-current="page">Traceability</a>' in html
    assert "No project yet" in html


def test_traceability_shows_the_whole_chain(client, library):
    project = library["project"]
    html = page(client, f"/ui/traceability?project_id={project['id']}")
    assert 'id="main" data-poll' in html
    for part in ("summary", "trace-groups", "trace-unlinked"):
        assert f'id="{part}" data-live' in html
    # 3 requirements, 2 of them with tests; 1 test case without a requirement.
    assert "3 requirements · 2 with tests (66 % covered)" in html
    assert "1 test case without a requirement" in html
    # Grouped by epic, with every requirement and its test cases.
    assert html.index("Catalogue") < html.index("Lending")
    search = html[html.index(library["search"]["code"]) : html.index("Borrow a book")]
    assert library["by_title"]["code"] in search
    assert library["by_author"]["code"] in search
    assert 'rowspan="2"' in search
    assert "Never run" in search
    # The latest run of each test case, step by step.
    borrow = html[html.index("Borrow a book") : html.index("Overdue reminder")]
    assert f'href="/ui/runs/{library["failed_run"]["id"]}"' in borrow
    assert "Burak" in borrow
    assert borrow.count("step-dot step-passed") == 1
    assert borrow.count("step-dot step-failed") == 1
    assert borrow.count("step-dot step-none") == 1
    assert "Step 3: no result" in borrow
    assert '<span class="pill pill-failed">Failed</span>' in borrow
    # A requirement without tests is shown as a gap.
    reminder = html[html.index("Overdue reminder") : html.index('id="trace-unlinked"')]
    assert "No tests" in reminder and "Nothing proves this requirement yet." in reminder
    # The test case that proves no requirement.
    unlinked = html[html.index('id="trace-unlinked"') :]
    assert library["orphan"]["code"] in unlinked
    assert library["by_title"]["code"] not in unlinked


def test_traceability_filters(client, library):
    base = f"/ui/traceability?project_id={library['project']['id']}"
    by_epic = page(client, f"{base}&epic_id={library['catalogue']['id']}")
    assert "Search books" in by_epic and "Borrow a book" not in by_epic
    assert "Clear" in by_epic

    failed = page(client, f"{base}&status=failed")
    assert "Borrow a book" in failed
    assert "Search books" not in failed and "Overdue reminder" not in failed

    gaps = page(client, f"{base}&gaps=true")
    assert "Overdue reminder" in gaps
    assert "Search books" not in gaps and "Borrow a book" not in gaps
    assert 'value="true" data-autosubmit checked' in gaps

    none = page(client, f"{base}&status=verified")
    assert "No requirement matches these filters." in none

    # Empty and unknown values are ignored, like on the other list pages.
    ignored = page(client, f"{base}&epic_id=abc&status=broken&gaps=yes")
    assert "Search books" in ignored and "Overdue reminder" in ignored
    assert "Clear" not in ignored


def test_traceability_without_requirements_archived_and_escaping(client):
    project = post(client, "/projects", name="<b>Bank</b>")
    html = page(client, f"/ui/traceability?project_id={project['id']}")
    assert "0 requirements · 0 with tests (0 % covered)" in html
    assert "No requirements yet." in html
    assert "Every test case is linked to a requirement." in html
    assert "&lt;b&gt;Bank&lt;/b&gt;" in html and "<b>Bank</b>" not in html

    epic = post(client, "/epics", project_id=project["id"], title="<i>Loans</i>")
    requirement = new_requirement(client, epic["id"], "<script>x</script>")
    new_case(client, project["id"], "No steps", [requirement["id"]], steps=())
    html = page(client, f"/ui/traceability?project_id={project['id']}")
    assert "&lt;i&gt;Loans&lt;/i&gt;" in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html and "<script>x" not in html
    assert "No steps" in html

    response = client.patch(f"/projects/{project['id']}", json={"archived": True})
    assert response.status_code == 200, response.text
    archived = page(client, f"/ui/traceability?project_id={project['id']}")
    assert "This project is archived" in archived
    assert "&lt;script&gt;x&lt;/script&gt;" in archived


def test_hidden_step_labels_stay_inside_the_scrolling_card():
    """The hidden step labels are position: absolute. The scrolling card must be their
    containing block, otherwise they stretch the whole page sideways on a phone."""
    css_path = Path(__file__).resolve().parent.parent / "app" / "static" / "app.css"
    rule = re.search(r"\.table-card \{([^}]*)\}", css_path.read_text(encoding="utf-8"))
    assert rule is not None
    assert "position: relative" in rule.group(1)
    assert "overflow-x: auto" in rule.group(1)
