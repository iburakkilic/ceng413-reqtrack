"""Project and epic pages (FR-01 ... FR-04): list, detail and forms."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Epic, Priority, Project
from app.routers.epics import PRIORITY_ORDER
from app.routers.requirements import as_utc
from app.ui.common import parse_int, pick_project, render

SECTION = "projects"

router = APIRouter(prefix="/ui/projects", include_in_schema=False)

Db = Annotated[Session, Depends(get_db)]


def _find_project(db: Session, project_id: str) -> Project | None:
    """None for an unknown id and for an address that is not a number."""
    number = parse_int(project_id)
    if number is None:
        return None
    return db.scalar(
        select(Project)
        .where(Project.id == number)
        .options(
            selectinload(Project.epics).selectinload(Epic.requirements),
            selectinload(Project.requirements),
            selectinload(Project.test_cases),
            selectinload(Project.sprints),
        )
    )


def _find_epic(db: Session, project_id: int, epic_id: str) -> Epic | None:
    """None for an unknown id, non-numeric id, or epic of another project."""
    number = parse_int(epic_id)
    if number is None:
        return None
    return db.scalar(
        select(Epic)
        .where(Epic.id == number, Epic.project_id == project_id)
        .options(selectinload(Epic.requirements))
    )


def _list_projects(
    db: Session, *, q: str = "", include_archived: bool = False
) -> list[Project]:
    stmt = select(Project).options(selectinload(Project.epics)).order_by(Project.id)
    if not include_archived:
        stmt = stmt.where(Project.archived.is_(False))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Project.name.ilike(pattern, escape="\\"),
                Project.description.ilike(pattern, escape="\\"),
            )
        )
    return list(db.scalars(stmt))


def _project_epics(
    db: Session, project: Project | None, *, include_archived: bool = False
) -> list[dict[str, object]]:
    """FR-04: epics of a project sorted by priority (critical -> high -> medium -> low)."""
    if project is None:
        return []
    stmt = (
        select(Epic)
        .where(Epic.project_id == project.id)
        .options(selectinload(Epic.requirements))
    )
    if not include_archived:
        stmt = stmt.where(Epic.archived.is_(False))
    epics = list(db.scalars(stmt))
    epics.sort(
        key=lambda e: (
            PRIORITY_ORDER.get(e.priority, len(PRIORITY_ORDER)),
            e.id,
        )
    )
    return [
        {
            "epic": e,
            "requirement_count": len(e.requirements),
            "can_delete": not project.archived
            and not e.archived
            and not e.requirements,
        }
        for e in epics
    ]


def _can_delete_project(project: Project) -> bool:
    return not project.archived and not (
        project.epics or project.requirements or project.test_cases or project.sprints
    )


def _not_found(
    request: Request,
    db: Session,
    message: str,
    *,
    project: Project | None = None,
    back_url: str = "/ui/projects",
    back_label: str = "Projects & epics",
) -> HTMLResponse:
    return render(
        request,
        db,
        "not_found.html",
        section=SECTION,
        project=project or pick_project(db, None),
        status_code=404,
        message=message,
        back_url=back_url,
        back_label=back_label,
    )


@router.get("")
def list_page(
    request: Request,
    db: Db,
    project_id: str = "",
    q: str = "",
    include_archived: str = "",
) -> HTMLResponse:
    """FR-01 ... FR-04: list projects and the selected project's epics."""
    project = pick_project(db, parse_int(project_id))
    clean_q = q[:200].strip()
    show_archived = include_archived == "true"
    found = _list_projects(db, q=clean_q, include_archived=show_archived)
    has_any_projects = db.scalar(select(Project.id).limit(1)) is not None
    project_rows = [
        {
            "project": p,
            "open_epics": sum(1 for e in p.epics if not e.archived),
            "total_epics": len(p.epics),
            "created_at": as_utc(p.created_at),
        }
        for p in found
    ]
    show_archived_epics = show_archived or (project is not None and project.archived)
    epic_rows = _project_epics(db, project, include_archived=show_archived_epics)
    return render(
        request,
        db,
        "projects/list.html",
        section=SECTION,
        project=project,
        project_rows=project_rows,
        epic_rows=epic_rows,
        has_any_projects=has_any_projects,
        filters={"q": clean_q, "include_archived": show_archived},
        filtered=bool(clean_q),
    )


@router.get("/new")
def new_project_page(request: Request, db: Db, project_id: str = "") -> HTMLResponse:
    """FR-01: new project form."""
    return render(
        request,
        db,
        "projects/form.html",
        section=SECTION,
        project=pick_project(db, parse_int(project_id)),
        target=None,
        read_only=False,
    )


@router.get("/{project_id}")
def detail_page(
    project_id: str,
    request: Request,
    db: Db,
    include_archived: str = "",
) -> HTMLResponse:
    """FR-02 ... FR-04: project detail and its epics sorted by priority."""
    target = _find_project(db, project_id)
    if target is None:
        return _not_found(
            request, db, "This project does not exist. It may have been deleted."
        )
    show_archived = include_archived == "true"
    epic_rows = _project_epics(
        db, target, include_archived=show_archived or target.archived
    )
    return render(
        request,
        db,
        "projects/detail.html",
        section=SECTION,
        project=target,
        target=target,
        created_at=as_utc(target.created_at),
        epic_rows=epic_rows,
        include_archived=show_archived,
        can_delete=_can_delete_project(target),
        open_epics=sum(1 for e in target.epics if not e.archived),
        requirement_count=len(target.requirements),
    )


@router.get("/{project_id}/edit")
def edit_project_page(project_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-02: edit project form."""
    target = _find_project(db, project_id)
    if target is None:
        return _not_found(
            request, db, "This project does not exist. It may have been deleted."
        )
    return render(
        request,
        db,
        "projects/form.html",
        section=SECTION,
        project=target,
        target=target,
        read_only=target.archived,
    )


@router.get("/{project_id}/epics/new")
def new_epic_page(project_id: str, request: Request, db: Db) -> HTMLResponse:
    """FR-04: new epic form under a project."""
    target = _find_project(db, project_id)
    if target is None:
        return _not_found(
            request, db, "This project does not exist. It may have been deleted."
        )
    return render(
        request,
        db,
        "projects/epic_form.html",
        section=SECTION,
        project=target,
        target=target,
        epic=None,
        read_only=target.archived,
        priorities=list(Priority),
        can_delete=False,
    )


@router.get("/{project_id}/epics/{epic_id}/edit")
def edit_epic_page(
    project_id: str, epic_id: str, request: Request, db: Db
) -> HTMLResponse:
    """FR-04: edit epic form."""
    target = _find_project(db, project_id)
    if target is None:
        return _not_found(
            request, db, "This project does not exist. It may have been deleted."
        )
    epic = _find_epic(db, target.id, epic_id)
    if epic is None:
        return _not_found(
            request,
            db,
            "This epic does not exist. It may have been deleted.",
            project=target,
            back_url=f"/ui/projects/{target.id}",
            back_label=target.name,
        )
    read_only = target.archived or epic.archived
    return render(
        request,
        db,
        "projects/epic_form.html",
        section=SECTION,
        project=target,
        target=target,
        epic=epic,
        read_only=read_only,
        priorities=list(Priority),
        can_delete=not read_only and not epic.requirements,
    )
