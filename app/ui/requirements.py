"""Requirement pages (FR-05 ... FR-08): list, form and detail."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Epic, Priority, Project, Requirement
from app.routers.requirements import as_utc, find_requirements, load_requirement
from app.status import CaseStatus, RequirementStatus, count_by_status
from app.tracking import current_case_status, current_requirement_status, latest_run
from app.ui.common import parse_choice, parse_int, pick_project, render
from app.ui.runs import build_history_rows

SECTION = "requirements"

router = APIRouter(prefix="/ui/requirements", include_in_schema=False)

Db = Annotated[Session, Depends(get_db)]


def project_epics(
    db: Session, project: Project | None, *, include_archived: bool = False
) -> list[Epic]:
    if project is None:
        return []
    stmt = select(Epic).where(Epic.project_id == project.id).order_by(Epic.title)
    if not include_archived:
        stmt = stmt.where(Epic.archived.is_(False))
    return list(db.scalars(stmt))


def is_read_only(requirement: Requirement) -> bool:
    return requirement.project.archived or requirement.epic.archived


def tests_label(requirement: Requirement) -> str:
    """For example "1 / 2 passed"."""
    if not requirement.test_cases:
        return "No tests"
    statuses = [current_case_status(tc) for tc in requirement.test_cases]
    return f"{statuses.count(CaseStatus.PASSED)} / {len(statuses)} passed"


def find_requirement(db: Session, requirement_id: str) -> Requirement | None:
    """None for an unknown id and for an address that is not a number."""
    number = parse_int(requirement_id)
    if number is None:
        return None
    try:
        return load_requirement(db, number)
    except HTTPException:
        return None


def not_found(request: Request, db: Session) -> HTMLResponse:
    return render(
        request,
        db,
        "not_found.html",
        section=SECTION,
        project=pick_project(db, None),
        status_code=404,
        message="This requirement does not exist. It may have been deleted.",
        back_url="/ui/requirements",
        back_label="Requirements",
    )


@router.get("")
def list_page(
    request: Request,
    db: Db,
    project_id: str = "",
    epic_id: str = "",
    priority: str = "",
    status: str = "",
    q: str = "",
    include_archived: str = "",
) -> HTMLResponse:
    """FR-07. Filters are plain text here, because an empty choice in a form sends ""."""
    project = pick_project(db, parse_int(project_id))
    filters = {
        "epic_id": parse_int(epic_id),
        "priority": parse_choice(Priority, priority),
        "status": parse_choice(RequirementStatus, status),
        "q": q[:200].strip(),
        # The requirements of an archived project are shown once it is selected.
        "include_archived": include_archived == "true"
        or (project is not None and project.archived),
    }
    found = []
    if project is not None:
        found = find_requirements(db, project_id=project.id, **filters)
    rows = [
        {
            "requirement": r,
            "status": current_requirement_status(r),
            "tests": tests_label(r),
            "read_only": is_read_only(r),
        }
        for r in found
    ]
    open_epics = project_epics(db, project)
    return render(
        request,
        db,
        "requirements/list.html",
        section=SECTION,
        project=project,
        rows=rows,
        counts=count_by_status(row["status"] for row in rows),
        filters=filters,
        filtered=any(v for k, v in filters.items() if k != "include_archived"),
        epics=project_epics(db, project, include_archived=True),
        can_create=bool(project and not project.archived and open_epics),
        priorities=list(Priority),
        statuses=list(RequirementStatus),
    )


@router.get("/new")
def new_page(request: Request, db: Db, project_id: str = "") -> HTMLResponse:
    """FR-05."""
    project = pick_project(db, parse_int(project_id))
    return render(
        request,
        db,
        "requirements/form.html",
        section=SECTION,
        project=project,
        requirement=None,
        read_only=bool(project and project.archived),
        epics=project_epics(db, project),
        priorities=list(Priority),
    )


@router.get("/{requirement_id}")
def detail_page(requirement_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-08. The page keeps itself up to date (FR-23), see data-poll in the template."""
    requirement = find_requirement(db, requirement_id)
    if requirement is None:
        return not_found(request, db)
    tests = []
    for tc in sorted(requirement.test_cases, key=lambda tc: tc.code):
        run = latest_run(tc)
        tests.append(
            {
                "test_case": tc,
                "status": current_case_status(tc),
                "run": run,
                "run_at": as_utc(run.started_at) if run else None,
            }
        )
    run_history = build_history_rows(
        db,
        [
            (test_case, run)
            for test_case in requirement.test_cases
            for run in test_case.runs
        ],
    )
    return render(
        request,
        db,
        "requirements/detail.html",
        section=SECTION,
        project=requirement.project,
        requirement=requirement,
        status=current_requirement_status(requirement),
        tests=tests,
        run_history=run_history,
        read_only=is_read_only(requirement),
        **({"projects": []} if is_read_only(requirement) else {}),
        updated_at=as_utc(requirement.updated_at),
    )


@router.get("/{requirement_id}/edit")
def edit_page(requirement_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-06."""
    requirement = find_requirement(db, requirement_id)
    if requirement is None:
        return not_found(request, db)
    return render(
        request,
        db,
        "requirements/form.html",
        section=SECTION,
        project=requirement.project,
        requirement=requirement,
        read_only=is_read_only(requirement),
        epics=project_epics(db, requirement.project),
        priorities=list(Priority),
    )
