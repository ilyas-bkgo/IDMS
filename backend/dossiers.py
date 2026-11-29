"""Create dossiers and assign access without exposing their document contents."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.dialects.postgresql import insert

import audit
from auth import CurrentUser, require_user
from models import Department, Dossier, DossierMember, User, UserDepartment
from permissions import can_manage_department, dossier_member, is_admin
from storage import can_upload_to, database

router = APIRouter(prefix="/api/dossiers")
SignedInUser = Annotated[CurrentUser, Depends(require_user)]
NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CreateDossier(BaseModel):
    reference: NonemptyText
    title: NonemptyText
    department_id: int


class DossierRecord(CreateDossier):
    id: int
    created_by: int
    created_at: datetime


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


class DossierSummary(DossierRecord):
    department_name: str
    can_manage: bool


class DossierPerson(BaseModel):
    id: int
    name: str
    is_member: bool
    is_active: bool


@router.get("")
def list_dossiers(user: SignedInUser) -> list[DossierSummary]:
    manage = can_manage_department(user, Dossier.department_id)
    statement = (
        select(Dossier, Department.name, manage.label("can_manage"))
        .join(Department).where(or_(manage, dossier_member(user, Dossier.id)))
        .order_by(Dossier.reference, Dossier.id)
    )
    with database() as db:
        return [
            DossierSummary(
                **DossierRecord.model_validate(dossier, from_attributes=True).model_dump(),
                department_name=department, can_manage=can_manage,
            )
            for dossier, department, can_manage in db.execute(statement)
        ]


@router.get("/{dossier_id}/people")
def list_dossier_people(dossier_id: int, user: SignedInUser) -> list[DossierPerson]:
    with database() as db:
        dossier = require_manageable_dossier(db, dossier_id, user)
        assigned = select(DossierMember.user_id).where(
            DossierMember.dossier_id == dossier_id, DossierMember.user_id == User.id,
        ).exists()
        eligible = User.is_active
        if not is_admin(user):
            # A manager can pick from their department without seeing the firm directory.
            in_department = select(UserDepartment.user_id).where(
                UserDepartment.department_id == dossier.department_id, UserDepartment.user_id == User.id,
            ).exists()
            eligible = and_(eligible, in_department)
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


@router.put("/{dossier_id}/members/{user_id}", status_code=204)
def add_member(dossier_id: int, user_id: int, user: SignedInUser) -> Response:
    with database() as db:
        require_manageable_dossier(db, dossier_id, user)
        member = db.get(User, user_id)
        if member is None or not member.is_active:
            raise HTTPException(404, "Active user not found.")
        db.execute(insert(DossierMember).values(dossier_id=dossier_id, user_id=user_id)
                   .on_conflict_do_nothing(index_elements=[DossierMember.dossier_id, DossierMember.user_id]))
        audit.record(db, "dossier_member_add", user_id=user.id, dossier_id=dossier_id, detail=f"member_id={user_id}")
    return Response(status_code=204)


@router.delete("/{dossier_id}/members/{user_id}", status_code=204)
def remove_member(dossier_id: int, user_id: int, user: SignedInUser) -> Response:
    with database() as db:
        require_manageable_dossier(db, dossier_id, user)
        db.execute(delete(DossierMember).where(
            DossierMember.dossier_id == dossier_id, DossierMember.user_id == user_id,
        ))
        audit.record(db, "dossier_member_remove", user_id=user.id, dossier_id=dossier_id, detail=f"member_id={user_id}")
    return Response(status_code=204)
