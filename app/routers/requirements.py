"""Requirements API (FR-05 ... FR-08).

- FR-05 create a requirement under an epic, with one or more acceptance criteria
- FR-06 edit a requirement and its acceptance criteria (and delete it)
- FR-07 filter by project, epic, priority, status and text search
- FR-08 detail with the linked test cases and their current status

Until the project and epic API (FR-01 ... FR-04) exists, a requirement created without
an epic_id goes into a default project and epic, so this API works on its own.

Archived projects and epics are read-only: their requirements cannot be created,
edited or deleted (409), and they are hidden from the list unless include_archived=true.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
    AcceptanceCriterion,
    Epic,
    Priority,
    Project,
    Requirement,
    TestCase,
    TestRun,
    utcnow,
)
from app.status import CaseStatus, RequirementStatus
from app.tracking import current_case_status, current_requirement_status

DEFAULT_PROJECT_NAME = "Default project"
DEFAULT_EPIC_TITLE = "General"
CODE_PREFIX = "REQ-"
# Two requests may pick the same next code at the same moment; the unique constraint
# rejects the second one, which then retries with a fresh code.
CREATE_ATTEMPTS = 3

router = APIRouter(prefix="/requirements", tags=["requirements"])

# A database session per request (see app.db.get_db).
Db = Annotated[Session, Depends(get_db)]


# ---------------------------------------------------------------- request bodies


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


Title = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)]
CriterionText = Annotated[
    str, Field(min_length=1, max_length=2000), AfterValidator(_not_blank)
]
Criteria = Annotated[list[CriterionText], Field(min_length=1, max_length=50)]


class RequirementCreate(BaseModel):
    title: Title
    description: str = ""
    priority: Priority = Priority.MEDIUM
    epic_id: int | None = None
    acceptance_criteria: Criteria


class RequirementUpdate(BaseModel):
    """Partial update: only the fields that are sent change.

    acceptance_criteria, when sent, replaces the whole list (in the given order).
    """

    title: Title | None = None
    description: str | None = None
    priority: Priority | None = None
    epic_id: int | None = None
    acceptance_criteria: Criteria | None = None


# ---------------------------------------------------------------- responses


class CriterionOut(BaseModel):
    id: int
    position: int
    text: str


class RequirementOut(BaseModel):
    id: int
    code: str
    title: str
    description: str
    priority: Priority
    project_id: int
    epic_id: int
    status: RequirementStatus
    acceptance_criteria: list[CriterionOut]
    created_at: datetime
    updated_at: datetime


class LinkedTestCaseOut(BaseModel):
    id: int
    code: str
    title: str
    status: CaseStatus


class RequirementDetailOut(RequirementOut):
    test_cases: list[LinkedTestCaseOut]


def as_utc(value: datetime) -> datetime:
    """SQLite gives back times without a time zone; they are stored in UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def to_out(requirement: Requirement) -> RequirementOut:
    return RequirementOut(
        id=requirement.id,
        code=requirement.code,
        title=requirement.title,
        description=requirement.description,
        priority=Priority(requirement.priority),
        project_id=requirement.project_id,
        epic_id=requirement.epic_id,
        status=current_requirement_status(requirement),
        acceptance_criteria=[
            CriterionOut(id=c.id, position=c.position, text=c.text)
            for c in requirement.acceptance_criteria
        ],
        created_at=as_utc(requirement.created_at),
        updated_at=as_utc(requirement.updated_at),
    )


def to_detail(requirement: Requirement) -> RequirementDetailOut:
    test_cases = sorted(requirement.test_cases, key=lambda tc: tc.code)
    return RequirementDetailOut(
        **to_out(requirement).model_dump(),
        test_cases=[
            LinkedTestCaseOut(
                id=tc.id, code=tc.code, title=tc.title, status=current_case_status(tc)
            )
            for tc in test_cases
        ],
    )


# ---------------------------------------------------------------- helpers

