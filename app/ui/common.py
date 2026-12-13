"""Shared by every HTML page: the layout, the menu and the project selector.

To add pages for a block:
1. create app/ui/<block>.py with an APIRouter (prefix "/ui/<block>") and register it
   in main.py;
2. create templates in app/templates/<block>/ that start with {% extends "base.html" %};
3. set the path of the block in MENU below, so its menu entry becomes a link.

Pages only read from the database. Saving and deleting go through the JSON API, called
by the JavaScript in app/static, so every rule is written once (in app/routers).
"""

import hashlib
from enum import StrEnum
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import i18n
from app.models import Project
from app.ui import theme as themes

APP_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_DIR / "static"

# (key, label, path). A block without pages yet has the path None.
MENU: list[tuple[str, str, str | None]] = [
    ("dashboard", "Dashboard", "/ui/dashboard"),
    ("projects", "Projects & epics", "/ui/projects"),
    ("requirements", "Requirements", "/ui/requirements"),
    ("test-cases", "Test cases", "/ui/test-cases"),
    ("runs", "Test runs", "/ui/runs"),
    ("sprints", "Sprints", "/ui/sprints"),
    ("board", "Sprint board", "/ui/board"),
    ("traceability", "Traceability", "/ui/traceability"),
]


def _static_version() -> str:
    """Changes when a CSS or JS file changes, so browsers never use an old copy."""
    digest = hashlib.sha256()
    for path in sorted(STATIC_DIR.iterdir()):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


templates = Jinja2Templates(directory=APP_DIR / "templates")
templates.env.globals["menu"] = MENU
templates.env.globals["static_version"] = _static_version()
templates.env.globals["_"] = i18n.gettext
templates.env.globals["_n"] = i18n.ngettext
templates.env.globals["short_date"] = i18n.short_date
templates.env.globals["languages"] = i18n.LANGUAGES


def pick_project(db: Session, project_id: int | None) -> Project | None:
    """The project chosen in the top bar; without a (valid) choice, the first one."""
    if project_id is not None:
        project = db.get(Project, project_id)
        if project is not None:
            return project
    return db.scalar(
        select(Project).where(Project.archived.is_(False)).order_by(Project.id).limit(1)
    )


def render(
    request: Request,
    db: Session,
    template: str,
    *,
    section: str,
    project: Project | None,
    status_code: int = 200,
    **context: Any,
) -> HTMLResponse:
    """Render a page inside the shared layout. section is a key of MENU."""
    projects = list(
        db.scalars(
            select(Project).where(Project.archived.is_(False)).order_by(Project.name)
        )
    )
    if project is not None and project not in projects:
        projects.append(project)  # an archived project that is being viewed
    lang = i18n.pick(request.cookies.get(i18n.COOKIE))
    # The page is rendered right here, so the language is set only while it renders.
    token = i18n.current.set(lang)
    try:
        return templates.TemplateResponse(
            request,
            template,
            {
                "section": section,
                "project": project,
                "projects": projects,
                "lang": lang,
                "theme": themes.pick(request.cookies.get(themes.COOKIE)),
                **context,
            },
            status_code=status_code,
            headers={"Cache-Control": "no-store"},
        )
    finally:
        i18n.current.reset(token)


def parse_int(value: str) -> int | None:
    """A number from the address bar; "" (no choice) and nonsense become None."""
    # Up to 9 digits always fit in a Postgres integer.
    if value.isascii() and value.isdigit() and len(value) < 10:
        return int(value)
    return None


def parse_choice[E: StrEnum](choices: type[E], value: str) -> E | None:
    """An enum value from the address bar; "" and unknown values become None."""
    return choices(value) if value in list(choices) else None
