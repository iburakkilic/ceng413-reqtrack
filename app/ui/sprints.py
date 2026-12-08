"""Sprint management pages (FR-14 through FR-17)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Requirement, Sprint, SprintState
from app.routers.sprints import summarize
from app.tracking import current_requirement_status
from app.ui.common import parse_int, pick_project, render

router = APIRouter(prefix="/ui/sprints", include_in_schema=False)
Db = Annotated[Session, Depends(get_db)]
SECTION = "sprints"


@router.get("")
def list_page(request: Request, db: Db, project_id: str = "") -> HTMLResponse:
    project = pick_project(db, parse_int(project_id))
    rows = []
    if project is not None:
        sprints = db.scalars(
            select(Sprint).where(Sprint.project_id == project.id).order_by(Sprint.id)
        )
        rows = [summarize(sprint) for sprint in sprints]
    return render(
        request, db, "sprints/list.html", section=SECTION, project=project, rows=rows
    )


@router.get("/{sprint_id}")
def detail_page(sprint_id: str, request: Request, db: Db) -> HTMLResponse:
    number = parse_int(sprint_id)
    sprint = db.get(Sprint, number) if number is not None else None
    if sprint is None:
        return render(
            request,
            db,
            "not_found.html",
            section=SECTION,
            project=pick_project(db, None),
            status_code=404,
            message="This sprint does not exist.",
            back_url="/ui/sprints",
            back_label="Sprints",
        )
    read_only = sprint.project.archived or sprint.state == SprintState.CLOSED
    linked = sorted(sprint.requirements, key=lambda requirement: requirement.id)
    available = []
    if not read_only:
        available = list(
            db.scalars(
                select(Requirement)
                .where(
                    Requirement.project_id == sprint.project_id,
                    Requirement.id.not_in([requirement.id for requirement in linked]),
                )
                .order_by(Requirement.code)
            )
        )
    return render(
        request,
        db,
        "sprints/detail.html",
        section=SECTION,
        project=sprint.project,
        sprint=summarize(sprint),
        rows=[(item, current_requirement_status(item)) for item in linked],
        available=available,
        read_only=read_only,
    )
