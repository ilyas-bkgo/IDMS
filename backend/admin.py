"""Account and department operations available to authenticated admins."""

from datetime import datetime, timezone
from secrets import token_urlsafe
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints
from sqlalchemy import case, delete, select, text
from sqlalchemy.dialects.postgresql import insert

import audit
import login_throttle
from auth import CurrentUser, hash_password, require_user, validate_email
from models import AuditLog, Department, Document, RestrictedAccess, Session, User, UserDepartment
from permissions import Role, is_admin
from storage import database


def require_admin(user: Annotated[CurrentUser, Depends(require_user)]) -> None:
    if not is_admin(user):
        raise HTTPException(403, "Admin access required.")


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AuditRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    action: str
    document_id: str | None
    dossier_id: int | None
    detail: str
    created_at: datetime


@router.get("/audit")
def list_audit(
    user_id: int | None = None,
    action: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditRecord]:
    # Interpret timestamps without an explicit offset as UTC.
    if date_from is not None and date_from.tzinfo is None:
        date_from = date_from.replace(tzinfo=timezone.utc)
    if date_to is not None and date_to.tzinfo is None:
        date_to = date_to.replace(tzinfo=timezone.utc)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(422, "date_from must be on or before date_to.")
    # Older search and question events can contain excerpts of user input.
    statement = select(
        AuditLog.id, AuditLog.user_id, AuditLog.action, AuditLog.document_id,
        AuditLog.dossier_id, AuditLog.created_at,
        case((AuditLog.action.in_(("search", "ask")), ""), else_=AuditLog.detail).label("detail"),
    )
    for column, value in ((AuditLog.user_id, user_id), (AuditLog.action, action)):
        if value is not None:
            statement = statement.where(column == value)
    if date_from is not None:
        statement = statement.where(AuditLog.created_at >= date_from)
    if date_to is not None:
        statement = statement.where(AuditLog.created_at <= date_to)
    statement = statement.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(offset).limit(limit)
    with database() as db:
        return [AuditRecord.model_validate(row) for row in db.execute(statement).mappings()]


class CreateUser(BaseModel):
    email: str
    name: Name
    password: SecretStr
    role: Role = "employee"


class UserRecord(CurrentUser):
    is_active: bool


class UserWithDepartments(UserRecord):
    department_ids: list[int]


class ChangeRole(BaseModel):
    role: Role


class CreateDepartment(BaseModel):
    name: Name


class DepartmentRecord(BaseModel):
    id: int
    name: str


@router.get("/users")
def list_users() -> list[UserWithDepartments]:
    with database() as db:
        memberships = {}
        for user_id, department_id in db.execute(
            select(UserDepartment.user_id, UserDepartment.department_id).order_by(UserDepartment.department_id)
        ):
            memberships.setdefault(user_id, []).append(department_id)
        users = db.execute(
            select(User.id, User.email, User.name, User.role, User.is_active).order_by(User.name, User.id)
        ).mappings()
        return [
            UserWithDepartments.model_validate(dict(user) | {
                "department_ids": memberships.get(user["id"], []),
            })
            for user in users
        ]


@router.post("/users", status_code=201)
def create_user(account: CreateUser) -> UserRecord:
    try:
        email = validate_email(account.email)
        password_hash = hash_password(account.password.get_secret_value())
    except ValueError as error:
        raise HTTPException(422, str(error)) from error

    statement = (
        insert(User)
        .values(email=email, name=account.name, password_hash=password_hash, role=account.role, must_change_password=True)
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User.id, User.email, User.name, User.role, User.is_active)
    )
    with database() as db:
        created = db.execute(statement).mappings().one_or_none()
    if created is None:
        raise HTTPException(409, "That email address is already registered.")
    return UserRecord.model_validate(created)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, response: Response, admin: Annotated[CurrentUser, Depends(require_user)]):
    if user_id == admin.id:
        raise HTTPException(422, "You cannot reset your own password.")

    with database() as db:
        email = db.scalar(select(User.email).where(User.id == user_id))
        if email is None:
            raise HTTPException(404, "User not found.")
        # Use the login lock order so a concurrent sign-in cannot keep an old session.
        (bucket,), _ = login_throttle.lock_buckets(db, email, None)
        account = db.get(User, user_id, with_for_update=True)
        temporary_password = token_urlsafe(18)
        account.password_hash = hash_password(temporary_password)
        account.must_change_password = True
        db.execute(delete(Session).where(Session.user_id == user_id))
        bucket.failures = 0
        audit.record(db, "password_reset", user_id=admin.id, detail=f"target_user_id={user_id}")
    response.headers["Cache-Control"] = "no-store"
    return {"temporary_password": temporary_password}


