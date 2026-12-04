"""Check session cleanup and the app's browser security headers."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

import manage
import storage
from auth import token_hash
from main import app
from models import Session
from test_access_control import library, password_hash


def test_login_and_purge_command_remove_only_expired_sessions(library, monkeypatch, capsys):
    _, users, sign_in, _ = library
    now = datetime.now(timezone.utc)
    active = token_hash("fixture-active")
    for expired in (token_hash("fixture-expired-login"), token_hash("fixture-expired-cli")):
        with storage.database() as db:
            db.add(Session(user_id=users["bob"], token_hash=expired, expires_at=now - timedelta(seconds=1)))
            if expired == token_hash("fixture-expired-login"):
                db.add(Session(user_id=users["bob"], token_hash=active, expires_at=now + timedelta(hours=1)))
        if expired == token_hash("fixture-expired-login"):
            assert sign_in("alice").get("/api/me").status_code == 200
        else:
            monkeypatch.setattr("sys.argv", ["manage.py", "purge-sessions"])
            manage.main()
            assert "Deleted expired sessions: 1." in capsys.readouterr().out
        with storage.database() as db:
            assert set(db.scalars(select(Session.token_hash).where(Session.user_id == users["bob"]))) == {active}


def test_security_headers_cover_ui_assets_and_api_errors(library):
    with TestClient(app) as client:
        for path, status in (("/", 200), ("/static/app.js", 200), ("/api/me", 401), ("/missing", 404)):
            response = client.get(path)
            assert response.status_code == status
            headers = response.headers
            assert headers["x-content-type-options"] == "nosniff"
            assert headers["x-frame-options"] == "DENY"
            assert headers["referrer-policy"] == "no-referrer"
            assert "default-src 'self'" in headers["content-security-policy"]
            assert "frame-ancestors 'none'" in headers["content-security-policy"]
            assert "unsafe-inline" not in headers["content-security-policy"]

        response = client.get("/docs")
        asset = "/static-offline-docs/swagger-ui-bundle.js"
        assert response.status_code == 200
        assert f'src="{asset}"' in response.text
        assert client.get(asset).status_code == 200
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert client.get("/redoc", follow_redirects=False).headers["location"] == "/docs"


def test_only_authorized_inline_original_pdf_allows_same_origin_embedding(library):
    docs, _, sign_in, _ = library
    path = f'/api/documents/{docs["restricted"]}/pdf'
    alice = sign_in("alice")
    for suffix in ("", "?embedded=true&download=true"):
        response = alice.get(path + suffix)
        assert response.status_code == 200
        assert response.headers["x-frame-options"] == "DENY"

    embedded = alice.get(path + "?embedded=true")
    assert embedded.status_code == 200
    assert embedded.headers["x-frame-options"] == "SAMEORIGIN"
    assert "frame-ancestors 'self'" in embedded.headers["content-security-policy"]
    assert embedded.headers["cache-control"] == "private, no-store"
    assert embedded.headers["content-disposition"].startswith("inline")

    forbidden = sign_in("peer").get(path + "?embedded=true")
    assert forbidden.status_code == 404
    assert forbidden.headers["x-frame-options"] == "DENY"
