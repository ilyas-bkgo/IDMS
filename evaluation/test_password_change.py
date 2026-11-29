"""Password changes affect only the signed-in account and its other sessions."""

import pytest

from test_access_control import PASSWORD, library, password_hash

PATH = "/api/account/password"
NEW_PASSWORD = "replacement-test-password"


def change(client, current=PASSWORD, new=NEW_PASSWORD, **extra):
    return client.post(PATH, json={"current_password": current, "new_password": new, **extra})


@pytest.mark.parametrize("new,expected", [
    ("short", "New password must be at least 10 characters."),
    ("x" * 1025, "New password must be at most 1024 characters."),
    (PASSWORD, "New password must differ from your current password."),
])
def test_change_password_validates_new_password(library, new, expected):
    _, _, sign_in, _ = library
    client = sign_in("alice")
    result = change(client, new=new)
    assert result.status_code == 422
    assert result.json() == {"detail": expected}
    assert client.get("/api/me").status_code == 200


def test_wrong_current_password_counts_toward_the_email_login_limit(library):
    _, _, sign_in, _ = library
    client = sign_in("alice")
    for _ in range(5):
        result = change(client, current="wrong")
        assert result.status_code == 401
        assert result.json() == {"detail": "Invalid email or password."}
    assert change(client).status_code == 401
    assert client.get("/api/me").status_code == 200
    assert client.post("/api/login", json={"email": "alice@example.invalid", "password": PASSWORD}).status_code == 401

    # The password-change counter affects the account email rather than the IP.
    assert sign_in("bob").get("/api/me").status_code == 200


def test_employee_changes_only_own_password_and_keeps_current_session(library):
    _, users, sign_in, _ = library
    current, other = sign_in("alice"), sign_in("alice")
    bob, admin = sign_in("bob"), sign_in("admin")
    targeted = change(current, user_id=users["bob"])
    assert targeted.status_code == 422
    assert targeted.json() == {"detail": "Invalid password change request."}
    incomplete = current.post(PATH, json={"current_password": PASSWORD})
    assert incomplete.status_code == 422 and PASSWORD not in incomplete.text
    assert change(current).status_code == 204
    assert current.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401
    assert bob.get("/api/me").status_code == 200
    assert bob.post("/api/login", json={"email": "bob@example.invalid", "password": PASSWORD}).status_code == 200

    credentials = {"email": "alice@example.invalid"}
    assert other.post("/api/login", json=credentials | {"password": PASSWORD}).status_code == 401
    assert other.post("/api/login", json=credentials | {"password": NEW_PASSWORD}).status_code == 200
    rows = admin.get("/api/admin/audit", params={"action": "password_changed"}).json()
    assert len(rows) == 1
    assert rows[0]["user_id"] == users["alice"]
    assert rows[0]["detail"] == ""
