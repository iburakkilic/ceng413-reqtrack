"""Sprint board page (FR-22 and FR-23)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Project, Sprint, SprintState
from app.routers.board import get_sprint_board
from app.ui.common import parse_int, pick_project, render

router = APIRouter(prefix="/ui/board", include_in_schema=False)
Db = Annotated[Session, Depends(get_db)]
SECTION = "board"


def not_found(request: Request, db: Session) -> HTMLResponse:
    return render(
        request,
        db,
        "not_found.html",
        section=SECTION,
        project=pick_project(db, None),
        status_code=404,
        message="This project or sprint does not exist.",
        back_url="/ui/board",
        back_label="Sprint board",
    )


@router.get("")
def board_page(
    request: Request,
    db: Db,
    project_id: str = "",
    sprint_id: str = "",
) -> HTMLResponse:
    if project_id:
        project_number = parse_int(project_id)
        project = (
            db.get(Project, project_number) if project_number is not None else None
        )
        if project is None:
            return not_found(request, db)
    else:
        project = pick_project(db, None)

    sprints = []
    selected = None
    if project is not None:
        sprints = list(
            db.scalars(
                select(Sprint)
                .where(Sprint.project_id == project.id)
                .order_by(Sprint.id.desc())
            )
        )
        if sprint_id:
            sprint_number = parse_int(sprint_id)
            selected = next(
                (item for item in sprints if item.id == sprint_number), None
            )
            if sprint_number is None or selected is None:
                return not_found(request, db)
        else:
            selected = next(
                (item for item in sprints if item.state == SprintState.ACTIVE),
                sprints[0] if sprints else None,
            )
    elif sprint_id:
        return not_found(request, db)

    board = get_sprint_board(selected.id, db, Response()) if selected else None
    return render(
        request,
        db,
        "board/index.html",
        section=SECTION,
        project=project,
        sprints=sprints,
        selected_sprint=selected,
        board=board,
        read_only=bool(project and project.archived),
        **({"projects": []} if project and project.archived else {}),
    )
