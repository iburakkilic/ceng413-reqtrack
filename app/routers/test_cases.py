"""Test cases API (FR-09 ... FR-13).

- FR-09 create a test case (and list, show, edit, delete it)
- FR-10 link / unlink a test case to one or more requirements
- FR-11 add, edit and delete ordered test steps (action + expected result)
- FR-12 reorder test steps
- FR-13 copy a test case, including its steps and requirement links

A test case belongs to one project and gets a code per project: TC-001, TC-002, ...
Its status is derived from its latest run (app.tracking), never stored.

Archived projects are read-only: their test cases cannot be created, edited or
deleted (409), and they are hidden from the list unless include_archived=true.

A test case can only be linked to requirements of its own project (409), and not to
a requirement whose epic is archived (409: that requirement is read-only).

Steps are numbered 1, 2, 3, ... with no gaps: a new step goes to the end, and after a
delete the steps are numbered again. Changing steps after a run follows the status
rules: a new step has no result yet (the test case becomes in_progress). Reordering
keeps the results: they belong to a step, not to a position.

Test history is never deleted here (FR-24 shows it): a test case with at least one run
and a step with at least one recorded result cannot be deleted (409).

A copy gets a new code, the same preconditions, copies of the steps and the same
requirement links (except requirements whose epic is archived, which are read-only).
Runs are not copied, so a copy starts as not_run.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import (
    Project,
    Requirement,
    TestCase,
    TestRun,
    TestStep,
    test_case_requirements,
)
from app.status import CaseStatus
from app.tracking import current_case_status

# The file name starts with "test_", so pytest would try to collect it (and its
# TestCase... classes) as tests. This module holds no tests.
__test__ = False

CODE_PREFIX = "TC-"
# Two requests may pick the same next code at the same moment; the unique constraint
# (project_id, code) rejects the second one, which then retries with a fresh code.
CREATE_ATTEMPTS = 3
COPY_SUFFIX = " (copy)"

router = APIRouter(prefix="/test-cases", tags=["test cases"])

# A database session per request (see app.db.get_db).
Db = Annotated[Session, Depends(get_db)]


# ---------------------------------------------------------------- request bodies


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


Title = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_not_blank)]
Preconditions = Annotated[str, Field(max_length=5000)]


class TestCaseCreate(BaseModel):
    project_id: int
    title: Title
    preconditions: Preconditions = ""
    # FR-10: link requirements right away (the same rules as the link endpoint).
    requirement_ids: Annotated[list[int], Field(max_length=50)] = []


StepText = Annotated[
    str, Field(min_length=1, max_length=5000), AfterValidator(_not_blank)
]
ExpectedResult = Annotated[str, Field(max_length=5000)]


class StepCreate(BaseModel):
    """FR-11: a new step goes to the end of the list."""

    action: StepText
    expected_result: ExpectedResult = ""


class StepUpdate(BaseModel):
    """Partial update: only the fields that are sent change."""

    action: StepText | None = None
    expected_result: ExpectedResult | None = None


class StepOrder(BaseModel):
    """FR-12: every step id of the test case, once each, in the new order."""

    step_ids: Annotated[list[int], Field(max_length=500)]


class TestCaseCopy(BaseModel):
    """FR-13: the copy's title; without it, "<original title> (copy)"."""

    title: Title | None = None


class TestCaseUpdate(BaseModel):
    """Partial update: only the fields that are sent change."""

    title: Title | None = None
    preconditions: Preconditions | None = None


# ---------------------------------------------------------------- responses


class StepOut(BaseModel):
    id: int
    position: int
    action: str
    expected_result: str


class LinkedRequirementOut(BaseModel):
    id: int
    code: str
    title: str


class TestCaseOut(BaseModel):
    id: int
    code: str
    title: str
    preconditions: str
    project_id: int
    status: CaseStatus
    step_count: int
    requirement_ids: list[int]


class TestCaseDetailOut(TestCaseOut):
    steps: list[StepOut]
    requirements: list[LinkedRequirementOut]


