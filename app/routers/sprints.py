"""Sprint planning API."""

from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Project, Sprint, SprintState

router = APIRouter(prefix="/sprints", tags=["sprints"])
Db = Annotated[Session, Depends(get_db)]


class SprintCreate(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=200)
    goal: str
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        return self


class SprintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    goal: str
    start_date: date | None
    end_date: date | None
    state: SprintState


@router.post("", response_model=SprintOut, status_code=201)
def create_sprint(body: SprintCreate, db: Db) -> SprintOut:
    project = db.get(Project, body.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if project.archived:
        raise HTTPException(status_code=409, detail="archived project is read-only")

    sprint = Sprint(**body.model_dump(), state=SprintState.PLANNED.value)
    db.add(sprint)
    db.commit()
    db.refresh(sprint)
    return SprintOut.model_validate(sprint)
