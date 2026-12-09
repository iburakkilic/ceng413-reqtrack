"""Test case pages (FR-09 ... FR-13): list, form and detail.

Steps, requirement links and copies are changed on the detail page.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Epic, Project, Requirement, Sprint, SprintState, TestCase
from app.routers.requirements import as_utc
from app.routers.test_cases import find_test_cases, load_test_case
from app.status import CaseStatus
from app.tracking import current_case_status, latest_run
from app.ui.common import parse_choice, parse_int, pick_project, render
from app.ui.runs import build_history_rows

# The file name starts with "test_", but this module holds no tests (see the router).
__test__ = False

SECTION = "test-cases"

router = APIRouter(prefix="/ui/test-cases", include_in_schema=False)

Db = Annotated[Session, Depends(get_db)]


def project_requirements(
    db: Session, project: Project | None, *, include_archived: bool = False
) -> list[Requirement]:
    """Without include_archived: only requirements that a test case may be linked to."""
    if project is None:
        return []
    stmt = (
        select(Requirement)
        .join(Requirement.epic)
        .where(Requirement.project_id == project.id)
        .order_by(Requirement.id)
    )
    if not include_archived:
        stmt = stmt.where(Epic.archived.is_(False))
    return list(db.scalars(stmt))


def find_test_case(db: Session, test_case_id: str) -> TestCase | None:
    """None for an unknown id and for an address that is not a number."""
    number = parse_int(test_case_id)
    if number is None:
        return None
    try:
        return load_test_case(db, number)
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
        message="This test case does not exist. It may have been deleted.",
        back_url="/ui/test-cases",
        back_label="Test cases",
    )


@router.get("")
def list_page(
    request: Request,
    db: Db,
    project_id: str = "",
    requirement_id: str = "",
    status: str = "",
    q: str = "",
) -> HTMLResponse:
    """FR-09. Filters are plain text here, because an empty choice in a form sends ""."""
    project = pick_project(db, parse_int(project_id))
    filters = {
        "requirement_id": parse_int(requirement_id),
        "status": parse_choice(CaseStatus, status),
        "q": q[:200].strip(),
    }
    found = []
    if project is not None:
        # An archived project is only shown when it is selected, so include it here.
        found = find_test_cases(
            db, project_id=project.id, include_archived=True, **filters
        )
    rows = [{"test_case": tc, "status": current_case_status(tc)} for tc in found]
    statuses = [row["status"] for row in rows]
    return render(
        request,
        db,
        "test_cases/list.html",
        section=SECTION,
        project=project,
        rows=rows,
        counts={s: statuses.count(s) for s in CaseStatus},
        filters=filters,
        filtered=any(filters.values()),
        requirements=project_requirements(db, project, include_archived=True),
        statuses=list(CaseStatus),
    )


@router.get("/new")
def new_page(request: Request, db: Db, project_id: str = "") -> HTMLResponse:
    """FR-09, FR-10. Steps are added on the detail page, after the first save."""
    project = pick_project(db, parse_int(project_id))
    return render(
        request,
        db,
        "test_cases/form.html",
        section=SECTION,
        project=project,
        test_case=None,
        read_only=bool(project and project.archived),
        requirements=project_requirements(db, project),
    )


@router.get("/{test_case_id}")
def detail_page(test_case_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-10 ... FR-13. The page keeps itself up to date, see data-poll."""
    test_case = find_test_case(db, test_case_id)
    if test_case is None:
        return not_found(request, db)
    run = latest_run(test_case)
    linked = sorted(test_case.requirements, key=lambda r: r.code)
    read_only = test_case.project.archived
    run_sprints = []
    if not read_only and test_case.steps:
        run_sprints = list(
            db.scalars(
                select(Sprint)
                .where(
                    Sprint.project_id == test_case.project_id,
                    Sprint.state != SprintState.CLOSED,
                )
                .order_by(Sprint.id.desc())
            )
        )
    return render(
        request,
        db,
        "test_cases/detail.html",
        section=SECTION,
        project=test_case.project,
        test_case=test_case,
        status=current_case_status(test_case),
        run=run,
        run_at=as_utc(run.started_at) if run else None,
        run_history=build_history_rows(
            db, [(test_case, item) for item in test_case.runs]
        ),
        run_sprints=run_sprints,
        linked=linked,
        linkable=[
            r for r in project_requirements(db, test_case.project) if r not in linked
        ],
        read_only=read_only,
        **({"projects": []} if read_only else {}),
    )


@router.get("/{test_case_id}/edit")
def edit_page(test_case_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-09: the title and the preconditions."""
    test_case = find_test_case(db, test_case_id)
    if test_case is None:
        return not_found(request, db)
    return render(
        request,
        db,
        "test_cases/form.html",
        section=SECTION,
        project=test_case.project,
        test_case=test_case,
        read_only=test_case.project.archived,
        requirements=[],
    )
