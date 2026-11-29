"""Verify passwords and map browser session cookies to active users."""

from datetime import datetime, timedelta, timezone
from functools import cache
from hashlib import sha256
from secrets import token_urlsafe

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr
from sqlalchemy import delete, func, select

import audit
import login_throttle
from models import Department, Session, User, UserDepartment
from storage import database

router = APIRouter(prefix="/api")
SESSION_COOKIE = "idms_session"
SESSION_SECONDS = 8 * 60 * 60
MAX_PASSWORD_LENGTH = 1024
PASSWORD_HASHER = PasswordHasher()


class Login(BaseModel):
    email: str
    password: SecretStr


class CurrentUser(BaseModel):
    id: int
    email: str
    name: str
    role: str


class AccountProfile(CurrentUser):
    departments: list[str]


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def validate_email(email: str) -> str:
    email = normalize_email(email)
    if email.count("@") != 1 or not all(email.split("@")) or any(char.isspace() for char in email):
        raise ValueError("Enter a valid email address.")
    return email


def hash_password(password: str) -> str:
    if not 1 <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Use a password between 1 and {MAX_PASSWORD_LENGTH} characters.")
    return PASSWORD_HASHER.hash(password)


@cache
def dummy_hash() -> str:
    # Unknown email addresses still go through an Argon2 verification.
    return hash_password(token_urlsafe(32))


def token_hash(token: str) -> str:
    # Session tokens already have high entropy, so a fast digest is enough
    # for an indexed lookup. Passwords use the slower Argon2 hash instead.
    return sha256(token.encode("utf-8")).hexdigest()


def require_user(request: Request) -> CurrentUser:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with database() as db:
            row = db.execute(
                select(User.id, User.email, User.name, User.role)
                .join(Session, Session.user_id == User.id)
                .where(Session.token_hash == token_hash(token), Session.expires_at > func.now(), User.is_active)
            ).mappings().one_or_none()
        if row is not None:
            return CurrentUser.model_validate(row)
    raise HTTPException(401, "Sign in required.")


def verify_password(account, password):
    if not 1 <= len(password) <= MAX_PASSWORD_LENGTH:
        return False
    try:
        return PASSWORD_HASHER.verify(account["password_hash"] if account else dummy_hash(), password)
    except (VerificationError, InvalidHashError):
        return False


def purge_expired_sessions(db) -> int:
    return db.execute(delete(Session).where(Session.expires_at <= func.now())).rowcount


@router.post("/login")
def login(credentials: Login, request: Request, response: Response) -> CurrentUser:
    email = normalize_email(credentials.email)
    ip = request.client.host if request.client else None
    token = None
    with database() as db:
        buckets, now = login_throttle.lock_buckets(db, email, ip)
        purge_expired_sessions(db)
        if any(bucket.failures >= login_throttle.FAILURE_LIMIT for bucket in buckets):
            audit.record(db, "login_failure", detail="throttled")
        else:
            account = db.execute(
                select(User.id, User.email, User.name, User.role, User.is_active, User.password_hash)
                .where(User.email == email)
            ).mappings().one_or_none()

            if verify_password(account, credentials.password.get_secret_value()) and account and account["is_active"]:
                token = token_urlsafe(32)
                previous = request.cookies.get(SESSION_COOKIE)
                if previous:
                    db.execute(delete(Session).where(Session.token_hash == token_hash(previous)))
                db.add(Session(
                    user_id=account["id"], token_hash=token_hash(token),
                    expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS),
                ))
                for bucket in buckets:
                    bucket.failures = 0
                audit.record(db, "login_success", user_id=account["id"])
            else:
                login_throttle.record_failure(buckets, now)
                audit.record(db, "login_failure", user_id=account["id"] if account else None)

    # Commit failures and their audit entries before returning the generic error.
    if token is None:
        raise HTTPException(401, "Invalid email or password.")
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
        secure=request.url.scheme == "https",
    )
    response.headers["Cache-Control"] = "no-store"
    return CurrentUser.model_validate(account)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with database() as db:
            user_id = db.scalar(delete(Session).where(
                Session.token_hash == token_hash(token),
            ).returning(Session.user_id))
            if user_id is not None:
                audit.record(db, "logout", user_id=user_id)
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, samesite="lax", secure=request.url.scheme == "https",
    )


@router.get("/me")
def me(response: Response, user: CurrentUser = Depends(require_user)) -> AccountProfile:
    response.headers["Cache-Control"] = "no-store"
    with database() as db:
        departments = list(db.scalars(
            select(Department.name).join(UserDepartment)
            .where(UserDepartment.user_id == user.id)
            .order_by(Department.name, Department.id)
        ))
    return AccountProfile(**user.model_dump(), departments=departments)
