"""Session listing and revocation stay within the signed-in user's account."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import update

import storage
from auth import SESSION_COOKIE, token_hash
from models import Session
from test_access_control import library, password_hash

SESSIONS = "/api/account/sessions"
REVOKE = f"{SESSIONS}/revoke-others"


def test_lists_only_own_unexpired_sessions_with_opaque_ids(library):
    _, _, sign_in, _ = library
    current, other, expired = (sign_in("alice") for _ in range(3))
    unrelated = sign_in("bob")
    with storage.database() as db:
        db.execute(update(Session).where(Session.token_hash == token_hash(expired.cookies[SESSION_COOKIE])).values(
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        ))

    response = current.get(SESSIONS)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    sessions = response.json()
    assert len(sessions) == 2
    assert sum(row["is_current"] for row in sessions) == 1
    for row in sessions:
        assert set(row) == {"id", "created_at", "expires_at", "is_current"}
        assert UUID(row["id"]).version == 5
        assert datetime.fromisoformat(row["created_at"]) < datetime.fromisoformat(row["expires_at"])
    own = {row["id"] for row in sessions}
    assert {row["id"] for row in other.get(SESSIONS).json()} == own
    assert not own.intersection(row["id"] for row in unrelated.get(SESSIONS).json())
    assert expired.get(SESSIONS).status_code == 401


def test_revoking_other_sessions_keeps_own_current_session_and_other_users(library):
    _, users, sign_in, _ = library
    current, other, unrelated, admin = sign_in("alice"), sign_in("alice"), sign_in("bob"), sign_in("admin")
    before = current.get(SESSIONS).json()
    current_id = next(row["id"] for row in before if row["is_current"])
    bob_sessions = unrelated.get(SESSIONS).json()

    assert current.post(REVOKE).status_code == 204
    assert current.get("/api/me").status_code == 200
    assert other.get(SESSIONS).status_code == 401
    assert other.post(REVOKE).status_code == 401
    assert unrelated.get(SESSIONS).json() == bob_sessions
    assert [row["id"] for row in current.get(SESSIONS).json()] == [current_id]
    events = admin.get("/api/admin/audit", params={"action": "sessions_revoked"}).json()
    assert len(events) == 1 and events[0]["user_id"] == users["alice"]
