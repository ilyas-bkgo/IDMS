"""The account card only receives the signed-in user's profile and departments."""

from test_access_control import library, password_hash


def test_me_returns_only_the_current_users_departments(library):
    _, users, sign_in, _ = library
    for name, role, departments in (
        ("alice", "employee", ["Sales"]),
        ("bob", "employee", ["Finance"]),
        ("manager", "manager", ["Sales"]),
        ("admin", "admin", []),
    ):
        response = sign_in(name).get("/api/me")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "id": users[name], "name": name, "email": f"{name}@example.invalid",
            "role": role, "departments": departments, "must_change_password": False,
        }