# Loads everything the status needs in a few queries instead of one per row.
STATUS_LOADING = (
    selectinload(Requirement.acceptance_criteria),
    selectinload(Requirement.test_cases).selectinload(TestCase.steps),
    selectinload(Requirement.test_cases)
    .selectinload(TestCase.runs)
    .selectinload(TestRun.step_results),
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
    """REQ-001, REQ-002, ... numbered per project: highest number in use + 1.

    Counting rows would hand out a code that is still in use after a delete.
    """
    codes = db.scalars(
        select(Requirement.code).where(Requirement.project_id == project_id)
    )
    numbers = [
        int(code.removeprefix(CODE_PREFIX))
        for code in codes
        if code.removeprefix(CODE_PREFIX).isdigit()
    ]
    return f"{CODE_PREFIX}{max(numbers, default=0) + 1:03d}"


def make_criteria(texts: list[str]) -> list[AcceptanceCriterion]:
    return [
        AcceptanceCriterion(position=i, text=text) for i, text in enumerate(texts, 1)
    ]


def get_epic_or_404(db: Session, epic_id: int) -> Epic:
    epic = db.get(Epic, epic_id)
    if epic is None:
        raise HTTPException(status_code=404, detail="epic not found")
    return epic


def ensure_writable(epic: Epic) -> None:
    if epic.project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")
    if epic.archived:
        raise HTTPException(status_code=409, detail="epic is archived (read-only)")


def load_requirement(db: Session, requirement_id: int) -> Requirement:
    requirement = db.scalar(
        select(Requirement)
        .where(Requirement.id == requirement_id)
        .options(*STATUS_LOADING)
    )
    if requirement is None:
        raise HTTPException(status_code=404, detail="requirement not found")
    return requirement


def find_requirements(
    db: Session,
    *,
    project_id: int | None = None,
    epic_id: int | None = None,
    priority: Priority | None = None,
    status: RequirementStatus | None = None,
    q: str | None = None,
    include_archived: bool = False,
) -> list[Requirement]:
    """FR-07: the search behind both the JSON list and the HTML list."""
    stmt = (
        select(Requirement)
        .join(Requirement.epic)
        .join(Requirement.project)
        .options(
            *STATUS_LOADING,
            selectinload(Requirement.epic),
            selectinload(Requirement.project),
        )
        .order_by(Requirement.project_id, Requirement.id)
    )
    if not include_archived:
        stmt = stmt.where(Project.archived.is_(False), Epic.archived.is_(False))
    if project_id is not None:
        stmt = stmt.where(Requirement.project_id == project_id)
    if epic_id is not None:
        stmt = stmt.where(Requirement.epic_id == epic_id)
    if priority is not None:
        stmt = stmt.where(Requirement.priority == priority.value)
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        )
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Requirement.code.ilike(pattern, escape="\\"),
                Requirement.title.ilike(pattern, escape="\\"),
                Requirement.description.ilike(pattern, escape="\\"),
            )
        )
    found = list(db.scalars(stmt))
    # Status is derived from test results, so it is filtered after it is computed.
    if status is not None:
        found = [r for r in found if current_requirement_status(r) == status]
    return found


# ---------------------------------------------------------------- routes


@router.get("", response_model=list[RequirementOut])
def list_requirements(
    db: Db,
    project_id: int | None = None,
    epic_id: int | None = None,
    priority: Priority | None = None,
    status: RequirementStatus | None = None,
    q: Annotated[
        str | None,
        Query(max_length=200, description="Text in code, title or description"),
    ] = None,
    include_archived: bool = False,
) -> list[RequirementOut]:
    """FR-07: every filter is optional; filters given together must all match."""
    found = find_requirements(
        db,
        project_id=project_id,
        epic_id=epic_id,
        priority=priority,
        status=status,
        q=q,
        include_archived=include_archived,
    )
    return [to_out(r) for r in found]


@router.get("/{requirement_id}", response_model=RequirementDetailOut)
def get_requirement(requirement_id: int, db: Db) -> RequirementDetailOut:
    """FR-08: the requirement with its linked test cases and their current status."""
    return to_detail(load_requirement(db, requirement_id))


@router.post("", response_model=RequirementDetailOut, status_code=201)
def create_requirement(body: RequirementCreate, db: Db) -> RequirementDetailOut:
    """FR-05."""
    for attempt in range(1, CREATE_ATTEMPTS + 1):
        epic = (
            default_epic(db)
            if body.epic_id is None
            else get_epic_or_404(db, body.epic_id)
        )
        ensure_writable(epic)
        requirement = Requirement(
            project_id=epic.project_id,
            epic=epic,
            code=next_code(db, epic.project_id),
            title=body.title,
            description=body.description,
            priority=body.priority.value,
            acceptance_criteria=make_criteria(body.acceptance_criteria),
        )
        db.add(requirement)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another request took this code first
            if attempt == CREATE_ATTEMPTS:
                raise
            continue
        return to_detail(load_requirement(db, requirement.id))
    raise AssertionError("unreachable")  # pragma: no cover


@router.patch("/{requirement_id}", response_model=RequirementDetailOut)
def update_requirement(
    requirement_id: int, body: RequirementUpdate, db: Db
) -> RequirementDetailOut:
    """FR-06."""
    requirement = load_requirement(db, requirement_id)
    ensure_writable(requirement.epic)

    if body.epic_id is not None and body.epic_id != requirement.epic_id:
        epic = get_epic_or_404(db, body.epic_id)
        if epic.project_id != requirement.project_id:
            raise HTTPException(
                status_code=409, detail="epic belongs to another project"
            )
        ensure_writable(epic)
        requirement.epic = epic
    if body.title is not None:
        requirement.title = body.title
    if body.description is not None:
        requirement.description = body.description
    if body.priority is not None:
        requirement.priority = body.priority.value
    if body.acceptance_criteria is not None:
        requirement.acceptance_criteria = make_criteria(body.acceptance_criteria)
    # Set by hand: changing only the criteria does not touch the requirements row.
    requirement.updated_at = utcnow()

    db.commit()
    return to_detail(load_requirement(db, requirement_id))


@router.delete("/{requirement_id}", status_code=204)
def delete_requirement(requirement_id: int, db: Db) -> Response:
    """FR-06. Removes its acceptance criteria and its links to test cases and sprints.

    The linked test cases themselves stay (they may cover other requirements).
    """
    requirement = load_requirement(db, requirement_id)
    ensure_writable(requirement.epic)
    db.delete(requirement)
    db.commit()
    return Response(status_code=204)
