"""Account and department operations available to authenticated admins."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, SecretStr, StringConstraints
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from auth import CurrentUser, hash_password, require_user, validate_email
from models import Department, Session, User, UserDepartment
from permissions import Role, is_admin
from storage import database


def require_admin(user: Annotated[CurrentUser, Depends(require_user)]) -> None:
    if not is_admin(user):
        raise HTTPException(403, "Admin access required.")


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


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
        .values(email=email, name=account.name, password_hash=password_hash, role=account.role)
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User.id, User.email, User.name, User.role, User.is_active)
    )
    with database() as db:
        created = db.execute(statement).mappings().one_or_none()
    if created is None:
        raise HTTPException(409, "That email address is already registered.")
    return UserRecord.model_validate(created)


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
