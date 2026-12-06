"""Epics API (FR-04).

- FR-04: create, edit and archive epics with a priority; list epics sorted by priority
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Epic, Priority, Project

router = APIRouter(prefix="/epics", tags=["epics"])

Db = Annotated[Session, Depends(get_db)]

PRIORITY_ORDER: dict[str, int] = {
    Priority.CRITICAL.value: 0,
    Priority.HIGH.value: 1,
    Priority.MEDIUM.value: 2,
    Priority.LOW.value: 3,
}


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


EpicTitle = Annotated[
    str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)
]


class EpicCreate(BaseModel):
    project_id: int
    title: EpicTitle
    description: str = ""
    priority: Priority = Priority.MEDIUM


class EpicUpdate(BaseModel):
    title: EpicTitle | None = None
    description: str | None = None
    priority: Priority | None = None
    archived: bool | None = None


class EpicOut(BaseModel):
    id: int
    project_id: int
    title: str
    description: str
    priority: Priority
    archived: bool


def _to_out(epic: Epic) -> EpicOut:
    return EpicOut(
        id=epic.id,
        project_id=epic.project_id,
        title=epic.title,
        description=epic.description,
        priority=Priority(epic.priority),
        archived=epic.archived,
    )


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


def _get_epic_or_404(db: Session, epic_id: int) -> Epic:
    epic = db.scalar(
        select(Epic).where(Epic.id == epic_id).options(selectinload(Epic.project))
    )
    if epic is None:
        raise HTTPException(status_code=404, detail="epic not found")
    return epic


def _ensure_writable(epic: Epic) -> None:
    if epic.project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")
    if epic.archived:
        raise HTTPException(status_code=409, detail="epic is archived (read-only)")


@router.get("", response_model=list[EpicOut])
def list_epics(
    db: Db,
    project_id: int | None = None,
    include_archived: bool = False,
) -> list[EpicOut]:
    """FR-04: list epics sorted by priority (critical -> high -> medium -> low)."""
    stmt = select(Epic).join(Epic.project)
    if not include_archived:
        stmt = stmt.where(Project.archived.is_(False), Epic.archived.is_(False))
    if project_id is not None:
        stmt = stmt.where(Epic.project_id == project_id)

    epics = list(db.scalars(stmt))
    epics.sort(
        key=lambda e: (
            PRIORITY_ORDER.get(e.priority, len(PRIORITY_ORDER)),
            e.id,
        )
    )
    return [_to_out(e) for e in epics]


@router.get("/{epic_id}", response_model=EpicOut)
def get_epic(epic_id: int, db: Db) -> EpicOut:
    return _to_out(_get_epic_or_404(db, epic_id))


@router.post("", response_model=EpicOut, status_code=201)
def create_epic(body: EpicCreate, db: Db) -> EpicOut:
    """FR-04: create an epic with a priority under a project."""
    project = _get_project_or_404(db, body.project_id)
    if project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")

    epic = Epic(
        project_id=project.id,
        title=body.title,
        description=body.description,
        priority=body.priority.value,
    )
    db.add(epic)
    db.commit()
    db.refresh(epic)
    return _to_out(epic)


@router.patch("/{epic_id}", response_model=EpicOut)
def update_epic(epic_id: int, body: EpicUpdate, db: Db) -> EpicOut:
    """FR-04: edit or archive an epic."""
    epic = _get_epic_or_404(db, epic_id)
    if epic.project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")
    if epic.archived and body.archived is not False:
        raise HTTPException(status_code=409, detail="epic is archived (read-only)")

    if body.title is not None:
        epic.title = body.title
    if body.description is not None:
        epic.description = body.description
    if body.priority is not None:
        epic.priority = body.priority.value
    if body.archived is not None:
        epic.archived = body.archived

    db.commit()
    db.refresh(epic)
    return _to_out(epic)


@router.delete("/{epic_id}", status_code=204)
def delete_epic(epic_id: int, db: Db) -> Response:
    """Delete an epic without requirements only.

    An epic with requirements cannot be deleted (409): requirement.epic_id is
    required, so the requirements would have to be deleted too. Archive it instead.
    """
    epic = _get_epic_or_404(db, epic_id)
    _ensure_writable(epic)
    if epic.requirements:
        raise HTTPException(
            status_code=409, detail="epic has requirements; archive it instead"
        )
    db.delete(epic)
    db.commit()
    return Response(status_code=204)
