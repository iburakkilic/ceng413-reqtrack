"""Test execution API (FR-18 and FR-19)."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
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
    steps = [step.id for step in run.test_case.steps]
    return RunHistoryOut(
        id=run.id,
        test_case_code=run.test_case.code,
        test_case_title=run.test_case.title,
        sprint_id=run.sprint_id,
        executed_by=run.executed_by,
        started_at=as_utc(run.started_at),
        finished_at=as_utc(run.finished_at),
        status=case_status(steps, run.results_by_step()),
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


@router.get("", response_model=list[RunHistoryOut])
def list_runs(
    db: Db,
    test_case_id: int | None = None,
    requirement_id: int | None = None,
) -> list[RunHistoryOut]:
    if test_case_id is not None and db.get(TestCase, test_case_id) is None:
        raise HTTPException(status_code=404, detail="test case not found")
    if requirement_id is not None and db.get(Requirement, requirement_id) is None:
        raise HTTPException(status_code=404, detail="requirement not found")

    query = (
        select(TestRun)
        .options(
            selectinload(TestRun.test_case).selectinload(TestCase.steps),
            selectinload(TestRun.step_results),
        )
        .order_by(TestRun.started_at.desc(), TestRun.id.desc())
    )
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
    return [to_history_out(run) for run in db.scalars(query)]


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
