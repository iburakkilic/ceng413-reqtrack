"""Sprint planning API."""

from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Project, Requirement, Sprint, SprintState
from app.status import RequirementStatus, count_by_status
from app.tracking import current_requirement_status

router = APIRouter(prefix="/sprints", tags=["sprints"])
Db = Annotated[Session, Depends(get_db)]


class SprintCreate(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=200)
    goal: str
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class SprintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    goal: str
    start_date: date | None
    end_date: date | None
    state: SprintState


@router.post("", response_model=SprintOut, status_code=201)
def create_sprint(body: SprintCreate, db: Db) -> SprintOut:
    project = db.get(Project, body.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if project.archived:
        raise HTTPException(status_code=409, detail="archived project is read-only")

    sprint = Sprint(**body.model_dump(), state=SprintState.PLANNED.value)
    db.add(sprint)
    db.commit()
    db.refresh(sprint)
    return SprintOut.model_validate(sprint)


class SprintStateUpdate(BaseModel):
    state: SprintState


class SprintSummary(SprintOut):
    progress: dict[RequirementStatus, int]


class SprintDetail(SprintSummary):
    requirement_ids: list[int]


def summarize(sprint: Sprint) -> SprintSummary:
    progress = count_by_status(
        current_requirement_status(requirement) for requirement in sprint.requirements
    )
    return SprintSummary(
        **SprintOut.model_validate(sprint).model_dump(), progress=progress
    )


def detail(sprint: Sprint) -> SprintDetail:
    return SprintDetail(
        **summarize(sprint).model_dump(),
        requirement_ids=sorted(requirement.id for requirement in sprint.requirements),
    )


def load_sprint(db: Session, sprint_id: int, *, for_update: bool = False) -> Sprint:
    query = select(Sprint).where(Sprint.id == sprint_id)
    if for_update:
        # SQLite has no row locks, so acquire its write lock before reading.
        if db.get_bind().dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        query = query.with_for_update()
    sprint = db.scalar(query)
    if sprint is None:
        raise HTTPException(status_code=404, detail="sprint not found")
    if for_update and (sprint.state == SprintState.CLOSED or sprint.project.archived):
        raise HTTPException(status_code=409, detail="sprint is read-only")
    return sprint


@router.get("", response_model=list[SprintSummary])
def list_sprints(db: Db, project_id: int | None = None) -> list[SprintSummary]:
    query = select(Sprint).order_by(Sprint.id)
    if project_id is not None:
        query = query.where(Sprint.project_id == project_id)
    return [summarize(sprint) for sprint in db.scalars(query)]


@router.get("/{sprint_id}", response_model=SprintDetail)
def get_sprint(sprint_id: int, db: Db) -> SprintDetail:
    return detail(load_sprint(db, sprint_id))


@router.put("/{sprint_id}/requirements/{requirement_id}", response_model=SprintDetail)
def add_requirement(sprint_id: int, requirement_id: int, db: Db) -> SprintDetail:
    sprint = load_sprint(db, sprint_id, for_update=True)
    requirement = db.get(Requirement, requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail="requirement not found")
    if requirement.project_id != sprint.project_id:
        raise HTTPException(
            status_code=409, detail="requirement belongs to another project"
        )
    if requirement not in sprint.requirements:
        sprint.requirements.append(requirement)
    result = detail(sprint)
    db.commit()
    return result


@router.delete(
    "/{sprint_id}/requirements/{requirement_id}", response_model=SprintDetail
)
def remove_requirement(sprint_id: int, requirement_id: int, db: Db) -> SprintDetail:
    sprint = load_sprint(db, sprint_id, for_update=True)
    requirement = db.get(Requirement, requirement_id)
    if requirement is None or requirement not in sprint.requirements:
        raise HTTPException(status_code=404, detail="requirement not in sprint")
    sprint.requirements.remove(requirement)
    result = detail(sprint)
    db.commit()
    return result


@router.patch("/{sprint_id}/state", response_model=SprintDetail)
def update_state(sprint_id: int, body: SprintStateUpdate, db: Db) -> SprintDetail:
    sprint = load_sprint(db, sprint_id, for_update=True)
    if body.state == SprintState.ACTIVE and sprint.state == SprintState.PLANNED:
        # All activations in a project take the same lock before checking for a peer.
        db.scalar(
            select(Project.id).where(Project.id == sprint.project_id).with_for_update()
        )
        active_id = db.scalar(
            select(Sprint.id)
                     .where(
             Sprint.project_id == sprint.project_id,
             Sprint.state == SprintState.ACTIVE,
         )
            .limit(1)
        )
        if active_id is not None:
            raise HTTPException(
                status_code=409, detail="project already has an active sprint"
            )
    elif not (body.state == SprintState.CLOSED and sprint.state == SprintState.ACTIVE):
        raise HTTPException(status_code=409, detail="invalid sprint state transition")

    sprint.state = body.state.value
    result = detail(sprint)
    db.commit()
    return result
