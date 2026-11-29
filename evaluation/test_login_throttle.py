"""Check independent email and IP limits against real PostgreSQL."""

from fastapi.testclient import TestClient
from sqlalchemy import func, update

import storage
from main import app
from models import LoginThrottle
from test_access_control import PASSWORD, library, password_hash

GENERIC_ERROR = {"detail": "Invalid email or password."}


def login(client, email="alice@example.invalid", password=PASSWORD):
    return client.post("/api/login", json={"email": email, "password": password})


def assert_rejected(response):
    assert response.status_code == 401
    assert response.json() == GENERIC_ERROR


def test_email_lockout_applies_across_ips_and_expires(library):
    with TestClient(app, client=("192.0.2.1", 50000)) as first, TestClient(
        app, client=("192.0.2.2", 50000),
    ) as second:
        for index in range(5):
            client = first if index % 2 == 0 else second
            assert_rejected(login(client, " Alice@Example.Invalid ", "wrong"))

        # The IP still has capacity, but the email bucket blocks a correct password.
        assert_rejected(login(second))
        assert second.get("/api/me").status_code == 401

        with storage.database() as db:
            db.execute(update(LoginThrottle).values(expires_at=func.now()))
        assert login(second).status_code == 200


def test_ip_lockout_counts_unknown_accounts_across_emails(library):
    with TestClient(app, client=("192.0.2.3", 50000)) as first, TestClient(
        app, client=("192.0.2.4", 50000),
    ) as second:
        for index in range(5):
            assert_rejected(login(first, f"unknown{index}@example.invalid", "wrong"))
        assert_rejected(login(first))
        assert_rejected(login(first, "another@example.invalid", "wrong"))
        assert login(second).status_code == 200


def test_successful_login_resets_the_email_counter(library):
    with TestClient(app, client=("192.0.2.5", 50000)) as first, TestClient(
        app, client=("192.0.2.6", 50000),
    ) as second, TestClient(app, client=("192.0.2.7", 50000)) as third:
        for _ in range(4):
            assert_rejected(login(first, password="wrong"))
        assert login(second).status_code == 200
        for _ in range(4):
            assert_rejected(login(second, password="wrong"))
        assert login(third).status_code == 200


def test_successful_login_does_not_reset_the_ip_counter(library):
    with TestClient(app, client=("192.0.2.8", 50000)) as first, TestClient(
        app, client=("192.0.2.9", 50000),
    ) as second:
        for index in range(4):
            assert_rejected(login(first, f"unknown{index}@example.invalid", "wrong"))
        assert login(first).status_code == 200
        assert_rejected(login(first, "another@example.invalid", "wrong"))
        assert_rejected(login(first, "bob@example.invalid"))
        assert login(second, "bob@example.invalid").status_code == 200
