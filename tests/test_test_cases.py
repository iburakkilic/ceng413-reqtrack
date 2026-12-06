"""API tests for the test cases block (FR-09 ... FR-13)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import main
from app.models import (
    Project,
    StepResult,
    TestCase,
    TestRun,
    TestStep,
)
from app.routers import test_cases as test_cases_router
from app.status import StepOutcome


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'tc.db').as_posix()}")
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def session(client):
    """A database session on the same database the app uses."""
    with client.app.state.session_factory() as s:
        yield s


def new_project(client, name="Shop"):
    r = client.post("/projects", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def new_tc(client, project_id, title="Login works", **fields):
    body = {"project_id": project_id, "title": title, **fields}
    r = client.post("/test-cases", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def archive(client, project_id):
    r = client.patch(f"/projects/{project_id}", json={"archived": True})
    assert r.status_code == 200, r.text


def new_req(client, project_id, title="R", epic_title="E"):
    """A requirement under a new epic of the project."""
    epic = client.post("/epics", json={"project_id": project_id, "title": epic_title})
    assert epic.status_code == 201, epic.text
    r = client.post(
        "/requirements",
        json={
            "title": title,
            "epic_id": epic.json()["id"],
            "acceptance_criteria": ["ok"],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def link(client, test_case_id, requirement_id):
    return client.put(f"/test-cases/{test_case_id}/requirements/{requirement_id}")


def add_run(session, test_case_id, outcome):
    """One step on the test case and a run with the given outcome for it."""
    tc = session.get(TestCase, test_case_id)
    step = TestStep(test_case=tc, position=1, action="Do it", expected_result="Done")
    session.add(step)
    session.flush()
    session.add(
        TestRun(
            test_case=tc,
            step_results=[StepResult(test_step_id=step.id, result=outcome.value)],
        )
    )
    session.commit()


# ---------------------------------------------------------------- FR-09 create


def test_create_test_case(client):
    project = new_project(client)
    body = new_tc(client, project["id"], "  Login works  ", preconditions="A user")
    assert body["code"] == "TC-001"
    assert body["title"] == "Login works"  # trimmed
    assert body["preconditions"] == "A user"
    assert body["project_id"] == project["id"]
    assert body["status"] == "not_run"
    assert body["step_count"] == 0
    assert body["steps"] == []
    assert body["requirements"] == []
    assert body["requirement_ids"] == []


def test_codes_are_numbered_per_project(client):
    a = new_project(client, "A")
    b = new_project(client, "B")
    assert new_tc(client, a["id"])["code"] == "TC-001"
    assert new_tc(client, a["id"])["code"] == "TC-002"
    assert new_tc(client, b["id"])["code"] == "TC-001"


def test_code_after_delete_is_not_reused(client):
    project = new_project(client)
    first = new_tc(client, project["id"])
    second = new_tc(client, project["id"])
    assert client.delete(f"/test-cases/{first['id']}").status_code == 204
    # Highest number in use is TC-002, so the next one is TC-003.
    assert second["code"] == "TC-002"
    assert new_tc(client, project["id"])["code"] == "TC-003"


def test_next_code_ignores_odd_codes(session):
    project = Project(name="P")
    session.add(TestCase(project=project, code="IMPORTED", title="x"))
    session.add(TestCase(project=project, code="TC-007", title="y"))
    session.commit()
    assert test_cases_router.next_code(session, project.id) == "TC-008"


@pytest.mark.parametrize(
    "body",
    [
        {"title": "No project"},
        {"project_id": 1},
        {"project_id": 1, "title": "   "},
        {"project_id": 1, "title": "x" * 201},
        {"project_id": 1, "title": "ok", "preconditions": "x" * 5001},
    ],
)
def test_create_validation_422(client, body):
    new_project(client)
    assert client.post("/test-cases", json=body).status_code == 422


def test_create_unknown_project_404(client):
    r = client.post("/test-cases", json={"project_id": 999, "title": "x"})
    assert r.status_code == 404
    assert r.json()["detail"] == "project not found"


def test_create_in_archived_project_409(client):
    project = new_project(client)
    archive(client, project["id"])
    r = client.post("/test-cases", json={"project_id": project["id"], "title": "x"})
    assert r.status_code == 409


def test_create_retries_when_code_is_taken(client, monkeypatch):
    """A parallel request took the code: the unique constraint fails, retry."""
    project = new_project(client)
    new_tc(client, project["id"])  # TC-001 exists
    calls = []

    def stale_then_fresh(db, project_id):
        calls.append(1)
        return "TC-001" if len(calls) == 1 else "TC-002"

    monkeypatch.setattr(test_cases_router, "next_code", stale_then_fresh)
    body = new_tc(client, project["id"])
    assert body["code"] == "TC-002"
    assert len(calls) == 2


def test_create_gives_up_after_attempts(client, monkeypatch):
    project = new_project(client)
    new_tc(client, project["id"])
    monkeypatch.setattr(test_cases_router, "next_code", lambda db, pid: "TC-001")
    with pytest.raises(IntegrityError):
        client.post("/test-cases", json={"project_id": project["id"], "title": "x"})


# ---------------------------------------------------------------- FR-09 read


def test_get_detail(client, session):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_run(session, tc["id"], StepOutcome.PASSED)
    body = client.get(f"/test-cases/{tc['id']}").json()
    assert body["status"] == "passed"
    assert body["step_count"] == 1
    assert body["steps"][0]["action"] == "Do it"
    assert body["steps"][0]["position"] == 1


def test_get_unknown_404(client):
    assert client.get("/test-cases/999").status_code == 404


def test_detail_lists_linked_requirements(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200

    body = client.get(f"/test-cases/{tc['id']}").json()
    assert body["requirement_ids"] == [req["id"]]
    assert body["requirements"] == [{"id": req["id"], "code": "REQ-001", "title": "R"}]
    listed = client.get("/test-cases", params={"requirement_id": req["id"]}).json()
    assert [t["id"] for t in listed] == [tc["id"]]
    assert client.get("/test-cases", params={"requirement_id": 999}).json() == []


def test_list_filters(client, session):
    a = new_project(client, "A")
    b = new_project(client, "B")
    login = new_tc(client, a["id"], "Login works", preconditions="user exists")
    pay = new_tc(client, a["id"], "Pay 100%")
    other = new_tc(client, b["id"], "Other")
    add_run(session, pay["id"], StepOutcome.FAILED)

    def ids(**params):
        r = client.get("/test-cases", params=params)
        assert r.status_code == 200
        return [t["id"] for t in r.json()]

    assert ids() == [login["id"], pay["id"], other["id"]]
    assert ids(project_id=a["id"]) == [login["id"], pay["id"]]
    assert ids(status="failed") == [pay["id"]]
    assert ids(status="not_run") == [login["id"], other["id"]]
    assert ids(q="LOGIN") == [login["id"]]  # case-insensitive
    assert ids(q="exists") == [login["id"]]  # preconditions
    assert ids(q="TC-002") == [pay["id"]]  # code
    assert ids(q="%") == [pay["id"]]  # % is a plain character, not a wildcard
    assert ids(q="   ") == [login["id"], pay["id"], other["id"]]


def test_list_hides_archived_projects(client):
    a = new_project(client, "A")
    tc = new_tc(client, a["id"])
    archive(client, a["id"])
    assert client.get("/test-cases").json() == []
    listed = client.get("/test-cases", params={"include_archived": True}).json()
    assert [t["id"] for t in listed] == [tc["id"]]


def test_list_bad_status_422(client):
    assert client.get("/test-cases", params={"status": "nope"}).status_code == 422


# ---------------------------------------------------------------- FR-09 edit / delete


def test_patch_changes_only_sent_fields(client):
    project = new_project(client)
    tc = new_tc(client, project["id"], "Old", preconditions="keep")
    r = client.patch(f"/test-cases/{tc['id']}", json={"title": " New "})
    assert r.status_code == 200
    assert r.json()["title"] == "New"
    assert r.json()["preconditions"] == "keep"
    assert r.json()["code"] == tc["code"]

    r = client.patch(f"/test-cases/{tc['id']}", json={"preconditions": ""})
    assert r.json()["preconditions"] == ""
    assert r.json()["title"] == "New"


def test_patch_validation_and_404(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    assert (
        client.patch(f"/test-cases/{tc['id']}", json={"title": " "}).status_code == 422
    )
    assert client.patch("/test-cases/999", json={"title": "x"}).status_code == 404


def test_patch_and_delete_in_archived_project_409(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    archive(client, project["id"])
    assert (
        client.patch(f"/test-cases/{tc['id']}", json={"title": "x"}).status_code == 409
    )
    assert client.delete(f"/test-cases/{tc['id']}").status_code == 409


def test_delete_removes_steps_and_links_but_not_requirements(client, session):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200
    add_step(client, tc["id"])

    assert client.delete(f"/test-cases/{tc['id']}").status_code == 204
    assert client.get(f"/test-cases/{tc['id']}").status_code == 404
    assert session.query(TestStep).count() == 0
    # The requirement stays, without the test case.
    detail = client.get(f"/requirements/{req['id']}").json()
    assert detail["test_cases"] == []
    assert detail["status"] == "waiting"


def test_delete_with_a_recorded_run_409_and_keeps_everything(client, session):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200
    add_run(session, tc["id"], StepOutcome.FAILED)

    r = client.delete(f"/test-cases/{tc['id']}")
    assert r.status_code == 409
    assert r.json()["detail"] == "test case has runs; its history must be kept"
    # Nothing was deleted.
    session.expire_all()
    assert session.query(TestStep).count() == 1
    assert session.query(TestRun).count() == 1
    assert session.query(StepResult).count() == 1
    detail = client.get(f"/requirements/{req['id']}").json()
    assert [t["id"] for t in detail["test_cases"]] == [tc["id"]]
    assert detail["status"] == "failed"


def test_delete_with_a_started_run_without_results_409(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_step(client, tc["id"])
    run = client.post("/runs", json={"test_case_id": tc["id"], "executed_by": "QA"})
    assert run.status_code == 201, run.text

    assert client.delete(f"/test-cases/{tc['id']}").status_code == 409
    assert client.get(f"/runs/{run.json()['id']}").status_code == 200


def test_delete_unknown_404(client):
    assert client.delete("/test-cases/999").status_code == 404


# ---------------------------------------------------------------- FR-10 link / unlink


def test_link_and_unlink(client):
    project = new_project(client)
    r1 = new_req(client, project["id"], "R1", "E1")
    r2 = new_req(client, project["id"], "R2", "E2")
    tc = new_tc(client, project["id"])

    assert link(client, tc["id"], r2["id"]).status_code == 200
    body = link(client, tc["id"], r1["id"]).json()
    assert body["requirement_ids"] == sorted([r1["id"], r2["id"]])
    assert [r["code"] for r in body["requirements"]] == ["REQ-001", "REQ-002"]

    # The requirement detail (FR-08) shows the link from the other side.
    detail = client.get(f"/requirements/{r1['id']}").json()
    assert [t["code"] for t in detail["test_cases"]] == [tc["code"]]

    r = client.delete(f"/test-cases/{tc['id']}/requirements/{r1['id']}")
    assert r.status_code == 200
    assert r.json()["requirement_ids"] == [r2["id"]]
    # Only the link went away, the requirement is still there.
    assert client.get(f"/requirements/{r1['id']}").json()["test_cases"] == []


def test_link_is_idempotent(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200
    again = link(client, tc["id"], req["id"])
    assert again.status_code == 200
    assert again.json()["requirement_ids"] == [req["id"]]


def test_unlink_not_linked_is_idempotent(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    r = client.delete(f"/test-cases/{tc['id']}/requirements/{req['id']}")
    assert r.status_code == 200
    assert r.json()["requirement_ids"] == []


def test_link_unknown_ids_404(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, 999, req["id"]).status_code == 404
    r = link(client, tc["id"], 999)
    assert r.status_code == 404
    assert r.json()["detail"] == "requirement not found"
    r = client.delete(f"/test-cases/{tc['id']}/requirements/999")
    assert r.status_code == 404
    assert client.delete(f"/test-cases/999/requirements/{req['id']}").status_code == 404


def test_link_requirement_of_other_project_409(client):
    a = new_project(client, "A")
    b = new_project(client, "B")
    other_req = new_req(client, b["id"])
    tc = new_tc(client, a["id"])
    r = link(client, tc["id"], other_req["id"])
    assert r.status_code == 409
    assert r.json()["detail"] == "requirement belongs to another project"


def test_link_and_unlink_with_archived_epic_409(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200
    other = new_req(client, project["id"], "R2", "E2")
    for epic_id in (req["epic_id"], other["epic_id"]):
        r = client.patch(f"/epics/{epic_id}", json={"archived": True})
        assert r.status_code == 200, r.text

    assert link(client, tc["id"], other["id"]).status_code == 409
    r = client.delete(f"/test-cases/{tc['id']}/requirements/{req['id']}")
    assert r.status_code == 409
    assert r.json()["detail"] == "requirement's epic is archived (read-only)"


def test_link_and_unlink_in_archived_project_409(client):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 200
    archive(client, project["id"])
    assert link(client, tc["id"], req["id"]).status_code == 409
    r = client.delete(f"/test-cases/{tc['id']}/requirements/{req['id']}")
    assert r.status_code == 409


def test_create_with_requirement_ids(client):
    project = new_project(client)
    r1 = new_req(client, project["id"], "R1", "E1")
    r2 = new_req(client, project["id"], "R2", "E2")
    body = new_tc(client, project["id"], requirement_ids=[r2["id"], r1["id"], r2["id"]])
    assert body["requirement_ids"] == sorted([r1["id"], r2["id"]])  # no duplicates


def test_create_with_bad_requirement_ids(client):
    a = new_project(client, "A")
    b = new_project(client, "B")
    other_req = new_req(client, b["id"])

    def create(ids):
        return client.post(
            "/test-cases",
            json={"project_id": a["id"], "title": "x", "requirement_ids": ids},
        )

    assert create([999]).status_code == 404
    assert create([other_req["id"]]).status_code == 409
    assert create(list(range(1, 52))).status_code == 422  # at most 50
    # Nothing was created by the failed requests.
    assert client.get("/test-cases", params={"project_id": a["id"]}).json() == []


def test_requirement_status_follows_linked_tests(client, session):
    """FR-10 + status rules: linking a failed test makes the requirement failed."""
    project = new_project(client)
    req = new_req(client, project["id"])
    passed = new_tc(client, project["id"], "Passes")
    failed = new_tc(client, project["id"], "Fails")
    add_run(session, passed["id"], StepOutcome.PASSED)
    add_run(session, failed["id"], StepOutcome.FAILED)

    def req_status():
        return client.get(f"/requirements/{req['id']}").json()["status"]

    assert req_status() == "waiting"  # no tests linked
    link(client, passed["id"], req["id"])
    assert req_status() == "verified"
    link(client, failed["id"], req["id"])
    assert req_status() == "failed"
    client.delete(f"/test-cases/{failed['id']}/requirements/{req['id']}")
    assert req_status() == "verified"


# ---------------------------------------------------------------- FR-11 steps


def add_step(client, test_case_id, action="Open the page", expected="Page opens"):
    r = client.post(
        f"/test-cases/{test_case_id}/steps",
        json={"action": action, "expected_result": expected},
    )
    assert r.status_code == 201, r.text
    return r.json()


def record_run(session, test_case_id, outcomes):
    """A run with the given {step_id: outcome} results."""
    session.add(
        TestRun(
            test_case_id=test_case_id,
            step_results=[
                StepResult(test_step_id=step_id, result=outcome.value)
                for step_id, outcome in outcomes.items()
            ],
        )
    )
    session.commit()


def test_add_steps_in_order(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_step(client, tc["id"], "Open login page", "Form is shown")
    body = add_step(client, tc["id"], "  Enter valid password  ", "")
    assert body["step_count"] == 2
    assert [(s["position"], s["action"]) for s in body["steps"]] == [
        (1, "Open login page"),
        (2, "Enter valid password"),  # trimmed
    ]
    assert body["steps"][0]["expected_result"] == "Form is shown"
    assert body["steps"][1]["expected_result"] == ""


def test_add_step_expected_result_is_optional(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    r = client.post(f"/test-cases/{tc['id']}/steps", json={"action": "Click"})
    assert r.status_code == 201
    assert r.json()["steps"][0]["expected_result"] == ""


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"action": "   "},
        {"action": "x" * 5001},
        {"action": "ok", "expected_result": "x" * 5001},
    ],
)
def test_add_step_validation_422(client, body):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    assert client.post(f"/test-cases/{tc['id']}/steps", json=body).status_code == 422


def test_add_step_unknown_test_case_404(client):
    r = client.post("/test-cases/999/steps", json={"action": "x"})
    assert r.status_code == 404


def test_update_step_changes_only_sent_fields(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    step = add_step(client, tc["id"], "Old action", "Old result")["steps"][0]
    url = f"/test-cases/{tc['id']}/steps/{step['id']}"

    r = client.patch(url, json={"action": " New action "})
    assert r.status_code == 200
    assert r.json()["steps"][0] == {
        "id": step["id"],
        "position": 1,
        "action": "New action",
        "expected_result": "Old result",
    }
    r = client.patch(url, json={"expected_result": ""})
    assert r.json()["steps"][0]["expected_result"] == ""
    assert r.json()["steps"][0]["action"] == "New action"
    assert client.patch(url, json={"action": "  "}).status_code == 422


def test_step_of_another_test_case_is_404(client):
    project = new_project(client)
    first = new_tc(client, project["id"])
    second = new_tc(client, project["id"])
    step = add_step(client, first["id"])["steps"][0]
    wrong = f"/test-cases/{second['id']}/steps/{step['id']}"
    assert client.patch(wrong, json={"action": "x"}).status_code == 404
    assert client.delete(wrong).status_code == 404
    assert client.delete(f"/test-cases/{first['id']}/steps/999").status_code == 404
    assert (
        client.patch("/test-cases/999/steps/1", json={"action": "x"}).status_code == 404
    )
    # The step is still there.
    assert client.get(f"/test-cases/{first['id']}").json()["step_count"] == 1


def test_delete_step_numbers_the_rest_again(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    for action in ("One", "Two", "Three"):
        add_step(client, tc["id"], action)
    steps = client.get(f"/test-cases/{tc['id']}").json()["steps"]

    r = client.delete(f"/test-cases/{tc['id']}/steps/{steps[0]['id']}")
    assert r.status_code == 200
    assert [(s["position"], s["action"]) for s in r.json()["steps"]] == [
        (1, "Two"),
        (2, "Three"),
    ]
    # A new step goes after the last one, with no gap.
    body = add_step(client, tc["id"], "Four")
    assert [s["position"] for s in body["steps"]] == [1, 2, 3]


def test_new_step_after_a_passed_run_makes_it_in_progress(client, session):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    step = add_step(client, tc["id"])["steps"][0]
    record_run(session, tc["id"], {step["id"]: StepOutcome.PASSED})
    assert client.get(f"/test-cases/{tc['id']}").json()["status"] == "passed"

    body = add_step(client, tc["id"], "New check")
    assert body["status"] == "in_progress"  # the new step has no result yet


def test_delete_step_with_results_409_and_keeps_them(client, session):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_step(client, tc["id"], "Works")
    steps = add_step(client, tc["id"], "Breaks")["steps"]
    record_run(
        session,
        tc["id"],
        {steps[0]["id"]: StepOutcome.PASSED, steps[1]["id"]: StepOutcome.FAILED},
    )
    assert client.get(f"/test-cases/{tc['id']}").json()["status"] == "failed"

    r = client.delete(f"/test-cases/{tc['id']}/steps/{steps[1]['id']}")
    assert r.status_code == 409
    assert r.json()["detail"] == "step has recorded results; they must be kept"
    # The step and both results are still there, so the failed run stays failed.
    body = client.get(f"/test-cases/{tc['id']}").json()
    assert [s["id"] for s in body["steps"]] == [s["id"] for s in steps]
    assert body["status"] == "failed"
    session.expire_all()
    assert session.query(StepResult).count() == 2


def test_delete_step_with_a_result_only_in_an_older_run_409(client, session):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_step(client, tc["id"], "One")
    one, two = (s["id"] for s in add_step(client, tc["id"], "Two")["steps"])
    record_run(session, tc["id"], {one: StepOutcome.PASSED, two: StepOutcome.FAILED})
    record_run(session, tc["id"], {one: StepOutcome.PASSED})  # latest run: not "two"

    assert client.delete(f"/test-cases/{tc['id']}/steps/{two}").status_code == 409


def test_delete_step_without_results_after_a_run(client, session):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    tested = add_step(client, tc["id"], "Tested")["steps"][0]
    record_run(session, tc["id"], {tested["id"]: StepOutcome.PASSED})
    added = add_step(client, tc["id"], "Added by mistake")["steps"][1]

    r = client.delete(f"/test-cases/{tc['id']}/steps/{added['id']}")
    assert r.status_code == 200
    assert [s["id"] for s in r.json()["steps"]] == [tested["id"]]
    assert r.json()["status"] == "passed"
    assert session.query(StepResult).count() == 1


def test_steps_in_archived_project_409(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    step = add_step(client, tc["id"])["steps"][0]
    archive(client, project["id"])
    url = f"/test-cases/{tc['id']}/steps"
    assert client.post(url, json={"action": "x"}).status_code == 409
    assert client.patch(f"{url}/{step['id']}", json={"action": "x"}).status_code == 409
    assert client.delete(f"{url}/{step['id']}").status_code == 409


# ---------------------------------------------------------------- FR-12 reorder


def three_steps(client, project_id):
    tc = new_tc(client, project_id)
    for action in ("One", "Two", "Three"):
        add_step(client, tc["id"], action)
    steps = client.get(f"/test-cases/{tc['id']}").json()["steps"]
    return tc, [s["id"] for s in steps]


def test_reorder_steps(client):
    project = new_project(client)
    tc, (one, two, three) = three_steps(client, project["id"])

    r = client.put(
        f"/test-cases/{tc['id']}/steps/order", json={"step_ids": [three, one, two]}
    )
    assert r.status_code == 200
    assert [(s["position"], s["action"]) for s in r.json()["steps"]] == [
        (1, "Three"),
        (2, "One"),
        (3, "Two"),
    ]
    # Stored, not only in the answer.
    again = client.get(f"/test-cases/{tc['id']}").json()["steps"]
    assert [s["id"] for s in again] == [three, one, two]
    # A new step still goes to the end.
    body = add_step(client, tc["id"], "Four")
    assert [s["action"] for s in body["steps"]] == ["Three", "One", "Two", "Four"]


@pytest.mark.parametrize(
    "make_ids",
    [
        lambda a, b, c: [a, b],  # a step is missing
        lambda a, b, c: [a, b, c, c],  # a step twice
        lambda a, b, c: [a, a, b],  # duplicate instead of one step
        lambda a, b, c: [a, b, 999],  # unknown step
        lambda a, b, c: [],  # empty
    ],
)
def test_reorder_needs_every_step_once_422(client, make_ids):
    project = new_project(client)
    tc, ids = three_steps(client, project["id"])
    r = client.put(
        f"/test-cases/{tc['id']}/steps/order", json={"step_ids": make_ids(*ids)}
    )
    assert r.status_code == 422
    # Nothing changed.
    steps = client.get(f"/test-cases/{tc['id']}").json()["steps"]
    assert [s["id"] for s in steps] == ids


def test_reorder_with_a_step_of_another_test_case_422(client):
    project = new_project(client)
    tc, (one, two, _three) = three_steps(client, project["id"])
    _, other_ids = three_steps(client, project["id"])
    r = client.put(
        f"/test-cases/{tc['id']}/steps/order",
        json={"step_ids": [one, two, other_ids[0]]},
    )
    assert r.status_code == 422


def test_reorder_keeps_results_with_their_steps(client, session):
    project = new_project(client)
    tc, (one, two, three) = three_steps(client, project["id"])
    record_run(
        session,
        tc["id"],
        {
            one: StepOutcome.PASSED,
            two: StepOutcome.FAILED,
            three: StepOutcome.PASSED,
        },
    )
    body = client.put(
        f"/test-cases/{tc['id']}/steps/order", json={"step_ids": [two, three, one]}
    ).json()
    assert body["status"] == "failed"  # results follow the step, not the position
    run = session.query(TestRun).one()
    session.refresh(run)
    assert run.results_by_step()[two] == StepOutcome.FAILED


def test_reorder_unknown_test_case_404_and_archived_409(client):
    assert (
        client.put("/test-cases/999/steps/order", json={"step_ids": []}).status_code
        == 404
    )
    project = new_project(client)
    tc, ids = three_steps(client, project["id"])
    archive(client, project["id"])
    r = client.put(f"/test-cases/{tc['id']}/steps/order", json={"step_ids": ids})
    assert r.status_code == 409


def test_reorder_test_case_without_steps(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    r = client.put(f"/test-cases/{tc['id']}/steps/order", json={"step_ids": []})
    assert r.status_code == 200
    assert r.json()["steps"] == []


# ---------------------------------------------------------------- FR-13 copy


def test_copy_with_steps_and_links(client, session):
    project = new_project(client)
    req = new_req(client, project["id"])
    tc = new_tc(
        client,
        project["id"],
        "Login works",
        preconditions="A user exists",
        requirement_ids=[req["id"]],
    )
    one = add_step(client, tc["id"], "Open", "Form")["steps"][0]["id"]
    two = add_step(client, tc["id"], "Submit", "Welcome")["steps"][1]["id"]
    client.put(f"/test-cases/{tc['id']}/steps/order", json={"step_ids": [two, one]})
    record_run(session, tc["id"], {one: StepOutcome.FAILED, two: StepOutcome.FAILED})

    r = client.post(f"/test-cases/{tc['id']}/copy")
    assert r.status_code == 201
    copy = r.json()
    assert copy["id"] != tc["id"]
    assert copy["code"] == "TC-002"
    assert copy["title"] == "Login works (copy)"
    assert copy["preconditions"] == "A user exists"
    assert copy["project_id"] == project["id"]
    assert copy["requirement_ids"] == [req["id"]]
    assert copy["status"] == "not_run"  # runs are not copied
    # New steps (new ids) in the same order as the original.
    assert [
        (s["position"], s["action"], s["expected_result"]) for s in copy["steps"]
    ] == [
        (1, "Submit", "Welcome"),
        (2, "Open", "Form"),
    ]
    assert {s["id"] for s in copy["steps"]}.isdisjoint({one, two})

    # The original is unchanged and still failed.
    original = client.get(f"/test-cases/{tc['id']}").json()
    assert original["status"] == "failed"
    assert original["step_count"] == 2
    # The requirement now lists both test cases.
    linked = client.get(f"/requirements/{req['id']}").json()["test_cases"]
    assert [t["code"] for t in linked] == ["TC-001", "TC-002"]


def test_copy_steps_are_independent(client):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    add_step(client, tc["id"], "Original step")
    copy = client.post(f"/test-cases/{tc['id']}/copy").json()
    step_id = copy["steps"][0]["id"]
    client.patch(
        f"/test-cases/{copy['id']}/steps/{step_id}", json={"action": "Changed"}
    )
    original = client.get(f"/test-cases/{tc['id']}").json()
    assert original["steps"][0]["action"] == "Original step"


def test_copy_with_a_new_title(client):
    project = new_project(client)
    tc = new_tc(client, project["id"], "Login")
    r = client.post(f"/test-cases/{tc['id']}/copy", json={"title": " Login on mobile "})
    assert r.status_code == 201
    assert r.json()["title"] == "Login on mobile"
    bad = client.post(f"/test-cases/{tc['id']}/copy", json={"title": "  "})
    assert bad.status_code == 422


def test_copy_of_a_long_title_stays_within_200(client):
    project = new_project(client)
    tc = new_tc(client, project["id"], "x" * 200)
    copy = client.post(f"/test-cases/{tc['id']}/copy").json()
    assert len(copy["title"]) == 200
    assert copy["title"].endswith(" (copy)")


def test_copy_skips_requirements_of_archived_epics(client):
    project = new_project(client)
    kept = new_req(client, project["id"], "Kept", "E1")
    archived = new_req(client, project["id"], "Archived", "E2")
    tc = new_tc(client, project["id"], requirement_ids=[kept["id"], archived["id"]])
    client.patch(f"/epics/{archived['epic_id']}", json={"archived": True})
    copy = client.post(f"/test-cases/{tc['id']}/copy").json()
    assert copy["requirement_ids"] == [kept["id"]]


def test_copy_unknown_404_and_archived_project_409(client):
    assert client.post("/test-cases/999/copy").status_code == 404
    project = new_project(client)
    tc = new_tc(client, project["id"])
    archive(client, project["id"])
    assert client.post(f"/test-cases/{tc['id']}/copy").status_code == 409


def test_copy_retries_when_code_is_taken(client, monkeypatch):
    project = new_project(client)
    tc = new_tc(client, project["id"])  # TC-001
    calls = []

    def stale_then_fresh(db, project_id):
        calls.append(1)
        return "TC-001" if len(calls) == 1 else "TC-002"

    monkeypatch.setattr(test_cases_router, "next_code", stale_then_fresh)
    copy = client.post(f"/test-cases/{tc['id']}/copy").json()
    assert copy["code"] == "TC-002"
    assert len(calls) == 2


def test_copy_gives_up_after_attempts(client, monkeypatch):
    project = new_project(client)
    tc = new_tc(client, project["id"])
    monkeypatch.setattr(test_cases_router, "next_code", lambda db, pid: "TC-001")
    with pytest.raises(IntegrityError):
        client.post(f"/test-cases/{tc['id']}/copy")
