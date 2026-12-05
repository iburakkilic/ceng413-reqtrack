"""Unit tests for the status rules (TermProject slide 6: "These rules are your best unit tests")."""

import pytest

from app.status import (
    CaseStatus,
    RequirementStatus,
    StepOutcome,
    case_status,
    count_by_status,
    requirement_status,
)

P = StepOutcome.PASSED
F = StepOutcome.FAILED

# ---------------------------------------------------------------- test case status


def test_case_never_run_is_not_run():
    assert case_status([1, 2, 3], None) == CaseStatus.NOT_RUN


def test_case_all_steps_passed_is_passed():
    assert case_status([1, 2, 3], {1: P, 2: P, 3: P}) == CaseStatus.PASSED


def test_case_any_step_failed_is_failed():
    assert case_status([1, 2, 3], {1: P, 2: F, 3: P}) == CaseStatus.FAILED


def test_case_failed_step_wins_even_if_other_steps_have_no_result():
    assert case_status([1, 2, 3], {1: F}) == CaseStatus.FAILED


def test_case_some_steps_without_result_is_in_progress():
    assert case_status([1, 2, 3], {1: P, 2: P}) == CaseStatus.IN_PROGRESS


def test_case_run_started_but_no_results_yet_is_in_progress():
    assert case_status([1, 2], {}) == CaseStatus.IN_PROGRESS


def test_case_without_steps_cannot_pass():
    assert case_status([], {}) == CaseStatus.IN_PROGRESS


def test_case_step_ids_can_be_any_iterable():
    assert case_status((s for s in [1, 2]), {1: P, 2: P}) == CaseStatus.PASSED


# ---------------------------------------------------------------- requirement status


def test_requirement_without_tests_is_waiting():
    assert requirement_status([]) == RequirementStatus.WAITING


def test_requirement_all_tests_passed_is_verified():
    statuses = [CaseStatus.PASSED, CaseStatus.PASSED]
    assert requirement_status(statuses) == RequirementStatus.VERIFIED


def test_requirement_any_test_failed_is_failed():
    statuses = [CaseStatus.PASSED, CaseStatus.FAILED, CaseStatus.PASSED]
    assert requirement_status(statuses) == RequirementStatus.FAILED


def test_requirement_failed_wins_over_not_run():
    statuses = [CaseStatus.NOT_RUN, CaseStatus.FAILED]
    assert requirement_status(statuses) == RequirementStatus.FAILED


@pytest.mark.parametrize(
    "statuses",
    [
        [CaseStatus.PASSED, CaseStatus.NOT_RUN],
        [CaseStatus.PASSED, CaseStatus.IN_PROGRESS],
        [CaseStatus.NOT_RUN],
    ],
)
def test_requirement_with_tests_not_run_yet_is_waiting(statuses):
    assert requirement_status(statuses) == RequirementStatus.WAITING


def test_requirement_status_accepts_a_generator():
    assert (
        requirement_status(s for s in [CaseStatus.PASSED]) == RequirementStatus.VERIFIED
    )


# ---------------------------------------------------------------- counting


def test_count_by_status_includes_zero_counts():
    counts = count_by_status([RequirementStatus.FAILED, RequirementStatus.FAILED])
    assert counts == {
        RequirementStatus.WAITING: 0,
        RequirementStatus.FAILED: 2,
        RequirementStatus.VERIFIED: 0,
    }


def test_status_values_are_plain_strings_for_json():
    assert CaseStatus.PASSED == "passed"
    assert RequirementStatus.VERIFIED == "verified"
