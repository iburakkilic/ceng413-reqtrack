"""Test execution API (FR-18, FR-19) and the run history (FR-24)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
    Project,
    Requirement,
    Sprint,
    SprintState,
    StepResult,
    TestCase,
    TestRun,
    test_case_requirements,
)
from app.status import CaseStatus, StepOutcome, case_status

router = APIRouter(prefix="/runs", tags=["runs"])
Db = Annotated[Session, Depends(get_db)]


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


ExecutedBy = Annotated[
    str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)
]


class RunCreate(BaseModel):
    test_case_id: int
    executed_by: ExecutedBy
    sprint_id: int | None = None


class ResultUpdate(BaseModel):
    result: StepOutcome
    actual_result: str = Field(default="", max_length=5000)
    note: str = Field(default="", max_length=5000)


class RunStepOut(BaseModel):
    id: int
    position: int
    action: str
    expected_result: str
    result: StepOutcome | None
    actual_result: str | None
    note: str | None


class RunOut(BaseModel):
    id: int
    test_case_id: int
    sprint_id: int | None
    executed_by: str
    started_at: datetime
    finished_at: datetime | None
    status: CaseStatus
    steps: list[RunStepOut]


class RunHistoryOut(BaseModel):
    id: int
    test_case_code: str
    test_case_title: str
    sprint_id: int | None
    executed_by: str
    started_at: datetime
    finished_at: datetime | None
    status: CaseStatus


def as_utc(value: datetime | None) -> datetime | None:
    """SQLite returns UTC timestamps without tzinfo."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def load_run(db: Session, run_id: int) -> TestRun:
    run = db.scalar(
        select(TestRun)
        .where(TestRun.id == run_id)
        .options(
            selectinload(TestRun.test_case).selectinload(TestCase.steps),
            selectinload(TestRun.test_case).selectinload(TestCase.project),
            selectinload(TestRun.step_results),
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


def to_out(run: TestRun) -> RunOut:
    results = {result.test_step_id: result for result in run.step_results}
    steps = sorted(run.test_case.steps, key=lambda step: (step.position, step.id))
    return RunOut(
        id=run.id,
        test_case_id=run.test_case_id,
        sprint_id=run.sprint_id,
        executed_by=run.executed_by,
        started_at=as_utc(run.started_at),
        finished_at=as_utc(run.finished_at),
        status=case_status([step.id for step in steps], run.results_by_step()),
        steps=[
            RunStepOut(
                id=step.id,
                position=step.position,
                action=step.action,
                expected_result=step.expected_result,
                result=(result.result if result else None),
                actual_result=(result.actual_result if result else None),
                note=(result.note if result else None),
            )
            for step in steps
            for result in [results.get(step.id)]
        ],
    )


def to_history_out(run: TestRun) -> RunHistoryOut:
    return RunHistoryOut(
        id=run.id,
        test_case_code=run.test_case.code,
        test_case_title=run.test_case.title,
        sprint_id=run.sprint_id,
        executed_by=run.executed_by,
        started_at=as_utc(run.started_at),
        finished_at=as_utc(run.finished_at),
        status=run_status(run),
    )


@router.post("", response_model=RunOut, status_code=201)
def start_run(body: RunCreate, db: Db) -> RunOut:
    test_case = db.scalar(
        select(TestCase)
        .where(TestCase.id == body.test_case_id)
        .options(selectinload(TestCase.steps), selectinload(TestCase.project))
    )
    if test_case is None:
        raise HTTPException(status_code=404, detail="test case not found")
    if test_case.project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")
    if not test_case.steps:
        raise HTTPException(status_code=409, detail="test case has no steps")

    sprint = None
    if body.sprint_id is not None:
        sprint = db.get(Sprint, body.sprint_id)
        if sprint is None:
            raise HTTPException(status_code=404, detail="sprint not found")
        if sprint.project_id != test_case.project_id:
            raise HTTPException(
                status_code=409, detail="sprint belongs to another project"
            )
        if sprint.state == SprintState.CLOSED:
            raise HTTPException(status_code=409, detail="sprint is closed")

    run = TestRun(
        test_case_id=test_case.id,
        sprint_id=sprint.id if sprint else None,
        executed_by=body.executed_by,
    )
    db.add(run)
    db.commit()
    return to_out(load_run(db, run.id))


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: int, db: Db) -> RunOut:
    return to_out(load_run(db, run_id))


def find_runs(
    db: Session,
    *,
    project_id: int | None = None,
    sprint_id: int | None = None,
    test_case_id: int | None = None,
    requirement_id: int | None = None,
    status: CaseStatus | None = None,
    q: str | None = None,
) -> list[TestRun]:
    """FR-24: the search behind both the JSON history and the Test runs page.

    Newest first. q matches the executor, the test case code or its title.
    """
    query = (
        select(TestRun)
        .join(TestRun.test_case)
        .options(
            selectinload(TestRun.test_case).selectinload(TestCase.steps),
            selectinload(TestRun.test_case).selectinload(TestCase.requirements),
            selectinload(TestRun.step_results),
        )
        .order_by(TestRun.started_at.desc(), TestRun.id.desc())
    )
    if project_id is not None:
        query = query.where(TestCase.project_id == project_id)
    if sprint_id is not None:
        query = query.where(TestRun.sprint_id == sprint_id)
    if test_case_id is not None:
        query = query.where(TestRun.test_case_id == test_case_id)
    if requirement_id is not None:
        query = query.where(
            TestRun.test_case_id.in_(
                select(test_case_requirements.c.test_case_id).where(
                    test_case_requirements.c.requirement_id == requirement_id
                )
            )
        )
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        )
        pattern = f"%{escaped}%"
        query = query.where(
            or_(
                TestRun.executed_by.ilike(pattern, escape="\\"),
                TestCase.code.ilike(pattern, escape="\\"),
                TestCase.title.ilike(pattern, escape="\\"),
            )
        )
    runs = list(db.scalars(query))
    # A run's status is derived from its step results, so it is filtered afterwards.
    if status is not None:
        runs = [run for run in runs if run_status(run) == status]
    return runs


