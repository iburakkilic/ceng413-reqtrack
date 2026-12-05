"""Current (derived) status of database objects.

Glue between app.models (what is stored) and app.status (the pure rules).
Statuses are never stored: they are computed from the latest test runs every time.
"""

from app.models import Requirement, TestCase, TestRun
from app.status import CaseStatus, RequirementStatus, case_status, requirement_status


def latest_run(test_case: TestCase) -> TestRun | None:
    """The most recent run of a test case, or None if it never ran."""
    return max(test_case.runs, key=lambda r: (r.started_at, r.id), default=None)


def current_case_status(test_case: TestCase) -> CaseStatus:
    run = latest_run(test_case)
    results = run.results_by_step() if run else None
    return case_status([step.id for step in test_case.steps], results)


def current_requirement_status(requirement: Requirement) -> RequirementStatus:
    return requirement_status(current_case_status(tc) for tc in requirement.test_cases)
