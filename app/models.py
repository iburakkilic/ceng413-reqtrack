"""Database tables (SQLAlchemy 2).

Traceability chain:  Project -> Epic -> Requirement -> TestCase -> TestStep -> StepResult
A TestRun is one execution of a TestCase; it holds one StepResult per step.

Classes whose name starts with "Test" set __test__ = False so pytest does not try to
collect them as test classes.
"""

from datetime import UTC, date, datetime
from enum import StrEnum

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.status import StepOutcome


def utcnow() -> datetime:
    return datetime.now(UTC)


class Priority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SprintState(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    CLOSED = "closed"


# Many-to-many link tables
test_case_requirements = Table(
    "test_case_requirements",
    Base.metadata,
    Column(
        "test_case_id",
        ForeignKey("test_cases.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "requirement_id",
        ForeignKey("requirements.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

sprint_requirements = Table(
    "sprint_requirements",
    Base.metadata,
    Column("sprint_id", ForeignKey("sprints.id", ondelete="CASCADE"), primary_key=True),
    Column(
        "requirement_id",
        ForeignKey("requirements.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    epics: Mapped[list["Epic"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    requirements: Mapped[list["Requirement"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    test_cases: Mapped[list["TestCase"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    sprints: Mapped[list["Sprint"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class Epic(Base):
    __tablename__ = "epics"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default=Priority.MEDIUM.value)
    archived: Mapped[bool] = mapped_column(default=False)

    project: Mapped[Project] = relationship(back_populates="epics")
    requirements: Mapped[list["Requirement"]] = relationship(back_populates="epic")


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("project_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # project_id is stored too (not only via epic) so codes can be unique per project.
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    epic_id: Mapped[int] = mapped_column(ForeignKey("epics.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(20))  # e.g. REQ-001
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[str] = mapped_column(String(20), default=Priority.MEDIUM.value)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    project: Mapped[Project] = relationship(back_populates="requirements")
    epic: Mapped[Epic] = relationship(back_populates="requirements")
    acceptance_criteria: Mapped[list["AcceptanceCriterion"]] = relationship(
        back_populates="requirement",
        cascade="all, delete-orphan",
        order_by="AcceptanceCriterion.position",
    )
    test_cases: Mapped[list["TestCase"]] = relationship(
        secondary=test_case_requirements, back_populates="requirements"
    )
    sprints: Mapped[list["Sprint"]] = relationship(
        secondary=sprint_requirements, back_populates="requirements"
    )


class AcceptanceCriterion(Base):
    __tablename__ = "acceptance_criteria"

    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[int] = mapped_column(
        ForeignKey("requirements.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(default=1)
    text: Mapped[str] = mapped_column(Text)

    requirement: Mapped[Requirement] = relationship(
        back_populates="acceptance_criteria"
    )


class TestCase(Base):
    __tablename__ = "test_cases"
    __table_args__ = (UniqueConstraint("project_id", "code"),)
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    code: Mapped[str] = mapped_column(String(20))  # e.g. TC-001
    title: Mapped[str] = mapped_column(String(200))
    preconditions: Mapped[str] = mapped_column(Text, default="")

    project: Mapped[Project] = relationship(back_populates="test_cases")
    requirements: Mapped[list[Requirement]] = relationship(
        secondary=test_case_requirements, back_populates="test_cases"
    )
    steps: Mapped[list["TestStep"]] = relationship(
        back_populates="test_case",
        cascade="all, delete-orphan",
        order_by="TestStep.position",
    )
    runs: Mapped[list["TestRun"]] = relationship(
        back_populates="test_case",
        cascade="all, delete-orphan",
        order_by="TestRun.started_at",
    )


class TestStep(Base):
    __tablename__ = "test_steps"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    test_case_id: Mapped[int] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(default=1)
    action: Mapped[str] = mapped_column(Text)
    expected_result: Mapped[str] = mapped_column(Text, default="")

    test_case: Mapped[TestCase] = relationship(back_populates="steps")


class Sprint(Base):
    __tablename__ = "sprints"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    goal: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date | None] = mapped_column(default=None)
    end_date: Mapped[date | None] = mapped_column(default=None)
    state: Mapped[str] = mapped_column(String(20), default=SprintState.PLANNED.value)

    project: Mapped[Project] = relationship(back_populates="sprints")
    requirements: Mapped[list[Requirement]] = relationship(
        secondary=sprint_requirements, back_populates="sprints"
    )


class TestRun(Base):
    __tablename__ = "test_runs"
    __test__ = False

    id: Mapped[int] = mapped_column(primary_key=True)
    test_case_id: Mapped[int] = mapped_column(
        ForeignKey("test_cases.id", ondelete="CASCADE")
    )
    sprint_id: Mapped[int | None] = mapped_column(
        ForeignKey("sprints.id", ondelete="SET NULL"), default=None
    )
    executed_by: Mapped[str] = mapped_column(String(200), default="")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )

    test_case: Mapped[TestCase] = relationship(back_populates="runs")
    step_results: Mapped[list["StepResult"]] = relationship(
        back_populates="test_run", cascade="all, delete-orphan"
    )

    def results_by_step(self) -> dict[int, StepOutcome]:
        """{step_id: outcome}, the shape app.status.case_status() expects."""
        return {r.test_step_id: StepOutcome(r.result) for r in self.step_results}


class StepResult(Base):
    __tablename__ = "step_results"
    __table_args__ = (UniqueConstraint("test_run_id", "test_step_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    test_run_id: Mapped[int] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE")
    )
    test_step_id: Mapped[int] = mapped_column(
        ForeignKey("test_steps.id", ondelete="CASCADE")
    )
    result: Mapped[str] = mapped_column(String(10))  # a StepOutcome value
    actual_result: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")

    test_run: Mapped[TestRun] = relationship(back_populates="step_results")
