"""The core logic of ReqTrack: how step results become statuses (TermProject slide 6).

Pure functions only: no database, no web. That keeps them easy to unit test.
Statuses are always computed from results, never stored in the database.

Rules
- Test case:   any step failed -> failed;  all steps passed -> passed.
- Requirement: any linked test failed -> failed;  all linked tests passed -> verified;
               otherwise (no tests, or some not run yet) -> waiting.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from enum import StrEnum


class StepOutcome(StrEnum):
    """Result QA records for one step in one test run."""

    PASSED = "passed"
    FAILED = "failed"


class CaseStatus(StrEnum):
    """Derived status of a test case (from its latest run)."""

    NOT_RUN = "not_run"
    IN_PROGRESS = "in_progress"  # a run exists but not every step has a result yet
    PASSED = "passed"
    FAILED = "failed"


class RequirementStatus(StrEnum):
    """Derived status of a requirement (from its linked test cases)."""

    WAITING = "waiting"
    FAILED = "failed"
    VERIFIED = "verified"


def case_status(
    step_ids: Iterable[int],
    latest_run_results: Mapping[int, StepOutcome] | None,
) -> CaseStatus:
    """Status of one test case.

    step_ids: ids of the test case's current steps.
    latest_run_results: {step_id: outcome} of the latest run, or None if it never ran.
    """
    if latest_run_results is None:
        return CaseStatus.NOT_RUN
    if StepOutcome.FAILED in latest_run_results.values():
        return CaseStatus.FAILED
    steps = set(step_ids)
    if steps and all(latest_run_results.get(s) == StepOutcome.PASSED for s in steps):
        return CaseStatus.PASSED
    # Some steps have no result yet, or the test case has no steps at all.
    return CaseStatus.IN_PROGRESS


def requirement_status(case_statuses: Iterable[CaseStatus]) -> RequirementStatus:
    """Status of one requirement from the statuses of its linked test cases."""
    statuses = list(case_statuses)
    if CaseStatus.FAILED in statuses:
        return RequirementStatus.FAILED
    if statuses and all(s == CaseStatus.PASSED for s in statuses):
        return RequirementStatus.VERIFIED
    return RequirementStatus.WAITING


def count_by_status(
    statuses: Iterable[RequirementStatus],
) -> dict[RequirementStatus, int]:
    """Count requirements per status, e.g. for sprint progress and the sprint board."""
    counts = Counter(statuses)
    return {status: counts.get(status, 0) for status in RequirementStatus}
