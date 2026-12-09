"""Tests for the test case pages (/ui/test-cases)."""

import pytest
from fastapi.testclient import TestClient

import main

URL = "/ui/test-cases"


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


@pytest.fixture
def requirement(client, epic):
    return new_req(client, epic, "User can log in")


def new_req(client, epic, title):
    return post(
        client,
        "/requirements",
        title=title,
        epic_id=epic["id"],
        acceptance_criteria=["It works"],
    )


def new_case(client, project, title="Login test", steps=(), **fields):
    tc = post(client, "/test-cases", project_id=project["id"], title=title, **fields)
    for action in steps:
        tc = post(client, f"/test-cases/{tc['id']}/steps", action=action)
    return tc


def run_case(client, test_case, result):
    run = post(client, "/runs", test_case_id=test_case["id"], executed_by="QA Analyst")
    for step in test_case["steps"]:
        r = client.put(
            f"/runs/{run['id']}/results/{step['id']}", json={"result": result}
        )
        assert r.status_code == 200, r.text


def page(client, path=URL, status_code=200, **params):
    r = client.get(path, params=params)
    assert r.status_code == status_code, r.text
    assert r.headers["content-type"].startswith("text/html")
    return r.text


# ------------------------------------------------------------------ list (FR-09)


def test_menu_links_to_the_test_cases(client, project):
    link = f'<a href="{URL}?project_id={project["id"]}"'
    assert link in page(client, "/ui/requirements")
    assert f'{link} aria-current="page">' in page(client)


def test_list_without_any_project(client):
    html = page(client)
    assert "No project yet" in html
    assert "+ New test case" not in html


def test_empty_list(client, project):
    html = page(client)
    assert "No test cases yet." in html
    assert "+ New test case" in html


def test_list_shows_requirements_steps_status_and_counts(client, project, requirement):
    tc = new_case(
        client, project, steps=["Open", "Log in"], requirement_ids=[requirement["id"]]
    )
    new_case(client, project, "Pay by card")
    run_case(client, tc, "failed")

    html = page(client)
    assert "2 test cases · 1 not run · 0 in progress · 0 passed · 1 failed" in html
    assert '<td class="muted">REQ-001</td>' in html
    assert '<td class="muted">2</td>' in html
    assert 'pill-failed">Failed<' in html
    assert f'href="{URL}/{tc["id"]}"' in html


def test_list_shows_only_the_chosen_project(client, project):
    new_case(client, project, "In the shop")
    other = post(client, "/projects", name="Bank demo")
    new_case(client, other, "In the bank")
    html = page(client, project_id=other["id"])
    assert "In the bank" in html
    assert "In the shop" not in html


@pytest.mark.parametrize(
    "filters",
    [
        {"q": " LOGIN "},
        {"status": "passed"},
        {"requirement_id": "1"},
        {"q": "login", "status": "passed", "requirement_id": "1"},
    ],
)
def test_filters(client, project, requirement, filters):
    assert requirement["id"] == 1
    tc = new_case(client, project, steps=["Log in"], requirement_ids=[1])
    new_case(client, project, "Pay by card")
    run_case(client, tc, "passed")

    html = page(client, **filters)
    assert "Login test" in html
    assert "Pay by card" not in html
    assert ">Clear</a>" in html


def test_empty_and_unknown_filters_are_ignored(client, project):
    new_case(client, project)
    html = page(client, q="", requirement_id="abc", status="nonsense")
    assert "Login test" in html
    assert ">Clear</a>" not in html


def test_no_match(client, project):
    new_case(client, project)
    assert "No test case matches these filters." in page(client, q="nothing")


# ------------------------------------------------------------------ form (FR-09, FR-10)


def test_new_form_offers_only_open_requirements(client, project, requirement):
    old = post(client, "/epics", project_id=project["id"], title="Old")
    new_req(client, old, "Old feature")
    client.patch(f"/epics/{old['id']}", json={"archived": True})

    html = page(client, f"{URL}/new")
    assert 'data-url="/test-cases" data-method="POST"' in html
    assert f'data-project="{project["id"]}"' in html
    assert f'name="requirement" value="{requirement["id"]}"' in html
    assert "Old feature" not in html


def test_new_form_without_project_or_requirements(client):
    assert "There is no project yet" in page(client, f"{URL}/new")
    post(client, "/projects", name="Shop demo")
    html = page(client, f"{URL}/new")
    assert "no open requirement yet" in html
    assert 'id="test-case-form"' in html  # a link is not required


