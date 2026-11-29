"""Document access rules shared by metadata, file, and passage queries."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from sqlalchemy import and_, false, or_, select, true

from models import Document, RestrictedAccess, UserDepartment

if TYPE_CHECKING:
    from auth import CurrentUser

Confidentiality = Literal["company", "department", "restricted"]


def department_member(user: CurrentUser, department_id):
    return select(UserDepartment.user_id).where(
        UserDepartment.user_id == user.id,
        UserDepartment.department_id == department_id,
    ).exists()


def visible_documents(user: CurrentUser):
    """Return a SELECT of document IDs that can be used inside other queries."""
    statement = select(Document.id)
    if user.role == "admin":
        return statement

    named = select(RestrictedAccess.document_id).where(
        RestrictedAccess.user_id == user.id,
        RestrictedAccess.document_id == Document.id,
    ).exists()
    return statement.where(or_(
        Document.confidentiality == "company",
        and_(Document.confidentiality == "department", department_member(user, Document.department_id)),
        and_(Document.confidentiality == "restricted", named),
    ))


def can_manage_department(user: CurrentUser, department_id):
    if user.role == "admin":
        return true()
    if user.role == "manager":
        return department_member(user, department_id)
    return false()