def to_out(test_case: TestCase) -> TestCaseOut:
    return TestCaseOut(
        id=test_case.id,
        code=test_case.code,
        title=test_case.title,
        preconditions=test_case.preconditions,
        project_id=test_case.project_id,
        status=current_case_status(test_case),
        step_count=len(test_case.steps),
        requirement_ids=sorted(r.id for r in test_case.requirements),
    )


def to_detail(test_case: TestCase) -> TestCaseDetailOut:
    return TestCaseDetailOut(
        **to_out(test_case).model_dump(),
        steps=[
            StepOut(
                id=s.id,
                position=s.position,
                action=s.action,
                expected_result=s.expected_result,
            )
            # Sorted here: after a reorder the loaded list may still be in the old order.
            for s in sorted(test_case.steps, key=lambda s: (s.position, s.id))
        ],
        requirements=[
            LinkedRequirementOut(id=r.id, code=r.code, title=r.title)
            for r in sorted(test_case.requirements, key=lambda r: r.code)
        ],
    )


# ---------------------------------------------------------------- helpers

# Loads everything the output needs in a few queries instead of one per row.
LOADING = (
    selectinload(TestCase.project),
    selectinload(TestCase.steps),
    selectinload(TestCase.requirements),
    selectinload(TestCase.runs).selectinload(TestRun.step_results),
)


def next_code(db: Session, project_id: int) -> str:
    """TC-001, TC-002, ... numbered per project: highest number in use + 1.

    Counting rows would hand out a code that is still in use after a delete.
    """
    codes = db.scalars(select(TestCase.code).where(TestCase.project_id == project_id))
    numbers = [
        int(code.removeprefix(CODE_PREFIX))
        for code in codes
        if code.removeprefix(CODE_PREFIX).isdigit()
    ]
    return f"{CODE_PREFIX}{max(numbers, default=0) + 1:03d}"


def get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


def ensure_writable(project: Project) -> None:
    if project.archived:
        raise HTTPException(status_code=409, detail="project is archived (read-only)")


def get_linkable_requirement(
    db: Session, project_id: int, requirement_id: int
) -> Requirement:
    """FR-10: a requirement that a test case of this project may be linked to."""
    requirement = db.get(Requirement, requirement_id)
    if requirement is None:
        raise HTTPException(status_code=404, detail="requirement not found")
    if requirement.project_id != project_id:
        raise HTTPException(
            status_code=409, detail="requirement belongs to another project"
        )
    if requirement.epic.archived:
        raise HTTPException(
            status_code=409, detail="requirement's epic is archived (read-only)"
        )
    return requirement


def get_step_or_404(test_case: TestCase, step_id: int) -> TestStep:
    """A step of this test case; a step of another test case counts as not found."""
    step = next((s for s in test_case.steps if s.id == step_id), None)
    if step is None:
        raise HTTPException(status_code=404, detail="step not found")
    return step


def load_test_case(db: Session, test_case_id: int) -> TestCase:
    test_case = db.scalar(
        select(TestCase).where(TestCase.id == test_case_id).options(*LOADING)
    )
    if test_case is None:
        raise HTTPException(status_code=404, detail="test case not found")
    return test_case


def find_test_cases(
    db: Session,
    *,
    project_id: int | None = None,
    requirement_id: int | None = None,
    status: CaseStatus | None = None,
    q: str | None = None,
    include_archived: bool = False,
) -> list[TestCase]:
    """FR-09: the search behind both the JSON list and the HTML list."""
    stmt = (
        select(TestCase)
        .join(TestCase.project)
        .options(*LOADING)
        .order_by(TestCase.project_id, TestCase.id)
    )
    if not include_archived:
        stmt = stmt.where(Project.archived.is_(False))
    if project_id is not None:
        stmt = stmt.where(TestCase.project_id == project_id)
    if requirement_id is not None:
        stmt = stmt.where(
            TestCase.id.in_(
                select(test_case_requirements.c.test_case_id).where(
                    test_case_requirements.c.requirement_id == requirement_id
                )
            )
        )
    if q and q.strip():
        escaped = (
            q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        )
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                TestCase.code.ilike(pattern, escape="\\"),
                TestCase.title.ilike(pattern, escape="\\"),
                TestCase.preconditions.ilike(pattern, escape="\\"),
            )
        )
    found = list(db.scalars(stmt))
    # Status is derived from test runs, so it is filtered after it is computed.
    if status is not None:
        found = [tc for tc in found if current_case_status(tc) == status]
    return found


