"""Requirements API, stored in the database (replaces the old in-memory list).

The full requirement features (FR-05 ... FR-08) grow from here. Until the project and
epic screens (FR-01 ... FR-04) exist, a requirement created without an epic_id goes into
a default project and epic, so the API stays usable on its own.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Epic, Priority, Project, Requirement
from app.status import RequirementStatus
from app.tracking import current_requirement_status

DEFAULT_PROJECT_NAME = "Default project"
DEFAULT_EPIC_TITLE = "General"

router = APIRouter(prefix="/requirements", tags=["requirements"])

# A database session per request (see app.db.get_db).
Db = Annotated[Session, Depends(get_db)]


class RequirementCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    priority: Priority = Priority.MEDIUM
    epic_id: int | None = None


class RequirementOut(BaseModel):
    id: int
    code: str
    title: str
    description: str
    priority: Priority
    epic_id: int
    status: RequirementStatus


def to_out(requirement: Requirement) -> RequirementOut:
    return RequirementOut(
        id=requirement.id,
        code=requirement.code,
        title=requirement.title,
        description=requirement.description,
        priority=Priority(requirement.priority),
        epic_id=requirement.epic_id,
        status=current_requirement_status(requirement),
    )


def default_epic(db: Session) -> Epic:
    """Get (or create once) the epic used when no epic_id is given."""
    epic = db.scalar(
        select(Epic)
        .join(Project)
        .where(Project.name == DEFAULT_PROJECT_NAME, Epic.title == DEFAULT_EPIC_TITLE)
    )
    if epic is None:
        project = db.scalar(select(Project).where(Project.name == DEFAULT_PROJECT_NAME))
        if project is None:
            project = Project(
                name=DEFAULT_PROJECT_NAME,
                description="Holds requirements created without an epic.",
            )
        epic = Epic(project=project, title=DEFAULT_EPIC_TITLE)
        db.add(epic)
        db.flush()
    return epic


def next_code(db: Session, project_id: int) -> str:
    """REQ-001, REQ-002, ... numbered per project."""
    count = db.scalar(
        select(func.count())
        .select_from(Requirement)
        .where(Requirement.project_id == project_id)
    )
    return f"REQ-{count + 1:03d}"


@router.get("", response_model=list[RequirementOut])
def list_requirements(db: Db) -> list[RequirementOut]:
    requirements = db.scalars(select(Requirement).order_by(Requirement.id))
    return [to_out(r) for r in requirements]


@router.get("/{requirement_id}", response_model=RequirementOut)
def get_requirement(requirement_id: int, db: Db) -> RequirementOut:
    requirement = db.get(Requirement, requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail="requirement not found")
    return to_out(requirement)


@router.post("", response_model=RequirementOut, status_code=201)
def create_requirement(body: RequirementCreate, db: Db) -> RequirementOut:
    if body.epic_id is None:
        epic = default_epic(db)
    else:
        epic = db.get(Epic, body.epic_id)
        if epic is None:
            raise HTTPException(status_code=404, detail="epic not found")
    requirement = Requirement(
        project_id=epic.project_id,
        epic=epic,
        code=next_code(db, epic.project_id),
        title=body.title,
        description=body.description,
        priority=body.priority.value,
    )
    db.add(requirement)
    db.commit()
    db.refresh(requirement)
    return to_out(requirement)
