"""Create dossiers and assign access without exposing their document contents."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from auth import CurrentUser, require_user
from models import Dossier, DossierMember, User
from permissions import can_manage_department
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
    return Response(status_code=204)


@router.delete("/{dossier_id}/members/{user_id}", status_code=204)
def remove_member(dossier_id: int, user_id: int, user: SignedInUser) -> Response:
    with database() as db:
        require_manageable_dossier(db, dossier_id, user)
        db.execute(delete(DossierMember).where(
            DossierMember.dossier_id == dossier_id, DossierMember.user_id == user_id,
        ))
    return Response(status_code=204)