# ---------------------------------------------------------------- routes


@router.get("", response_model=list[TestCaseOut])
def list_test_cases(
    db: Db,
    project_id: int | None = None,
    requirement_id: int | None = None,
    status: CaseStatus | None = None,
    q: Annotated[
        str | None,
        Query(max_length=200, description="Text in code, title or preconditions"),
    ] = None,
    include_archived: bool = False,
) -> list[TestCaseOut]:
    """FR-09: every filter is optional; filters given together must all match."""
    found = find_test_cases(
        db,
        project_id=project_id,
        requirement_id=requirement_id,
        status=status,
        q=q,
        include_archived=include_archived,
    )
    return [to_out(tc) for tc in found]


@router.get("/{test_case_id}", response_model=TestCaseDetailOut)
def get_test_case(test_case_id: int, db: Db) -> TestCaseDetailOut:
    """The test case with its ordered steps and linked requirements."""
    return to_detail(load_test_case(db, test_case_id))


@router.post("", response_model=TestCaseDetailOut, status_code=201)
def create_test_case(body: TestCaseCreate, db: Db) -> TestCaseDetailOut:
    """FR-09."""
    for attempt in range(1, CREATE_ATTEMPTS + 1):
        project = get_project_or_404(db, body.project_id)
        ensure_writable(project)
        requirements = [
            get_linkable_requirement(db, project.id, requirement_id)
            for requirement_id in dict.fromkeys(body.requirement_ids)  # no duplicates
        ]
        test_case = TestCase(
            project_id=project.id,
            code=next_code(db, project.id),
            title=body.title,
            preconditions=body.preconditions,
            requirements=requirements,
        )
        db.add(test_case)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another request took this code first
            if attempt == CREATE_ATTEMPTS:
                raise
            continue
        return to_detail(load_test_case(db, test_case.id))
    raise AssertionError("unreachable")  # pragma: no cover


@router.patch("/{test_case_id}", response_model=TestCaseDetailOut)
def update_test_case(
    test_case_id: int, body: TestCaseUpdate, db: Db
) -> TestCaseDetailOut:
    """FR-09: edit the title and preconditions."""
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    if body.title is not None:
        test_case.title = body.title
    if body.preconditions is not None:
        test_case.preconditions = body.preconditions
    db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.delete("/{test_case_id}", status_code=204)
def delete_test_case(test_case_id: int, db: Db) -> Response:
    """FR-09: delete a test case that was never run, with its steps and links.

    A test case with runs cannot be deleted (409): its test history would be lost. A
    run counts as soon as it is started, even without results. The linked requirements
    stay; their status is computed again from the test cases that are left.
    """
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    if test_case.runs:
        raise HTTPException(
            status_code=409, detail="test case has runs; its history must be kept"
        )
    db.delete(test_case)
    db.commit()
    return Response(status_code=204)


@router.put(
    "/{test_case_id}/requirements/{requirement_id}",
    response_model=TestCaseDetailOut,
)
def link_requirement(
    test_case_id: int, requirement_id: int, db: Db
) -> TestCaseDetailOut:
    """FR-10: link a requirement. Linking it again changes nothing (idempotent)."""
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    requirement = get_linkable_requirement(db, test_case.project_id, requirement_id)
    if requirement not in test_case.requirements:
        test_case.requirements.append(requirement)
        db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.delete(
    "/{test_case_id}/requirements/{requirement_id}",
    response_model=TestCaseDetailOut,
)
def unlink_requirement(
    test_case_id: int, requirement_id: int, db: Db
) -> TestCaseDetailOut:
    """FR-10: unlink a requirement. Only the link goes; both objects stay.

    Unlinking a requirement that is not linked changes nothing (idempotent).
    """
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    requirement = next(
        (r for r in test_case.requirements if r.id == requirement_id), None
    )
    if requirement is None:
        if db.get(Requirement, requirement_id) is None:
            raise HTTPException(status_code=404, detail="requirement not found")
    else:
        if requirement.epic.archived:
            raise HTTPException(
                status_code=409, detail="requirement's epic is archived (read-only)"
            )
        test_case.requirements.remove(requirement)
        db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.post("/{test_case_id}/steps", response_model=TestCaseDetailOut, status_code=201)