def test_edit_form_is_filled_in(client, project):
    tc = new_case(client, project, preconditions="\nA user exists")
    html = page(client, f"{URL}/{tc['id']}/edit")
    assert f'data-url="/test-cases/{tc["id"]}" data-method="PATCH"' in html
    assert 'value="Login test"' in html
    # A browser drops the first line break after <textarea>; the text's own one stays.
    assert ">\n\nA user exists</textarea>" in html
    assert 'name="requirement"' not in html


# ------------------------------------------------------------------ detail (FR-10 ... 13)


def test_detail_shows_the_steps_in_order(client, project):
    tc = new_case(client, project, steps=["Open page", "Type password"])
    ids = [s["id"] for s in tc["steps"]]
    r = client.put(f"/test-cases/{tc['id']}/steps/order", json={"step_ids": ids[::-1]})
    assert r.status_code == 200

    html = page(client, f"{URL}/{tc['id']}")
    assert '<main id="main" data-poll>' in html
    assert html.index("Type password") < html.index("Open page")
    # The first step cannot go up and the last one cannot go down.
    assert 'aria-label="Move step 1 up" disabled' in html
    assert 'aria-label="Move step 2 down" disabled' in html
    assert 'aria-label="Move step 1 down">' in html


def test_detail_of_a_new_test_case(client, project):
    tc = new_case(client, project)
    html = page(client, f"{URL}/{tc['id']}")
    for text in ("Not run", "No steps yet.", "No preconditions.", "Never"):
        assert text in html
    assert "No requirement is linked" in html
    assert "no other open requirement to link" in html


def test_detail_shows_the_latest_run(client, project):
    tc = new_case(client, project, steps=["Log in"])
    run_case(client, tc, "failed")
    run_case(client, tc, "passed")
    html = page(client, f"{URL}/{tc['id']}")
    assert 'pill-passed">Passed<' in html
    assert "<dt>Runs</dt><dd>2</dd>" in html
    assert "QA Analyst" in html


def test_detail_links_and_offers_requirements(client, project, epic, requirement):
    other = new_req(client, epic, "Pay by card")
    tc = new_case(client, project, requirement_ids=[requirement["id"]])
    html = page(client, f"{URL}/{tc['id']}")
    assert f'href="/ui/requirements/{requirement["id"]}"' in html
    assert f'data-unlink="{requirement["id"]}"' in html
    assert f'<option value="{other["id"]}">' in html
    assert f'<option value="{requirement["id"]}">' not in html


def test_link_to_an_archived_requirement_cannot_be_removed(
    client, project, epic, requirement
):
    tc = new_case(client, project, requirement_ids=[requirement["id"]])
    client.patch(f"/epics/{epic['id']}", json={"archived": True})
    html = page(client, f"{URL}/{tc['id']}")
    assert "User can log in" in html
    assert "data-unlink" not in html


def test_requirement_page_links_to_the_test_case(client, project, requirement):
    tc = new_case(client, project, requirement_ids=[requirement["id"]])
    html = page(client, f"/ui/requirements/{requirement['id']}")
    assert f'<a href="{URL}/{tc["id"]}">TC-001</a>' in html


# ------------------------------------------------------------------ all pages


def test_archived_project_is_shown_read_only(client, project, requirement):
    tc = new_case(
        client, project, steps=["Log in"], requirement_ids=[requirement["id"]]
    )
    client.patch(f"/projects/{project['id']}", json={"archived": True})

    html = page(client, project_id=project["id"])
    assert "Login test" in html
    assert "+ New test case" not in html
    html = page(client, f"{URL}/{tc['id']}")
    assert "Log in" in html
    assert "read-only" in html
    for control in ("data-delete", "data-action", "data-unlink", "<textarea", "copy"):
        assert control not in html
    for path in (f"{URL}/{tc['id']}/edit", f"{URL}/new"):
        html = page(client, path, project_id=project["id"])
        assert "read-only" in html
        assert 'id="test-case-form"' not in html


def test_unknown_test_case_is_a_404_page(client):
    for address in ("999", "999/edit", "abc", "abc/edit", "9" * 30):
        html = page(client, f"{URL}/{address}", status_code=404)
        assert "does not exist" in html


def test_user_text_is_escaped(client, project, epic):
    attack = '"><script>alert(1)</script>'
    req = new_req(client, epic, attack)
    tc = new_case(
        client,
        project,
        attack,
        steps=[attack],
        preconditions=attack,
        requirement_ids=[req["id"]],
    )
    for path in ("", "/new", f"/{tc['id']}", f"/{tc['id']}/edit"):
        html = page(client, URL + path)
        assert "<script>alert" not in html
        assert "&lt;script&gt;alert" in html


def test_scripts_are_served(client):
    for name in ("test-case-form.js", "test-case-detail.js"):
        assert client.get(f"/static/{name}").status_code == 200
