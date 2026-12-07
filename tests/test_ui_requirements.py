"""Tests for the shared page layout and the requirement pages (/ui)."""

from html.parser import HTMLParser

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'ui.db').as_posix()}")
    with TestClient(main.app) as c:
        yield c


def post(client, path, **body):
    r = client.post(path, json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def project(client):
    return post(client, "/projects", name="Shop demo")


@pytest.fixture
def epic(client, project):
    return post(client, "/epics", project_id=project["id"], title="Account")


def new_req(client, epic, title="User can log in", **fields):
    body = {"acceptance_criteria": ["It works"], **fields}
    return post(client, "/requirements", title=title, epic_id=epic["id"], **body)


def run_test(client, requirement, result):
    """A test case with one step, linked to the requirement and run once."""
    tc = post(
        client,
        "/test-cases",
        project_id=requirement["project_id"],
        title="Login test",
        requirement_ids=[requirement["id"]],
    )
    step = post(client, f"/test-cases/{tc['id']}/steps", action="Log in")["steps"][0]
    run = post(client, "/runs", test_case_id=tc["id"], executed_by="QA Analyst")
    r = client.put(f"/runs/{run['id']}/results/{step['id']}", json={"result": result})
    assert r.status_code == 200, r.text


def page(client, path, status_code=200, **params):
    r = client.get(path, params=params)
    assert r.status_code == status_code, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-store"
    return r.text


# ------------------------------------------------------------------ layout


def test_the_site_opens_on_the_pages(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == "/ui"
    assert "<h1>Requirements</h1>" in client.get("/").text


def test_the_site_asks_for_a_login_in_gate_mode(client, monkeypatch):
    monkeypatch.setenv("APP_AUTH_MODE", "gate")
    monkeypatch.setattr(main.auth, "enabled", True)
    monkeypatch.setattr(main.auth, "auth_url", "https://login.example")
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"].startswith("https://login.example/")


def test_ui_start_opens_the_requirements(client):
    r = client.get("/ui", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/ui/requirements"


def test_static_files_are_served(client):
    for name in ("app.css", "app.js", "requirement-form.js"):
        assert client.get(f"/static/{name}").status_code == 200


def test_pages_are_not_in_the_api_documentation(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if p.startswith("/ui")]


def test_menu_marks_the_current_block_and_keeps_the_project(client, project):
    html = page(client, "/ui/requirements")
    link = f'<a href="/ui/requirements?project_id={project["id"]}" aria-current="page">'
    assert link in html


# ------------------------------------------------------------------ list (FR-07)


def test_list_without_any_project(client):
    html = page(client, "/ui/requirements")
    assert "No project yet" in html
    assert "+ New requirement" not in html


def test_list_of_a_project_without_epics(client, project):
    html = page(client, "/ui/requirements")
    assert "no open epic yet" in html
    assert "+ New requirement" not in html


def test_empty_list(client, epic):
    html = page(client, "/ui/requirements")
    assert "No requirements yet." in html
    assert "+ New requirement" in html


def test_list_shows_status_tests_and_counts(client, epic):
    failed = new_req(client, epic, "Broken login")
    new_req(client, epic, "Pay by card")
    run_test(client, failed, "failed")

    html = page(client, "/ui/requirements")
    assert "2 requirements · 1 waiting · 1 failed · 0 verified" in html
    assert "0 / 1 passed" in html
    assert "No tests" in html
    assert f'href="/ui/requirements/{failed["id"]}"' in html


def test_list_shows_only_the_chosen_project(client, epic):
    new_req(client, epic, "In the shop")
    other = post(client, "/projects", name="Bank demo")
    other_epic = post(client, "/epics", project_id=other["id"], title="Loans")
    new_req(client, other_epic, "In the bank")

    html = page(client, "/ui/requirements", project_id=other["id"])
    assert "In the bank" in html
    assert "In the shop" not in html
    assert f'<option value="{other["id"]}" selected>Bank demo' in html


@pytest.mark.parametrize("project_id", ["", "abc", "999", "9" * 30, "²"])
def test_list_with_a_bad_project_shows_the_first_one(client, epic, project_id):
    new_req(client, epic, "In the shop")
    assert "In the shop" in page(client, "/ui/requirements", project_id=project_id)


@pytest.mark.parametrize(
    "filters",
    [
        {"q": "card"},
        {"q": " CARD ", "priority": "high"},
        {"priority": "high"},
        {"status": "failed"},
    ],
)
def test_filters(client, epic, filters):
    match = new_req(client, epic, "Pay by card", priority="high")
    new_req(client, epic, "User can log in", priority="low")
    run_test(client, match, "failed")

    html = page(client, "/ui/requirements", **filters)
    assert "Pay by card" in html
    assert "User can log in" not in html
    assert ">Clear</a>" in html


def test_filter_by_epic(client, project, epic):
    new_req(client, epic, "In account")
    other = post(client, "/epics", project_id=project["id"], title="Checkout")
    new_req(client, other, "In checkout")

    html = page(client, "/ui/requirements", epic_id=other["id"])
    assert "In checkout" in html
    assert "In account" not in html


def test_empty_and_unknown_filters_are_ignored(client, epic):
    new_req(client, epic, "Pay by card")
    html = page(
        client, "/ui/requirements", q="", epic_id="", priority="nonsense", status="x"
    )
    assert "Pay by card" in html
    assert ">Clear</a>" not in html


def test_no_match(client, epic):
    new_req(client, epic)
    html = page(client, "/ui/requirements", q="nothing like this")
    assert "No requirement matches these filters." in html


def test_archived_epics_are_hidden_until_asked_for(client, epic):
    new_req(client, epic, "Old feature")
    client.patch(f"/epics/{epic['id']}", json={"archived": True})
    assert "Old feature" not in page(client, "/ui/requirements")
    assert "Old feature" in page(client, "/ui/requirements", include_archived="true")


def test_archived_project_is_shown_read_only(client, project, epic):
    req = new_req(client, epic, "Old feature")
    client.patch(f"/projects/{project['id']}", json={"archived": True})

    html = page(client, "/ui/requirements", project_id=project["id"])
    assert "Old feature" in html
    assert "This project is archived" in html
    assert "+ New requirement" not in html
    html = page(client, f"/ui/requirements/{req['id']}")
    assert "read-only" in html
    assert "data-delete" not in html
    for path in (f"/ui/requirements/{req['id']}/edit", "/ui/requirements/new"):
        html = page(client, path, project_id=project["id"])
        assert "read-only" in html
        assert 'id="requirement-form"' not in html


# ------------------------------------------------------------------ form (FR-05, FR-06)


def test_new_form(client, epic):
    html = page(client, "/ui/requirements/new")
    assert 'data-url="/requirements" data-method="POST"' in html
    assert f'<option value="{epic["id"]}"' in html
    assert 'value="medium" checked' in html


def test_new_form_needs_a_project_and_an_epic(client):
    assert "There is no project yet" in page(client, "/ui/requirements/new")
    post(client, "/projects", name="Shop demo")
    assert "no open epic yet" in page(client, "/ui/requirements/new")


def test_edit_form_is_filled_in(client, epic):
    req = new_req(
        client,
        epic,
        description="\nAs a user",
        priority="critical",
        acceptance_criteria=["First", "Second"],
    )
    html = page(client, f"/ui/requirements/{req['id']}/edit")
    assert f'data-url="/requirements/{req["id"]}" data-method="PATCH"' in html
    assert 'value="User can log in"' in html
    # A browser drops the first line break after <textarea>; the text's own one stays.
    assert 'rows="3">\n\nAs a user</textarea>' in html
    assert 'value="critical" checked' in html
    assert html.index('value="First"') < html.index('value="Second"')


# ------------------------------------------------------------------ detail (FR-08)


@pytest.mark.parametrize(
    ("result", "pill"), [("failed", "Failed"), ("passed", "Verified")]
)
def test_detail_shows_the_tests_and_the_status(client, epic, result, pill):
    req = new_req(client, epic, acceptance_criteria=["Correct password works"])
    run_test(client, req, result)

    html = page(client, f"/ui/requirements/{req['id']}")
    assert '<main id="main" data-poll>' in html
    assert f">{pill}</span></span>" in html
    assert "Correct password works" in html
    assert "TC-001" in html
    assert "QA Analyst" in html


def test_detail_without_tests_and_with_a_sprint(client, project, epic):
    req = new_req(client, epic)
    sprint = post(
        client,
        "/sprints",
        project_id=project["id"],
        name="Sprint 7",
        goal="Demo",
        start_date="2026-12-07",
        end_date="2026-12-11",
    )
    client.put(f"/sprints/{sprint['id']}/requirements/{req['id']}")

    html = page(client, f"/ui/requirements/{req['id']}")
    assert "No test case is linked yet" in html
    assert "Sprint 7" in html


def test_detail_of_a_test_that_never_ran(client, epic):
    req = new_req(client, epic)
    post(
        client,
        "/test-cases",
        project_id=req["project_id"],
        title="Login test",
        requirement_ids=[req["id"]],
    )
    html = page(client, f"/ui/requirements/{req['id']}")
    assert "Not run" in html
    assert "Never" in html


def live_part(html, element_id):
    """The content of a data-live element: the part an open page replaces (FR-23)."""

    class Finder(HTMLParser):
        depth = 0
        text = ""

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if self.depth or (attrs.get("id") == element_id and "data-live" in attrs):
                self.depth += 1
                self.text += " ".join(v for k, v in attrs.items() if k == "datetime")

        def handle_endtag(self, tag):
            self.depth -= bool(self.depth)

        def handle_data(self, data):
            self.text += data if self.depth else ""

    finder = Finder()
    finder.feed(html)
    return finder.text


def test_live_list_counts_the_tests_while_the_status_stays_waiting(client, epic):
    req = new_req(client, epic)
    post(
        client,
        "/test-cases",
        project_id=req["project_id"],
        title="Not run yet",
        requirement_ids=[req["id"]],
    )
    before = live_part(page(client, "/ui/requirements"), "requirement-rows")
    assert "0 / 1 passed" in before
    run_test(client, req, "passed")

    after = live_part(page(client, "/ui/requirements"), "requirement-rows")
    assert "1 / 2 passed" in after
    assert "Waiting" in after


def test_live_detail_shows_a_new_run_with_the_same_result(client, epic):
    req = new_req(client, epic)
    run_test(client, req, "passed")
    tc = client.get(f"/requirements/{req['id']}").json()["test_cases"][0]
    step = client.get(f"/test-cases/{tc['id']}").json()["steps"][0]
    path = f"/ui/requirements/{req['id']}"
    before = live_part(page(client, path), "tests")

    run = post(client, "/runs", test_case_id=tc["id"], executed_by="Second tester")
    client.put(f"/runs/{run['id']}/results/{step['id']}", json={"result": "passed"})

    after = live_part(page(client, path), "tests")
    assert "QA Analyst" in before
    assert "Second tester" in after
    assert run["started_at"][:19] in after


def test_unknown_requirement_is_a_404_page(client):
    for address in ("999", "999/edit", "abc", "abc/edit", "9" * 30):
        html = page(client, f"/ui/requirements/{address}", status_code=404)
        assert "does not exist" in html


def test_user_text_is_escaped(client, epic):
    attack = '"><script>alert(1)</script>'
    req = new_req(
        client, epic, attack, description=attack, acceptance_criteria=[attack]
    )
    for path in ("", f"/{req['id']}", f"/{req['id']}/edit"):
        html = page(client, f"/ui/requirements{path}", q="<script>alert")
        assert "<script>alert" not in html
        assert "&lt;script&gt;alert" in html
