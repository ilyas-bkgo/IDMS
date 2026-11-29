"""Verify passwords and map browser session cookies to active users."""

from datetime import datetime, timedelta, timezone
from functools import cache
from hashlib import sha256
from secrets import token_urlsafe
from uuid import NAMESPACE_URL, UUID, uuid5

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, SecretStr
from sqlalchemy import delete, func, select

import audit
import login_throttle
from models import Department, Session, User, UserDepartment
from storage import database

router = APIRouter(prefix="/api")
SESSION_COOKIE = "idms_session"
SESSION_SECONDS = 8 * 60 * 60
MAX_PASSWORD_LENGTH = 1024
MIN_NEW_PASSWORD_LENGTH = 10
PASSWORD_HASHER = PasswordHasher()


class Login(BaseModel):
    email: str
    password: SecretStr


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr
    new_password: SecretStr


class CurrentUser(BaseModel):
    id: int
    email: str
    name: str
    role: str


class SignedInAccount(CurrentUser):
    must_change_password: bool


class AccountProfile(SignedInAccount):
    departments: list[str]


class ActiveSession(BaseModel):
    id: UUID
    created_at: datetime
    expires_at: datetime
    is_current: bool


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


def authenticated_user(request: Request) -> SignedInAccount:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with database() as db:
            row = db.execute(
                select(User.id, User.email, User.name, User.role, User.must_change_password)
                .join(Session, Session.user_id == User.id)
                .where(Session.token_hash == token_hash(token), Session.expires_at > func.now(), User.is_active)
            ).mappings().one_or_none()
        if row is not None:
            return SignedInAccount.model_validate(row)
    raise HTTPException(401, "Sign in required.")


def require_user(user: SignedInAccount = Depends(authenticated_user)) -> CurrentUser:
    if user.must_change_password:
        raise HTTPException(403, "Password change required.")
    return user


def verify_password(password: str, encoded: str | None) -> bool:
    if not 1 <= len(password) <= MAX_PASSWORD_LENGTH:
        return False
    try:
        return PASSWORD_HASHER.verify(encoded if encoded is not None else dummy_hash(), password)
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

            encoded = account["password_hash"] if account else None
            if verify_password(credentials.password.get_secret_value(), encoded) and account and account["is_active"]:
                token = token_urlsafe(32)
                previous = request.cookies.get(SESSION_COOKIE)
                if previous:
                    db.execute(delete(Session).where(Session.token_hash == token_hash(previous)))
                db.add(Session(
                    user_id=account["id"], token_hash=token_hash(token),
                    expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS),
                ))
                for bucket in buckets:
                    if bucket.key == login_throttle.email_bucket_key(email):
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
def me(response: Response, user: SignedInAccount = Depends(authenticated_user)) -> AccountProfile:
    response.headers["Cache-Control"] = "no-store"
    with database() as db:
        departments = list(db.scalars(
            select(Department.name).join(UserDepartment)
            .where(UserDepartment.user_id == user.id)
            .order_by(Department.name, Department.id)
        ))
    return AccountProfile(**user.model_dump(), departments=departments)


@router.get("/account/sessions")
def active_sessions(request: Request, response: Response, user: CurrentUser = Depends(require_user)) -> list[ActiveSession]:
    current_hash = token_hash(request.cookies[SESSION_COOKIE])
    response.headers["Cache-Control"] = "no-store"
    with database() as db:
        sessions = db.scalars(
            select(Session).where(Session.user_id == user.id, Session.expires_at > func.now())
            .order_by(Session.created_at.desc(), Session.id.desc())
        )
        # A namespaced ID stays stable for display without returning the database ID or token hash.
        return [
            ActiveSession(id=uuid5(NAMESPACE_URL, f"idms-session:{session.token_hash}"),
                          created_at=session.created_at, expires_at=session.expires_at,
                          is_current=session.token_hash == current_hash)
            for session in sessions
        ]


def lock_current_session(db, user_id, session_hash):
    return db.scalar(select(Session.id).where(
        Session.user_id == user_id, Session.token_hash == session_hash, Session.expires_at > func.now(),
    ).with_for_update())


@router.post("/account/sessions/revoke-others", status_code=204)
def revoke_other_sessions(request: Request, user: CurrentUser = Depends(require_user)) -> Response:
    session_hash = token_hash(request.cookies[SESSION_COOKIE])
    with database() as db:
        # Serialize revocations with password changes before checking that this session still exists.
        account_id = db.scalar(select(User.id).where(User.id == user.id, User.is_active).with_for_update())
        session_id = lock_current_session(db, user.id, session_hash) if account_id is not None else None
        if session_id is None:
            raise HTTPException(401, "Sign in required.")
        revoke_sessions_except(db, user.id, session_id)
        audit.record(db, "sessions_revoked", user_id=user.id)
    return Response(status_code=204)


def revoke_sessions_except(db, user_id, session_id):
    db.execute(delete(Session).where(Session.user_id == user_id, Session.id != session_id))


@router.post("/account/password", status_code=204)
def change_password(change: PasswordChange, request: Request, user: SignedInAccount = Depends(authenticated_user)) -> Response:
    current = change.current_password.get_secret_value()
    new = change.new_password.get_secret_value()
    session_hash = token_hash(request.cookies[SESSION_COOKIE])
    with database() as db:
        # Use the same email bucket as login and serialize password changes for this user.
        (bucket,), now = login_throttle.lock_buckets(db, user.email, None)
        account = db.scalar(select(User).where(User.id == user.id, User.is_active).with_for_update())
        session_id = lock_current_session(db, user.id, session_hash)
        if account is None or session_id is None:
            raise HTTPException(401, "Sign in required.")

        verified = bucket.failures < login_throttle.FAILURE_LIMIT and verify_password(current, account.password_hash)
        if verified:
            if len(new) < MIN_NEW_PASSWORD_LENGTH:
                raise HTTPException(422, f"New password must be at least {MIN_NEW_PASSWORD_LENGTH} characters.")
            if len(new) > MAX_PASSWORD_LENGTH:
                raise HTTPException(422, f"New password must be at most {MAX_PASSWORD_LENGTH} characters.")
            if new == current:
                raise HTTPException(422, "New password must differ from your current password.")
            account.password_hash = hash_password(new)
            account.must_change_password = False
            revoke_sessions_except(db, user.id, session_id)
            audit.record(db, "password_changed", user_id=user.id)
        elif bucket.failures < login_throttle.FAILURE_LIMIT:
            login_throttle.record_failure([bucket], now)

    # Let the transaction commit the failure counter before returning the error.
    if not verified:
        raise HTTPException(401, "Invalid email or password.")
    return Response(status_code=204)
