"""Dashboard: the first page of the site, one look at the chosen project.

It only reads. Every number is computed from the stored data with the same status rules
as the other pages (app/status.py through app/tracking.py), so it can never disagree
with them, and it updates itself like the other pages (FR-23).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Sprint, SprintState, TestCase, TestRun
from app.routers.requirements import find_requirements
from app.routers.sprints import summarize
from app.routers.test_cases import find_test_cases
from app.status import CaseStatus, RequirementStatus
from app.tracking import current_case_status, current_requirement_status
from app.ui.common import parse_int, pick_project, render
from app.ui.runs import build_history_rows

router = APIRouter(prefix="/ui/dashboard", include_in_schema=False)
Db = Annotated[Session, Depends(get_db)]
SECTION = "dashboard"
RECENT_RUNS = 5


def percent(part: int, whole: int) -> int:
    """Whole percent, rounded down, so 99.6 % is never shown as 100 %."""
    return part * 100 // whole if whole else 0


@router.get("")
def dashboard_page(request: Request, db: Db, project_id: str = "") -> HTMLResponse:
    project = pick_project(db, parse_int(project_id))
    context: dict[str, object] = {}
    if project is not None:
        # The requirements of an archived project are shown once it is selected.
        requirements = find_requirements(
            db, project_id=project.id, include_archived=project.archived
        )
        requirement_rows = [
            {"requirement": r, "status": current_requirement_status(r)}
            for r in requirements
        ]
        test_cases = find_test_cases(db, project_id=project.id, include_archived=True)
        case_statuses = [current_case_status(tc) for tc in test_cases]
        requirement_statuses = [row["status"] for row in requirement_rows]

        sprints = list(
            db.scalars(
                select(Sprint)
                .where(Sprint.project_id == project.id)
                .options(selectinload(Sprint.requirements))
                .order_by(Sprint.id)
            )
        )
        active = [s for s in sprints if s.state == SprintState.ACTIVE]
        recent = db.scalars(
            select(TestRun)
            .join(TestRun.test_case)
            .where(TestCase.project_id == project.id)
            .options(
                selectinload(TestRun.test_case).selectinload(TestCase.steps),
                selectinload(TestRun.step_results),
            )
            .order_by(TestRun.started_at.desc(), TestRun.id.desc())
            .limit(RECENT_RUNS)
        )
        verified = requirement_statuses.count(RequirementStatus.VERIFIED)
        context = {
            "requirement_counts": {
                s: requirement_statuses.count(s) for s in RequirementStatus
            },
            "requirement_total": len(requirement_rows),
            "verified_percent": percent(verified, len(requirement_rows)),
            "case_counts": {s: case_statuses.count(s) for s in CaseStatus},
            "case_total": len(test_cases),
            "sprint_total": len(sprints),
            "active_sprints": [
                {"sprint": s, "progress": summarize(s).progress} for s in active
            ],
            "failed": [
                row
                for row in requirement_rows
                if row["status"] == RequirementStatus.FAILED
            ],
            "untested": [
                row for row in requirement_rows if not row["requirement"].test_cases
            ],
            "recent_runs": build_history_rows(
                db, [(run.test_case, run) for run in recent]
            ),
        }
    return render(
        request,
        db,
        "dashboard/index.html",
        section=SECTION,
        project=project,
        **context,
    )
