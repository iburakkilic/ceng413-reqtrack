"""Database model tests on SQLite: the traceability chain and the final-demo scenario."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.db import init_db
from app.models import (
    AcceptanceCriterion,
    Epic,
    Priority,
    Project,
    Requirement,
    Sprint,
    SprintState,
    StepResult,
    TestCase,
    TestRun,
    TestStep,
)
from app.status import CaseStatus, RequirementStatus, StepOutcome
from app.tracking import current_case_status, current_requirement_status

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def make_project(db):
    """Project -> epic -> requirement (2 criteria) -> test case (3 steps) -> sprint."""
    project = Project(name="E-commerce site")
    epic = Epic(project=project, title="User account", priority=Priority.HIGH.value)
    req = Requirement(
        project=project, epic=epic, code="REQ-001", title="User can log in"
    )
    req.acceptance_criteria = [
        AcceptanceCriterion(position=1, text="Correct password opens the home page"),
        AcceptanceCriterion(position=2, text="Wrong password shows an error"),
    ]
    tc = TestCase(
        project=project, code="TC-001", title="Successful login", requirements=[req]
    )
    tc.steps = [
        TestStep(
            position=1, action="Open the login page", expected_result="Form is shown"
        ),
        TestStep(
            position=2, action="Enter valid credentials", expected_result="Accepted"
        ),
        TestStep(position=3, action="Press Login", expected_result="Home page opens"),
    ]
    sprint = Sprint(project=project, name="Sprint 1", requirements=[req])
    db.add(project)
    db.commit()
    return project, req, tc, sprint


def record_run(db, tc, outcomes, started_at):
    # Build the results first: touching tc.steps after creating the run would flush too early.
    results = [
        StepResult(test_step_id=step.id, result=outcome.value)
        for step, outcome in zip(tc.steps, outcomes, strict=False)
    ]
    run = TestRun(test_case=tc, started_at=started_at, step_results=results)
    db.add(run)
    db.commit()
    return run


def test_all_tables_are_created(db):
    tables = set(inspect(db.get_bind()).get_table_names())
    assert {
        "projects",
        "epics",
        "requirements",
        "acceptance_criteria",
        "test_cases",
        "test_steps",
        "sprints",
        "test_runs",
        "step_results",
        "test_case_requirements",
        "sprint_requirements",
    } <= tables


def test_init_db_can_run_twice_without_losing_data(db):
    make_project(db)
    init_db(db.get_bind())
    assert db.scalar(select(Project.name)) == "E-commerce site"


def test_defaults(db):
    project, req, _, sprint = make_project(db)
    assert project.archived is False
    assert req.priority == Priority.MEDIUM
    assert sprint.state == SprintState.PLANNED
    assert req.created_at is not None


def test_traceability_chain(db):
    project, req, tc, sprint = make_project(db)
    assert req.epic.project is project
    assert [c.position for c in req.acceptance_criteria] == [1, 2]
    assert req.test_cases == [tc]
    assert tc.requirements == [req]
    assert sprint.requirements == [req]
    assert req.sprints == [sprint]


def test_steps_are_returned_in_position_order(db):
    _, _, tc, _ = make_project(db)
    tc.steps[0].position = 9
    db.commit()
    db.expire(tc)
    assert [s.action for s in tc.steps][-1] == "Open the login page"


def test_requirement_code_is_unique_per_project(db):
    project, req, _, _ = make_project(db)
    db.add(
        Requirement(project=project, epic=req.epic, code="REQ-001", title="Duplicate")
    )
    with pytest.raises(IntegrityError):
        db.commit()


def test_same_requirement_code_is_allowed_in_another_project(db):
    make_project(db)
    other = Project(name="Other")
    epic = Epic(project=other, title="E")
    db.add(Requirement(project=other, epic=epic, code="REQ-001", title="Fine"))
    db.commit()


def test_final_demo_scenario(db):
    """TermProject slide 9: run the test, fail one step, the status changes."""
    _, req, tc, _ = make_project(db)
    assert current_case_status(tc) == CaseStatus.NOT_RUN
    assert current_requirement_status(req) == RequirementStatus.WAITING

    P, F = StepOutcome.PASSED, StepOutcome.FAILED
    record_run(db, tc, [P, P, F], started_at=T0)
    assert current_case_status(tc) == CaseStatus.FAILED
    assert current_requirement_status(req) == RequirementStatus.FAILED

    # After a fix, a newer run passes every step; the latest run decides.
    record_run(db, tc, [P, P, P], started_at=T0 + timedelta(hours=1))
    db.expire(tc)
    assert current_case_status(tc) == CaseStatus.PASSED
    assert current_requirement_status(req) == RequirementStatus.VERIFIED


def test_deleting_a_project_deletes_its_children(db):
    project, _, tc, _ = make_project(db)
    record_run(db, tc, [StepOutcome.PASSED], started_at=T0)
    db.delete(project)
    db.commit()
    for model in (Epic, Requirement, TestCase, TestStep, Sprint, TestRun, StepResult):
        assert db.scalar(select(model)) is None, model.__name__
