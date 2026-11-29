"""Password provisioning and resets keep protected routes locked until a change."""

from fastapi.testclient import TestClient

from main import app
from test_access_control import PASSWORD, library, password_hash

TEMP = "provisioned-test-password"
NEW = "new-fixture-password-2026"


def login(client, email, password):
    return client.post("/api/login", json={"email": email, "password": password})


def test_provisioned_user_must_change_password_before_using_protected_routes(library):
    _, _, sign_in, _ = library
    admin = sign_in("admin")
    assert admin.get("/api/me").json()["must_change_password"] is False
    created = admin.post("/api/admin/users", json={
        "email": "new@example.invalid", "name": "New user", "role": "employee", "password": TEMP,
    })
    assert created.status_code == 201
    with TestClient(app) as client:
        assert login(client, "new@example.invalid", TEMP).status_code == 200
        assert client.get("/api/me").json()["must_change_password"] is True
        for path in ("/api/documents", "/api/departments", "/api/account/sessions", "/api/admin/audit"):
            response = client.get(path)
            assert response.status_code == 403 and response.json() == {"detail": "Password change required."}
        assert client.post("/api/logout").status_code == 204
        assert login(client, "new@example.invalid", TEMP).status_code == 200
        assert client.post("/api/account/password", json={"current_password": TEMP, "new_password": NEW}).status_code == 204
        assert client.get("/api/me").json()["must_change_password"] is False
        assert client.get("/api/documents").status_code == 200


def test_admin_reset_revokes_sessions_clears_email_lock_and_never_audits_secret(library):
    _, users, sign_in, _ = library
    admin, alice, bob = sign_in("admin"), sign_in("alice"), sign_in("bob")
    path = f'/api/admin/users/{users["alice"]}/reset-password'
    assert bob.post(path).status_code == 403
    assert admin.post(f'/api/admin/users/{users["admin"]}/reset-password').status_code == 422
    for _ in range(5):
        assert alice.post("/api/account/password", json={"current_password": "wrong", "new_password": NEW}).status_code == 401
    assert login(alice, "alice@example.invalid", PASSWORD).status_code == 401

    reset = admin.post(path)
    temporary = reset.raise_for_status().json()["temporary_password"]
    assert reset.headers["cache-control"] == "no-store" and len(temporary) >= 14
    assert alice.get("/api/me").status_code == 401
    assert bob.get("/api/me").status_code == 200
    assert login(alice, "alice@example.invalid", temporary).status_code == 200
    assert alice.get("/api/me").json()["must_change_password"] is True
    assert alice.post("/api/account/password", json={"current_password": temporary, "new_password": NEW}).status_code == 204
    assert login(alice, "alice@example.invalid", temporary).status_code == 401

    audit = admin.get("/api/admin/audit").json()
    assert temporary not in str(audit)
    resets = [entry for entry in audit if entry["action"] == "password_reset"]
    assert len(resets) == 1 and resets[0]["user_id"] == users["admin"]
    assert resets[0]["detail"] == f'target_user_id={users["alice"]}'