def run_status(run: TestRun) -> CaseStatus:
    return case_status([step.id for step in run.test_case.steps], run.results_by_step())


@router.get("", response_model=list[RunHistoryOut])
def list_runs(
    db: Db,
    project_id: int | None = None,
    sprint_id: int | None = None,
    test_case_id: int | None = None,
    requirement_id: int | None = None,
    status: CaseStatus | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> list[RunHistoryOut]:
    for model, value, name in (
        (Project, project_id, "project"),
        (Sprint, sprint_id, "sprint"),
        (TestCase, test_case_id, "test case"),
        (Requirement, requirement_id, "requirement"),
    ):
        if value is not None and db.get(model, value) is None:
            raise HTTPException(status_code=404, detail=f"{name} not found")
    runs = find_runs(
        db,
        project_id=project_id,
        sprint_id=sprint_id,
        test_case_id=test_case_id,
        requirement_id=requirement_id,
        status=status,
        q=q,
    )
    return [to_history_out(run) for run in runs]


@router.put("/{run_id}/results/{step_id}", response_model=RunOut)
def record_result(run_id: int, step_id: int, body: ResultUpdate, db: Db) -> RunOut:
    run = load_run(db, run_id)
    step = next((item for item in run.test_case.steps if item.id == step_id), None)
    if step is None:
        raise HTTPException(status_code=404, detail="step not found")
    if run.test_case.project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")

    if run.sprint_id is not None:
        sprint = db.get(Sprint, run.sprint_id)
        if sprint is not None and sprint.state == SprintState.CLOSED:
            raise HTTPException(status_code=409, detail="sprint is closed")

    result = next(
        (item for item in run.step_results if item.test_step_id == step_id), None
    )
    if result is None:
        result = StepResult(test_run_id=run.id, test_step_id=step_id)
        run.step_results.append(result)
    result.result = body.result.value
    result.actual_result = body.actual_result
    result.note = body.note

    completed_ids = {item.test_step_id for item in run.step_results}
    all_step_ids = {item.id for item in run.test_case.steps}
    if all_step_ids <= completed_ids and run.finished_at is None:
        run.finished_at = datetime.now(UTC)
    db.commit()
    return to_out(load_run(db, run.id))