def _lock_user_for_change(db, user_id: int) -> User:
    # Serialize role and status changes so two simultaneous requests cannot
    # each remove the admin the other request was counting on.
    db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found.")
    return user


def _require_another_admin(db, user: User) -> None:
    if user.is_active and is_admin(user):
        other = select(User.id).where(User.id != user.id, User.role == "admin", User.is_active)
        if not db.scalar(select(other.exists())):
            raise HTTPException(409, "The last active admin must keep admin access.")


@router.post("/users/{user_id}/disable", status_code=204)
def disable_user(user_id: int) -> Response:
    with database() as db:
        user = _lock_user_for_change(db, user_id)
        _require_another_admin(db, user)
        user.is_active = False
        db.execute(delete(Session).where(Session.user_id == user_id))
    return Response(status_code=204)


@router.patch("/users/{user_id}/role")
def change_role(user_id: int, change: ChangeRole) -> UserRecord:
    with database() as db:
        user = _lock_user_for_change(db, user_id)
        if change.role != "admin":
            _require_another_admin(db, user)
        user.role = change.role
        return UserRecord.model_validate(user, from_attributes=True)


@router.post("/departments", status_code=201)
def create_department(department: CreateDepartment) -> DepartmentRecord:
    statement = (
        insert(Department).values(name=department.name)
        .on_conflict_do_nothing(index_elements=[Department.name])
        .returning(Department.id, Department.name)
    )
    with database() as db:
        created = db.execute(statement).mappings().one_or_none()
    if created is None:
        raise HTTPException(409, "That department name already exists.")
    return DepartmentRecord.model_validate(created)


@router.put("/users/{user_id}/departments/{department_id}", status_code=204)
def assign_department(user_id: int, department_id: int) -> Response:
    with database() as db:
        if db.get(User, user_id) is None:
            raise HTTPException(404, "User not found.")
        if db.get(Department, department_id) is None:
            raise HTTPException(404, "Department not found.")
        db.execute(
            insert(UserDepartment).values(user_id=user_id, department_id=department_id)
            .on_conflict_do_nothing(index_elements=[UserDepartment.user_id, UserDepartment.department_id])
        )
    return Response(status_code=204)


def _require_restricted_document(db, document_id: UUID, *, for_update=False) -> None:
    statement = select(Document.confidentiality, Document.dossier_id).where(Document.id == document_id.hex)
    if for_update:
        statement = statement.with_for_update()
    document = db.execute(statement).one_or_none()
    if document is None:
        raise HTTPException(404, "Document not found.")
    if document.confidentiality != "restricted" or document.dossier_id is not None:
        raise HTTPException(409, "Named access is available for standalone restricted documents.")


@router.get("/documents/{document_id}/access")
def list_restricted_access(document_id: UUID) -> list[UserRecord]:
    with database() as db:
        _require_restricted_document(db, document_id)
        users = db.execute(
            select(User.id, User.email, User.name, User.role, User.is_active)
            .join(RestrictedAccess, RestrictedAccess.user_id == User.id)
            .where(RestrictedAccess.document_id == document_id.hex)
            .order_by(User.name, User.id)
        ).mappings()
        return [UserRecord.model_validate(user) for user in users]


@router.put("/documents/{document_id}/access/{user_id}", status_code=204)
def grant_restricted_access(document_id: UUID, user_id: int) -> Response:
    with database() as db:
        # Serialize grants with deletion and confidentiality changes.
        _require_restricted_document(db, document_id, for_update=True)
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(404, "User not found.")
        if not user.is_active or is_admin(user):
            raise HTTPException(409, "Select an active non-admin user.")
        db.execute(
            insert(RestrictedAccess).values(document_id=document_id.hex, user_id=user_id)
            .on_conflict_do_nothing(index_elements=[RestrictedAccess.document_id, RestrictedAccess.user_id])
        )
    return Response(status_code=204)


@router.delete("/documents/{document_id}/access/{user_id}", status_code=204)
def revoke_restricted_access(document_id: UUID, user_id: int) -> Response:
    with database() as db:
        _require_restricted_document(db, document_id, for_update=True)
        db.execute(delete(RestrictedAccess).where(
            RestrictedAccess.document_id == document_id.hex, RestrictedAccess.user_id == user_id,
        ))
    return Response(status_code=204)
