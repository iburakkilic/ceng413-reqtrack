"""Sprint board API (FR-22 and FR-23)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
    Priority,
    Requirement,
    Sprint,
    SprintState,
    TestCase,
    TestRun,
)
from app.status import RequirementStatus
from app.tracking import current_requirement_status

router = APIRouter(prefix="/sprints", tags=["sprint board"])
Db = Annotated[Session, Depends(get_db)]


class BoardSprintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    goal: str
    start_date: date | None
    end_date: date | None
    state: SprintState


class BoardRequirementOut(BaseModel):
    id: int
    code: str
    title: str
    priority: Priority
    status: RequirementStatus


class BoardColumns(BaseModel):
    waiting: list[BoardRequirementOut]
    failed: list[BoardRequirementOut]
    verified: list[BoardRequirementOut]


class SprintBoardOut(BaseModel):
    sprint: BoardSprintOut
    columns: BoardColumns


BOARD_LOADING = (
    selectinload(Sprint.requirements)
    .selectinload(Requirement.test_cases)
    .selectinload(TestCase.steps),
    selectinload(Sprint.requirements)
    .selectinload(Requirement.test_cases)
    .selectinload(TestCase.runs)
    .selectinload(TestRun.step_results),
)


@router.get("/{sprint_id}/board", response_model=SprintBoardOut)
def get_sprint_board(sprint_id: int, db: Db, response: Response) -> SprintBoardOut:
    response.headers["Cache-Control"] = "no-store"
    sprint = db.scalar(
        select(Sprint).where(Sprint.id == sprint_id).options(*BOARD_LOADING)
    )
    if sprint is None:
        raise HTTPException(status_code=404, detail="sprint not found")

    requirements = sorted(sprint.requirements, key=lambda item: item.code)
    columns: dict[RequirementStatus, list[BoardRequirementOut]] = {
        status: [] for status in RequirementStatus
    }
    for requirement in requirements:
        status = current_requirement_status(requirement)
        columns[status].append(
            BoardRequirementOut(
                id=requirement.id,
                code=requirement.code,
                title=requirement.title,
                priority=Priority(requirement.priority),
                status=status,
            )
        )

    return SprintBoardOut(
        sprint=BoardSprintOut.model_validate(sprint),
        columns=BoardColumns(
            waiting=columns[RequirementStatus.WAITING],
            failed=columns[RequirementStatus.FAILED],
            verified=columns[RequirementStatus.VERIFIED],
        ),
    )
