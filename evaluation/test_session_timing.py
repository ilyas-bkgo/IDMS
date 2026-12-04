"""Server deadlines apply even when the browser does not warn or sign out."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import update

import storage
from auth import SESSION_COOKIE, token_hash
from models import Session
from test_access_control import PASSWORD, library, password_hash


def test_login_sets_ten_hours_and_activity_only_renews_idle(library):
    _, _, sign_in, _ = library
    alice = sign_in("alice")
    login = alice.post("/api/login", json={"email": "alice@example.invalid", "password": PASSWORD})
    assert login.status_code == 200
    assert "Max-Age=36000" in login.headers["set-cookie"]

    before = alice.get("/api/me").json()["session_timing"]
    seconds = lambda value: (datetime.fromisoformat(value) - datetime.fromisoformat(before["server_now"])).total_seconds()
    assert 35_990 < seconds(before["expires_at"]) <= 36_000
    assert 1_790 < seconds(before["idle_expires_at"]) <= 1_800

    with storage.database() as db:
        db.execute(update(Session).where(Session.token_hash == token_hash(alice.cookies[SESSION_COOKIE]))
                   .values(idle_expires_at=datetime.now(timezone.utc) + timedelta(minutes=3)))
    shortened = alice.get("/api/account/session/timing").json()
    assert alice.get("/api/documents").status_code == 200
    assert alice.get("/api/account/session/timing").json()["idle_expires_at"] == shortened["idle_expires_at"]
    assert alice.post("/api/account/session/activity").status_code == 403
    renewed = alice.post("/api/account/session/activity", headers={"X-IDMS-Activity": "1"}).json()
    assert renewed["expires_at"] == before["expires_at"]
    assert renewed["idle_expires_at"] > shortened["idle_expires_at"]


def test_idle_and_absolute_expiry_cannot_be_revived(library):
    _, _, sign_in, _ = library
    for expired_column in ("idle_expires_at", "expires_at"):
        alice = sign_in("alice")
        admin = sign_in("admin")
        with storage.database() as db:
            db.execute(update(Session).where(Session.token_hash == token_hash(alice.cookies[SESSION_COOKIE])).values(
                {expired_column: datetime.now(timezone.utc) - timedelta(seconds=1)},
            ))
        assert alice.get("/api/me").status_code == 401
        assert alice.get("/api/documents").status_code == 401
        assert alice.post("/api/account/session/activity").status_code == 401
        assert admin.get("/api/account/sessions").status_code == 200
