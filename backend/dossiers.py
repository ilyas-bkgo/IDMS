"""Create dossiers and assign access without exposing their document contents."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert

import audit
from auth import CurrentUser, require_user
from models import AuditLog, Department, Document, Dossier, DossierMember, User, UserDepartment
from permissions import can_manage_department, dossier_member, is_admin, visible_documents
from storage import can_upload_to, database

router = APIRouter(prefix="/api/dossiers")
SignedInUser = Annotated[CurrentUser, Depends(require_user)]
NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CreateDossier(BaseModel):
    reference: NonemptyText
    title: NonemptyText
    department_id: int


DossierStatus = Literal["open", "closed"]


class DossierRecord(CreateDossier):
    id: int
    created_by: int
    created_at: datetime
    status: DossierStatus


def require_manageable_dossier(db, dossier_id: int, user: CurrentUser) -> Dossier:
    # Managing a dossier follows department authority. Reading its PDFs
    # remains a separate check against explicit dossier membership.
    dossier = db.scalar(select(Dossier).where(
        Dossier.id == dossier_id, can_manage_department(user, Dossier.department_id),
    ))
    if dossier is None:
        raise HTTPException(404, "Dossier not found.")
    return dossier


def dossier_upload_department(dossier_id: int, user: CurrentUser) -> int:
    with database() as db:
        return require_manageable_dossier(db, dossier_id, user).department_id


def require_visible_dossier(dossier_id: int, user: CurrentUser) -> None:
    with database() as db:
        if db.scalar(select(Dossier.id).where(Dossier.id == dossier_id, dossier_access(user))) is None:
            raise HTTPException(404, "Dossier not found.")


def dossier_access(user: CurrentUser):
    return or_(can_manage_department(user, Dossier.department_id), dossier_member(user, Dossier.id))


class DossierSummary(DossierRecord):
    department_name: str
    can_manage: bool
    document_count: int
    last_activity: datetime


class DossierPerson(BaseModel):
    id: int
    name: str
    is_member: bool
    is_active: bool


@router.get("")
def list_dossiers(user: SignedInUser) -> list[DossierSummary]:
    manage = can_manage_department(user, Dossier.department_id)
    documents = select(func.count(Document.id)).where(
        Document.dossier_id == Dossier.id, Document.id.in_(visible_documents(user)),
    ).scalar_subquery()
    uploads = select(func.max(Document.created_at)).where(
        Document.dossier_id == Dossier.id, Document.id.in_(visible_documents(user)),
    ).scalar_subquery()
    activity = select(func.max(AuditLog.created_at)).where(
        AuditLog.dossier_id == Dossier.id,
        or_(
            AuditLog.action == "dossier_status_change",
            and_(manage, AuditLog.action.in_(("dossier_member_add", "dossier_member_remove"))),
            and_(
                or_(is_admin(user), dossier_member(user, Dossier.id)),
                AuditLog.action.in_(("document_upload", "document_delete", "document_reprocess")),
            ),
        ),
    ).scalar_subquery()
    statement = (
        select(Dossier, Department.name, manage, documents, func.greatest(Dossier.created_at, uploads, activity))
        .join(Department).where(dossier_access(user))
        .order_by(Dossier.reference, Dossier.id)
    )
    with database() as db:
        return [
            DossierSummary(
                **DossierRecord.model_validate(dossier, from_attributes=True).model_dump(),
                department_name=department, can_manage=can_manage, document_count=count, last_activity=latest,
            )
            for dossier, department, can_manage, count, latest in db.execute(statement)
        ]


def eligible_dossier_member(dossier: Dossier, actor: CurrentUser):
    if is_admin(actor):
        return User.is_active
    in_department = select(UserDepartment.user_id).where(
        UserDepartment.department_id == dossier.department_id, UserDepartment.user_id == User.id,
    ).exists()
    return and_(User.is_active, in_department)


@router.get("/{dossier_id}/people")
def list_dossier_people(dossier_id: int, user: SignedInUser) -> list[DossierPerson]:
    with database() as db:
        dossier = require_manageable_dossier(db, dossier_id, user)
        assigned = select(DossierMember.user_id).where(
            DossierMember.dossier_id == dossier_id, DossierMember.user_id == User.id,
        ).exists()
        eligible = eligible_dossier_member(dossier, user)
        statement = select(User.id, User.name, assigned.label("is_member"), User.is_active).where(
            or_(assigned, eligible),
        ).order_by(User.name, User.id)
        return [DossierPerson.model_validate(row) for row in db.execute(statement).mappings()]


@router.post("", status_code=201)
def create_dossier(data: CreateDossier, user: SignedInUser) -> DossierRecord:
    if not can_upload_to(user, data.department_id):
        raise HTTPException(403, "You cannot create a dossier in this department.")
    with database() as db:
        dossier = Dossier(**data.model_dump(), created_by=user.id)
        db.add(dossier)
        db.flush()
        return DossierRecord.model_validate(dossier, from_attributes=True)


class DossierStatusUpdate(BaseModel):
    status: DossierStatus


@router.patch("/{dossier_id}/status", status_code=204)
def update_status(dossier_id: int, change: DossierStatusUpdate, user: SignedInUser) -> Response:
    with database() as db:
        dossier = require_manageable_dossier(db, dossier_id, user)
        if dossier.status != change.status:
            dossier.status = change.status
            audit.record(db, "dossier_status_change", user_id=user.id, dossier_id=dossier_id, detail=change.status)
    return Response(status_code=204)


@router.put("/{dossier_id}/members/{user_id}", status_code=204)
def add_member(dossier_id: int, user_id: int, user: SignedInUser) -> Response:
    with database() as db:
        dossier = require_manageable_dossier(db, dossier_id, user)
        if db.scalar(select(User.id).where(User.id == user_id, eligible_dossier_member(dossier, user))) is None:
            raise HTTPException(404, "Eligible user not found.")
        added = db.scalar(insert(DossierMember).values(dossier_id=dossier_id, user_id=user_id)
                          .on_conflict_do_nothing().returning(DossierMember.user_id))
        if added is not None:
            audit.record(db, "dossier_member_add", user_id=user.id, dossier_id=dossier_id, detail=f"member_id={user_id}")
    return Response(status_code=204)


@router.delete("/{dossier_id}/members/{user_id}", status_code=204)
def remove_member(dossier_id: int, user_id: int, user: SignedInUser) -> Response:
    with database() as db:
        require_manageable_dossier(db, dossier_id, user)
        removed = db.scalar(delete(DossierMember).where(
            DossierMember.dossier_id == dossier_id, DossierMember.user_id == user_id,
        ).returning(DossierMember.user_id))
        if removed is not None:
            audit.record(db, "dossier_member_remove", user_id=user.id, dossier_id=dossier_id, detail=f"member_id={user_id}")
    return Response(status_code=204)