def add_step(test_case_id: int, body: StepCreate, db: Db) -> TestCaseDetailOut:
    """FR-11: add a step at the end. Returns the test case with all its steps."""
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    test_case.steps.append(
        TestStep(
            position=len(test_case.steps) + 1,
            action=body.action,
            expected_result=body.expected_result,
        )
    )
    db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.patch("/{test_case_id}/steps/{step_id}", response_model=TestCaseDetailOut)
def update_step(
    test_case_id: int, step_id: int, body: StepUpdate, db: Db
) -> TestCaseDetailOut:
    """FR-11: edit the action and / or the expected result of a step."""
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    step = get_step_or_404(test_case, step_id)
    if body.action is not None:
        step.action = body.action
    if body.expected_result is not None:
        step.expected_result = body.expected_result
    db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.delete("/{test_case_id}/steps/{step_id}", response_model=TestCaseDetailOut)
def delete_step(test_case_id: int, step_id: int, db: Db) -> TestCaseDetailOut:
    """FR-11: delete a step and number the remaining steps 1, 2, 3, ... again.

    A step with a recorded result in any run cannot be deleted (409): the history would
    lose that result, and an old failed run could turn into a passed one.
    """
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    step = get_step_or_404(test_case, step_id)
    if any(step.id in run.results_by_step() for run in test_case.runs):
        raise HTTPException(
            status_code=409, detail="step has recorded results; they must be kept"
        )
    test_case.steps.remove(step)
    db.delete(step)
    for position, remaining in enumerate(test_case.steps, start=1):
        remaining.position = position
    db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.put("/{test_case_id}/steps/order", response_model=TestCaseDetailOut)
def reorder_steps(test_case_id: int, body: StepOrder, db: Db) -> TestCaseDetailOut:
    """FR-12: put the steps in the given order and number them 1, 2, 3, ...

    step_ids must hold every step of the test case exactly once (422 otherwise), so a
    step cannot be lost or doubled by a reorder.
    """
    test_case = load_test_case(db, test_case_id)
    ensure_writable(test_case.project)
    steps_by_id = {s.id: s for s in test_case.steps}
    if (
        len(body.step_ids) != len(steps_by_id)
        or set(body.step_ids) != steps_by_id.keys()
    ):
        raise HTTPException(
            status_code=422,
            detail="step_ids must list every step of the test case exactly once",
        )
    for position, step_id in enumerate(body.step_ids, start=1):
        steps_by_id[step_id].position = position
    db.commit()
    return to_detail(load_test_case(db, test_case_id))


@router.post("/{test_case_id}/copy", response_model=TestCaseDetailOut, status_code=201)
def copy_test_case(
    test_case_id: int, db: Db, body: TestCaseCopy | None = None
) -> TestCaseDetailOut:
    """FR-13: copy a test case with its steps and requirement links (not its runs)."""
    source = load_test_case(db, test_case_id)
    ensure_writable(source.project)
    title = (
        body.title
        if body and body.title
        else source.title[: 200 - len(COPY_SUFFIX)] + COPY_SUFFIX
    )
    for attempt in range(1, CREATE_ATTEMPTS + 1):
        copy = TestCase(
            project_id=source.project_id,
            code=next_code(db, source.project_id),
            title=title,
            preconditions=source.preconditions,
            steps=[
                TestStep(
                    position=position,
                    action=step.action,
                    expected_result=step.expected_result,
                )
                for position, step in enumerate(
                    sorted(source.steps, key=lambda s: (s.position, s.id)), start=1
                )
            ],
            requirements=[r for r in source.requirements if not r.epic.archived],
        )
        db.add(copy)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # another request took this code first
            if attempt == CREATE_ATTEMPTS:
                raise
            continue
        return to_detail(load_test_case(db, copy.id))
    raise AssertionError("unreachable")  # pragma: no cover
