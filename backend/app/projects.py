from collections.abc import Iterator
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.auth import CurrentUser, User
from app.config import get_settings

router = APIRouter(prefix="/api/v1", tags=["Projects"])


class CreateName(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")


class Organization(BaseModel):
    id: UUID
    name: str
    role: Literal["owner", "admin", "qs_editor", "viewer"]


class Project(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    created_at: datetime


@lru_cache
def project_engine() -> Engine:
    url = get_settings().project_database_url
    if not url or make_url(url).username != "constructiq_api":
        raise HTTPException(503, "Project storage is not configured.")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 4})


def transaction(user: CurrentUser) -> Iterator[Connection]:
    try:
        with project_engine().begin() as db:
            # LOCAL scope clears the identity before this connection returns to the pool.
            identity = db.scalar(
                text("""
                    SELECT set_config('constructiq.user_id', CAST(:uid AS text), true)
                    WHERE constructiq.session_active(CAST(:uid AS uuid), :sid)
                """),
                {"uid": user.id, "sid": user.session_id},
            )
            if not identity:
                raise HTTPException(401, "Session ended. Sign in again.")
            yield db
    except OperationalError as exc:
        raise HTTPException(503, "Project storage unavailable.") from exc


Database = Annotated[Connection, Depends(transaction, scope="function")]

# Both tables are filtered by the transaction's user through row-level security.
ORGANIZATIONS = """
    SELECT o.id, o.name, m.role
    FROM constructiq.organizations o
    JOIN constructiq.organization_members m ON m.organization_id = o.id
"""


def membership(db: Connection, organization_id: UUID) -> Organization:
    row = (
        db.execute(text(ORGANIZATIONS + " WHERE o.id = :id"), {"id": organization_id})
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Organization not found.")
    return Organization.model_validate(row)


@router.get("/users/me")
def current_user(user: CurrentUser, db: Database) -> User:
    return user


@router.get("/organizations")
def organizations(db: Database) -> list[Organization]:
    rows = db.execute(text(ORGANIZATIONS + " ORDER BY o.name, o.id")).mappings()
    return [Organization.model_validate(row) for row in rows]


@router.post("/organizations", status_code=201)
def create_organization(data: CreateName, db: Database) -> Organization:
    org_id = db.scalar(text("SELECT constructiq.create_organization(:name)"), {"name": data.name})
    return membership(db, org_id)


@router.get("/organizations/{organization_id}/projects")
def projects(organization_id: UUID, db: Database) -> list[Project]:
    membership(db, organization_id)
    rows = db.execute(
        text("""
        SELECT id, organization_id, name, created_at FROM constructiq.projects
        WHERE organization_id = :org ORDER BY created_at DESC, id
    """),
        {"org": organization_id},
    ).mappings()
    return [Project.model_validate(row) for row in rows]


@router.post("/organizations/{organization_id}/projects", status_code=201)
def create_project(organization_id: UUID, data: CreateName, db: Database) -> Project:
    if membership(db, organization_id).role == "viewer":
        raise HTTPException(403, "Viewers cannot create projects.")
    row = (
        db.execute(
            text("""
        INSERT INTO constructiq.projects(organization_id, name) VALUES (:org, :name)
        RETURNING id, organization_id, name, created_at
    """),
            {"org": organization_id, "name": data.name},
        )
        .mappings()
        .one()
    )
    return Project.model_validate(row)


@router.get("/projects/{project_id}")
def open_project(project_id: UUID, db: Database) -> Project:
    row = (
        db.execute(
            text("""
        SELECT id, organization_id, name, created_at FROM constructiq.projects WHERE id = :id
    """),
            {"id": project_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Project not found.")
    return Project.model_validate(row)
