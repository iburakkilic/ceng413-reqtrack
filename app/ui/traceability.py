"""Traceability page: epic → requirement → test case → step → result, on one page.

The chain of the course slides, read from the stored data. For every requirement it shows
its linked test cases, and for every test case the result of each step in its latest
run. It also lists the gaps: requirements that no test proves and test cases that prove
no requirement. It only reads, uses the same status rules as the other pages
(app/tracking.py) and updates itself (FR-23).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Requirement, TestCase
from app.routers.requirements import as_utc, find_requirements
from app.routers.test_cases import find_test_cases
from app.status import RequirementStatus
from app.tracking import current_case_status, current_requirement_status, latest_run
from app.ui.common import parse_choice, parse_int, pick_project, render

router = APIRouter(prefix="/ui/traceability", include_in_schema=False)
Db = Annotated[Session, Depends(get_db)]
SECTION = "traceability"


def case_trace(test_case: TestCase) -> dict[str, object]:
    """A test case with the result of each step in its latest run (None: no result)."""
    run = latest_run(test_case)
    results = run.results_by_step() if run else {}
    steps = sorted(test_case.steps, key=lambda step: (step.position, step.id))
    return {
        "test_case": test_case,
        "status": current_case_status(test_case),
        "run": run,
        "run_at": as_utc(run.started_at) if run else None,
        "steps": [{"step": step, "result": results.get(step.id)} for step in steps],
    }


def requirement_trace(requirement: Requirement) -> dict[str, object]:
    cases = sorted(requirement.test_cases, key=lambda tc: tc.id)
    return {
        "requirement": requirement,
        "status": current_requirement_status(requirement),
        "cases": [case_trace(tc) for tc in cases],
    }


@router.get("")
def traceability_page(
    request: Request,
    db: Db,
    project_id: str = "",
    epic_id: str = "",
    status: str = "",
    gaps: str = "",
) -> HTMLResponse:
    """Filters are plain text here, because an empty choice in a form sends ""."""
    project = pick_project(db, parse_int(project_id))
    filters = {
        "epic_id": parse_int(epic_id),
        "status": parse_choice(RequirementStatus, status),
        "gaps": gaps == "true",
    }
    context: dict[str, object] = {}
    if project is not None:
        # The requirements of an archived project are shown once it is selected.
        all_requirements = find_requirements(
            db, project_id=project.id, include_archived=project.archived
        )
        traces = [requirement_trace(r) for r in all_requirements]
        tested = [t for t in traces if t["cases"]]
        epics = sorted(
            {t["requirement"].epic for t in traces},
            key=lambda epic: (epic.title.lower(), epic.id),
        )

        shown = traces
        if filters["epic_id"] is not None:
            shown = [t for t in shown if t["requirement"].epic_id == filters["epic_id"]]
        if filters["status"] is not None:
            shown = [t for t in shown if t["status"] == filters["status"]]
        if filters["gaps"]:
            shown = [t for t in shown if not t["cases"]]
        groups = [
            {
                "epic": epic,
                "traces": [t for t in shown if t["requirement"].epic == epic],
            }
            for epic in epics
        ]

        unlinked = [
            case_trace(tc)
            for tc in find_test_cases(db, project_id=project.id, include_archived=True)
            if not tc.requirements
        ]
        context = {
            "groups": [group for group in groups if group["traces"]],
            "epics": epics,
            "requirement_total": len(traces),
            "tested_total": len(tested),
            "coverage_percent": len(tested) * 100 // len(traces) if traces else 0,
            "unlinked": unlinked,
            "shown_total": len(shown),
        }
    return render(
        request,
        db,
        "traceability/index.html",
        section=SECTION,
        project=project,
        filters=filters,
        filtered=any(filters.values()),
        statuses=list(RequirementStatus),
        **context,
    )
