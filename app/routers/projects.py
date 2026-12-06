"""Projects API (FR-01 ... FR-03).

- FR-01: create a project
- FR-02: edit a project
- FR-03: archive / unarchive a project (archived projects are hidden by default and read-only)
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Project

router = APIRouter(prefix="/projects", tags=["projects"])

Db = Annotated[Session, Depends(get_db)]


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


ProjectName = Annotated[
    str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)
]


class ProjectCreate(BaseModel):
    name: ProjectName
    description: str = ""


class ProjectUpdate(BaseModel):
    name: ProjectName | None = None
    description: str | None = None
    archived: bool | None = None


class ProjectOut(BaseModel):
    id: int
    name: str
    description: str
    archived: bool
    created_at: datetime


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _to_out(project: Project) -> ProjectOut:
    return ProjectOut(
        id=project.id,
        name=project.name,
        description=project.description,
        archived=project.archived,
        created_at=_as_utc(project.created_at),
    )


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Db, include_archived: bool = False) -> list[ProjectOut]:
    """FR-03: archived projects are hidden unless include_archived=true."""
    stmt = select(Project).order_by(Project.id)
    if not include_archived:
        stmt = stmt.where(Project.archived.is_(False))
    return [_to_out(p) for p in db.scalars(stmt)]


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Db) -> ProjectOut:
    return _to_out(_get_project_or_404(db, project_id))


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: Db) -> ProjectOut:
    """FR-01: create a project."""
    project = Project(name=body.name, description=body.description)
    db.add(project)
    db.commit()
    db.refresh(project)
    return _to_out(project)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, body: ProjectUpdate, db: Db) -> ProjectOut:
    """FR-02 & FR-03: edit or archive/unarchive a project.

    An already-archived project is read-only unless archived=False is sent.
    """
    project = _get_project_or_404(db, project_id)
    if project.archived and body.archived is not False:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")

    if body.name is not None:
        project.name = body.name
    if body.description is not None:
        project.description = body.description
    if body.archived is not None:
        project.archived = body.archived

    db.commit()
    db.refresh(project)
    return _to_out(project)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, db: Db) -> Response:
    """Delete an empty project only.

    A project with epics, requirements, test cases or sprints cannot be deleted
    (409): deleting it would also delete all of them and their test history.
    Archive it instead (FR-03).
    """
    project = _get_project_or_404(db, project_id)
    if project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")
    if project.epics or project.requirements or project.test_cases or project.sprints:
        raise HTTPException(
            status_code=409, detail="project is not empty; archive it instead"
        )
    db.delete(project)
    db.commit()
    return Response(status_code=204)
