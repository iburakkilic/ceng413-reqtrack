"""API tests for the requirements block (FR-05 ... FR-08)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
from app.models import (
    Epic,
    Project,
    Requirement,
    StepResult,
    TestCase,
    TestRun,
    TestStep,
)
from app.routers import requirements as requirements_router
from app.status import StepOutcome

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'req.db').as_posix()}")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def session(client):
    """A database session on the same database the app uses."""
    with client.app.state.session_factory() as s:
        yield s


def new_req(client, title="User can log in", criteria=("It works",), **fields):
    body = {"title": title, "acceptance_criteria": list(criteria), **fields}
    r = client.post("/requirements", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def make_epic(session, project_name="Shop", title="Checkout", **epic_fields):
    project = Project(name=project_name)
    epic = Epic(project=project, title=title, **epic_fields)
    session.add(epic)
    session.commit()
    return epic


def link_test_case(session, requirement_id, code, outcomes=None, started_at=T0):
    """A test case linked to the requirement; outcomes=None means it never ran."""
    requirement = session.get(Requirement, requirement_id)
    tc = TestCase(
        project_id=requirement.project_id,
        code=code,
        title=f"Test {code}",
        requirements=[requirement],
        steps=[TestStep(position=1, action="Do it", expected_result="Done")],
    )
    session.add(tc)
    session.flush()
    if outcomes is not None:
        results = [
            StepResult(test_step_id=tc.steps[0].id, result=outcome.value)
            for outcome in outcomes
        ]
        session.add(TestRun(test_case=tc, started_at=started_at, step_results=results))
    session.commit()
    return tc


# ---------------------------------------------------------------- FR-05 create


def test_create_with_acceptance_criteria(client):
    body = new_req(
        client,
        criteria=[
            "Correct password opens the home page",
            "Wrong password shows an error",
        ],
        description="As a user I want to log in",
        priority="high",
    )
    assert body["code"] == "REQ-001"
    assert body["title"] == "User can log in"
    assert body["description"] == "As a user I want to log in"
    assert body["priority"] == "high"
    assert body["status"] == "waiting"  # no linked tests yet
    assert body["test_cases"] == []
    assert [(c["position"], c["text"]) for c in body["acceptance_criteria"]] == [
        (1, "Correct password opens the home page"),
        (2, "Wrong password shows an error"),
    ]


def test_create_defaults(client):
    body = new_req(client)
    assert body["description"] == ""
    assert body["priority"] == "medium"


def test_create_under_a_given_epic(client, session):
    epic = make_epic(session)
    body = new_req(client, epic_id=epic.id)
    assert body["epic_id"] == epic.id
    assert body["project_id"] == epic.project_id
    assert body["code"] == "REQ-001"


def test_codes_are_numbered_per_project(client, session):
    epic = make_epic(session)
    assert new_req(client)["code"] == "REQ-001"  # default project
    assert new_req(client)["code"] == "REQ-002"
    assert new_req(client, epic_id=epic.id)["code"] == "REQ-001"  # another project


def test_title_and_criteria_are_trimmed(client):
    body = new_req(client, title="  Spaces  ", criteria=["  one  "])
    assert body["title"] == "Spaces"
    assert body["acceptance_criteria"][0]["text"] == "one"


@pytest.mark.parametrize(
    "payload",
    [
        {"acceptance_criteria": ["c"]},  # no title
        {"title": "", "acceptance_criteria": ["c"]},
        {"title": "   ", "acceptance_criteria": ["c"]},
        {"title": "x" * 201, "acceptance_criteria": ["c"]},
        {"title": "x"},  # no criteria
        {"title": "x", "acceptance_criteria": []},
        {"title": "x", "acceptance_criteria": ["  "]},
        {"title": "x", "acceptance_criteria": ["c"], "priority": "urgent"},
    ],
)
def test_invalid_create_is_422(client, payload):
    assert client.post("/requirements", json=payload).status_code == 422


def test_create_with_unknown_epic_is_404(client):
    r = client.post(
        "/requirements",
        json={"title": "x", "acceptance_criteria": ["c"], "epic_id": 999},
    )
    assert r.status_code == 404


@pytest.mark.parametrize("archived", ["project", "epic"])
def test_create_in_archived_project_or_epic_is_409(client, session, archived):
    epic = make_epic(session)
    if archived == "project":
        epic.project.archived = True
    else:
        epic.archived = True
    session.commit()
    r = client.post(
        "/requirements",
        json={"title": "x", "acceptance_criteria": ["c"], "epic_id": epic.id},
    )
    assert r.status_code == 409


def test_create_retries_when_the_code_was_just_taken(client, monkeypatch):
    new_req(client)  # REQ-001 exists
    real_next_code = requirements_router.next_code
    calls = []

    def stale_then_real(db, project_id):
        calls.append(project_id)
        return "REQ-001" if len(calls) == 1 else real_next_code(db, project_id)

    monkeypatch.setattr(requirements_router, "next_code", stale_then_real)
    body = new_req(client, title="Second")
    assert body["code"] == "REQ-002"
    assert len(calls) == 2


def test_create_gives_up_after_repeated_conflicts(client, monkeypatch):
    new_req(client)
    monkeypatch.setattr(
        requirements_router, "next_code", lambda db, project_id: "REQ-001"
    )
    with TestClient(main.app, raise_server_exceptions=False) as c:
        r = c.post("/requirements", json={"title": "x", "acceptance_criteria": ["c"]})
    assert r.status_code == 500


# ---------------------------------------------------------------- FR-06 edit and delete


def test_update_only_the_fields_sent(client):
    created = new_req(client, description="old", criteria=["a", "b"])
    r = client.patch(f"/requirements/{created['id']}", json={"title": "New title"})
    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "New title"
    assert body["description"] == "old"
    assert body["priority"] == "medium"
    assert [c["text"] for c in body["acceptance_criteria"]] == ["a", "b"]
    assert body["code"] == created["code"]


def test_update_replaces_acceptance_criteria(client):
    created = new_req(client, criteria=["a", "b"])
    body = client.patch(
        f"/requirements/{created['id']}", json={"acceptance_criteria": ["c", "a"]}
    ).json()
    assert [(c["position"], c["text"]) for c in body["acceptance_criteria"]] == [
        (1, "c"),
        (2, "a"),
    ]
    assert body["updated_at"] >= created["updated_at"]


def test_update_description_and_priority(client):
    created = new_req(client)
    body = client.patch(
        f"/requirements/{created['id']}",
        json={"description": "", "priority": "critical"},
    ).json()
    assert body["description"] == ""
    assert body["priority"] == "critical"


def test_move_to_another_epic_of_the_same_project(client, session):
    epic = make_epic(session)
    other = Epic(project_id=epic.project_id, title="Payment")
    session.add(other)
    session.commit()
    created = new_req(client, epic_id=epic.id)
    body = client.patch(
        f"/requirements/{created['id']}", json={"epic_id": other.id}
    ).json()
    assert body["epic_id"] == other.id
    assert body["code"] == created["code"]


def test_move_to_an_epic_of_another_project_is_409(client, session):
    other_project_epic = make_epic(session)
    created = new_req(client)  # default project
    r = client.patch(
        f"/requirements/{created['id']}", json={"epic_id": other_project_epic.id}
    )
    assert r.status_code == 409


def test_move_to_unknown_epic_is_404(client):
    created = new_req(client)
    assert (
        client.patch(
            f"/requirements/{created['id']}", json={"epic_id": 999}
        ).status_code
        == 404
    )


def test_move_to_archived_epic_is_409(client, session):
    epic = make_epic(session)
    archived = Epic(project_id=epic.project_id, title="Old", archived=True)
    session.add(archived)
    session.commit()
    created = new_req(client, epic_id=epic.id)
    r = client.patch(f"/requirements/{created['id']}", json={"epic_id": archived.id})
    assert r.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "  "},
        {"acceptance_criteria": []},
        {"priority": "urgent"},
    ],
)
def test_invalid_update_is_422(client, payload):
    created = new_req(client)
    assert (
        client.patch(f"/requirements/{created['id']}", json=payload).status_code == 422
    )


def test_update_unknown_requirement_is_404(client):
    assert client.patch("/requirements/999", json={"title": "x"}).status_code == 404


def test_requirement_in_archived_epic_is_read_only(client, session):
    epic = make_epic(session)
    created = new_req(client, epic_id=epic.id)
    session.get(Epic, epic.id).archived = True
    session.commit()
    url = f"/requirements/{created['id']}"
    assert client.patch(url, json={"title": "x"}).status_code == 409
    assert client.delete(url).status_code == 409
    assert client.get(url).status_code == 200  # still readable


def test_delete(client, session):
    created = new_req(client, criteria=["a", "b"])
    tc = link_test_case(session, created["id"], "TC-001")
    r = client.delete(f"/requirements/{created['id']}")
    assert r.status_code == 204
    assert client.get(f"/requirements/{created['id']}").status_code == 404
    session.expire_all()
    assert session.get(TestCase, tc.id).requirements == []  # the test case stays


def test_delete_unknown_requirement_is_404(client):
    assert client.delete("/requirements/999").status_code == 404


def test_code_is_not_reused_while_a_higher_one_exists(client):
    first = new_req(client, title="First")
    new_req(client, title="Second")
    client.delete(f"/requirements/{first['id']}")
    assert new_req(client, title="Third")["code"] == "REQ-003"


# ---------------------------------------------------------------- FR-07 filter


@pytest.fixture
def three_requirements(client, session):
    epic = make_epic(session)
    login = new_req(client, title="User can log in", priority="high", epic_id=epic.id)
    search = new_req(
        client, title="Search products", description="Find by name", epic_id=epic.id
    )
    report = new_req(client, title="Monthly report", priority="high")  # default project
    return epic, login, search, report


def codes_and_titles(response):
    assert response.status_code == 200
    return [i["title"] for i in response.json()]


def test_list_without_filters(client, three_requirements):
    titles = codes_and_titles(client.get("/requirements"))
    assert sorted(titles) == ["Monthly report", "Search products", "User can log in"]


def test_filter_by_project_and_epic(client, three_requirements):
    epic, *_ = three_requirements
    by_project = client.get("/requirements", params={"project_id": epic.project_id})
    by_epic = client.get("/requirements", params={"epic_id": epic.id})
    assert codes_and_titles(by_project) == ["User can log in", "Search products"]
    assert codes_and_titles(by_epic) == ["User can log in", "Search products"]


def test_filter_by_priority(client, three_requirements):
    r = client.get("/requirements", params={"priority": "high"})
    assert sorted(codes_and_titles(r)) == ["Monthly report", "User can log in"]


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("login", []),
        ("LOG IN", ["User can log in"]),  # case-insensitive
        ("by name", ["Search products"]),  # description
        ("REQ-002", ["Search products"]),  # code
        ("100%", []),  # % is a normal character, not a wildcard
        ("   ", ["User can log in", "Search products", "Monthly report"]),  # ignored
    ],
)
def test_text_search(client, three_requirements, q, expected):
    r = client.get("/requirements", params={"q": q})
    assert sorted(codes_and_titles(r)) == sorted(expected)


def test_filter_by_status(client, session, three_requirements):
    _, login, search, _ = three_requirements
    link_test_case(session, login["id"], "TC-001", [StepOutcome.FAILED])
    link_test_case(session, search["id"], "TC-002", [StepOutcome.PASSED])
    assert codes_and_titles(
        client.get("/requirements", params={"status": "failed"})
    ) == ["User can log in"]
    assert codes_and_titles(
        client.get("/requirements", params={"status": "verified"})
    ) == ["Search products"]
    assert codes_and_titles(
        client.get("/requirements", params={"status": "waiting"})
    ) == ["Monthly report"]


def test_filters_combine(client, three_requirements):
    epic, *_ = three_requirements
    r = client.get("/requirements", params={"epic_id": epic.id, "priority": "high"})
    assert codes_and_titles(r) == ["User can log in"]


def test_archived_projects_are_hidden_unless_asked(client, session, three_requirements):
    epic, *_ = three_requirements
    session.get(Project, epic.project_id).archived = True
    session.commit()
    assert codes_and_titles(client.get("/requirements")) == ["Monthly report"]
    r = client.get("/requirements", params={"include_archived": True})
    assert len(codes_and_titles(r)) == 3


@pytest.mark.parametrize(
    "params", [{"priority": "urgent"}, {"status": "done"}, {"epic_id": "abc"}]
)
def test_invalid_filter_is_422(client, params):
    assert client.get("/requirements", params=params).status_code == 422


# ---------------------------------------------------------------- FR-08 detail


def test_detail_shows_linked_test_cases_and_their_status(client, session):
    created = new_req(client)
    link_test_case(session, created["id"], "TC-002")  # never ran
    link_test_case(session, created["id"], "TC-001", [StepOutcome.PASSED])
    body = client.get(f"/requirements/{created['id']}").json()
    assert [(t["code"], t["status"]) for t in body["test_cases"]] == [
        ("TC-001", "passed"),
        ("TC-002", "not_run"),
    ]
    assert body["status"] == "waiting"  # one test has not run yet


def test_detail_status_follows_the_latest_run(client, session):
    created = new_req(client)
    tc = link_test_case(session, created["id"], "TC-001", [StepOutcome.FAILED])
    url = f"/requirements/{created['id']}"
    assert client.get(url).json()["status"] == "failed"

    session.add(
        TestRun(
            test_case_id=tc.id,
            started_at=T0 + timedelta(hours=1),
            step_results=[StepResult(test_step_id=tc.steps[0].id, result="passed")],
        )
    )
    session.commit()
    body = client.get(url).json()
    assert body["test_cases"][0]["status"] == "passed"
    assert body["status"] == "verified"


def test_detail_of_unknown_requirement_is_404(client):
    assert client.get("/requirements/999").status_code == 404


def test_times_are_returned_in_utc(client):
    created = new_req(client)
    body = client.get(f"/requirements/{created['id']}").json()  # read back from the db
    assert body["created_at"].endswith("Z")
    assert body["updated_at"].endswith("Z")
