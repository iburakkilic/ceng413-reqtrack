"""Test runs list, run detail and history pages (FR-18, FR-19 and FR-24)."""

from collections.abc import Iterable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Sprint, SprintState, TestCase, TestRun
from app.routers.requirements import as_utc
from app.routers.runs import find_runs, load_run, to_out
from app.status import CaseStatus, case_status
from app.ui.common import parse_choice, parse_int, pick_project, render

router = APIRouter(prefix="/ui/runs", include_in_schema=False)
Db = Annotated[Session, Depends(get_db)]
SECTION = "runs"
# A run is never "not run": it has started, so it is in progress, passed or failed.
RUN_STATUSES = [CaseStatus.IN_PROGRESS, CaseStatus.PASSED, CaseStatus.FAILED]


def build_history_rows(
    db: Session, rows: Iterable[tuple[TestCase, TestRun]]
) -> list[dict[str, object]]:
    ordered = sorted(
        rows, key=lambda pair: (pair[1].started_at, pair[1].id), reverse=True
    )
    sprint_ids = {run.sprint_id for _, run in ordered if run.sprint_id is not None}
    sprints = (
        {
            sprint.id: sprint
            for sprint in db.scalars(select(Sprint).where(Sprint.id.in_(sprint_ids)))
        }
        if sprint_ids
        else {}
    )
    return [
        {
            "run": run,
            "test_case": test_case,
            "started_at": as_utc(run.started_at),
            "status": case_status(
                [step.id for step in test_case.steps], run.results_by_step()
            ),
            "sprint": sprints.get(run.sprint_id),
        }
        for test_case, run in ordered
    ]


def find_run(db: Session, run_id: str) -> TestRun | None:
    number = parse_int(run_id)
    if number is None:
        return None
    try:
        return load_run(db, number)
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
        message="This test run does not exist.",
        back_url="/ui/runs",
        back_label="Test runs",
    )


@router.get("")
def list_page(
    request: Request,
    db: Db,
    project_id: str = "",
    sprint_id: str = "",
    test_case_id: str = "",
    status: str = "",
    q: str = "",
) -> HTMLResponse:
    """FR-24: every run of the project, newest first. Filters are plain text here,
    because an empty choice in a form sends "".
    """
    project = pick_project(db, parse_int(project_id))
    chosen_status = parse_choice(CaseStatus, status)
    filters = {
        "sprint_id": parse_int(sprint_id),
        "test_case_id": parse_int(test_case_id),
        "status": chosen_status if chosen_status in RUN_STATUSES else None,
        "q": q[:200].strip(),
    }
    rows: list[dict[str, object]] = []
    sprints: list[Sprint] = []
    test_cases: list[TestCase] = []
    if project is not None:
        runs = find_runs(db, project_id=project.id, **filters)
        rows = build_history_rows(db, [(run.test_case, run) for run in runs])
        sprints = list(
            db.scalars(
                select(Sprint)
                .where(Sprint.project_id == project.id)
                .order_by(Sprint.id)
            )
        )
        test_cases = list(
            db.scalars(
                select(TestCase)
                .where(TestCase.project_id == project.id)
                .order_by(TestCase.id)
            )
        )
    statuses = [row["status"] for row in rows]
    return render(
        request,
        db,
        "runs/list.html",
        section=SECTION,
        project=project,
        rows=rows,
        counts={s: statuses.count(s) for s in RUN_STATUSES},
        filters=filters,
        filtered=any(filters.values()),
        sprints=sprints,
        test_cases=test_cases,
        statuses=RUN_STATUSES,
    )


@router.get("/{run_id}")
def detail_page(run_id: str, request: Request, db: Db) -> HTMLResponse:
    run = find_run(db, run_id)
    if run is None:
        return not_found(request, db)

    sprint = db.get(Sprint, run.sprint_id) if run.sprint_id is not None else None
    read_only = run.test_case.project.archived or bool(
        sprint and sprint.state == SprintState.CLOSED
    )
    return render(
        request,
        db,
        "runs/detail.html",
        section=SECTION,
        project=run.test_case.project,
        run=run,
        run_view=to_out(run),
        sprint=sprint,
        read_only=read_only,
    )
