import json
from datetime import timedelta

import pytest
from api_factories import LOGIN_URL, PASSWORD, login_as, populate
from sqlalchemy import select

from app.core.security import hash_token
from app.database.base import utc_now
from app.models import AuditLog, User, UserSession

ME_URL = "/api/v1/auth/me"
LOGOUT_URL = "/api/v1/auth/logout"


@pytest.fixture
def world(db_session):
    return populate(db_session)


def _audit(db_session, action):
    db_session.expire_all()
    return list(db_session.scalars(select(AuditLog).where(AuditLog.action == action)))


def test_login_success_sets_httponly_cookie_and_returns_me(client, world):
    response = client.post(LOGIN_URL, json={"username": "mcuk.fc", "password": PASSWORD})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "nsimbe_session=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "secure" not in cookie
    body = response.json()
    assert body["user"]["username"] == "mcuk.fc"
    assert body["user"]["home_company"]["code"] == "MCUK"
    assert body["has_group_scope"] is False
    assert body["accessible_company_ids"] == [world.companies["MCUK"]]
    assert body["roles"] == [
        {
            "role_code": "FC",
            "role_name": "Financial Controller",
            "company": {
                "id": world.companies["MCUK"],
                "code": "MCUK",
                "short_name": "Marrenby UK",
            },
        }
    ]
    assert "users.read" in body["permissions"]
    assert client.get(ME_URL).json() == body


def test_login_sets_secure_cookie_when_configured(client, world, monkeypatch):
    monkeypatch.setenv("NSIMBE_COOKIE_SECURE", "true")
    response = client.post(LOGIN_URL, json={"username": "mcuk.fc", "password": PASSWORD})
    assert "secure" in response.headers["set-cookie"].lower()


def test_login_stores_only_token_hash_and_updates_last_login(client, db_session, world):
    response = login_as(client, "mcuk.fc")
    token = client.cookies.get("nsimbe_session")
    assert token
    assert token not in response.text
    db_session.expire_all()
    rows = list(db_session.scalars(select(UserSession)))
    assert [r.token_hash for r in rows] == [hash_token(token)]
    assert rows[0].expires_at - rows[0].created_at == timedelta(hours=8)
    user = db_session.scalar(select(User).where(User.username == "mcuk.fc"))
    assert user.last_login_at is not None


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("mcuk.fc", "wrong-password"),
        ("no.such.user", PASSWORD),
        ("inactive.user", PASSWORD),
    ],
    ids=["wrong_password", "unknown_user", "inactive_user"],
)
def test_failed_logins_return_identical_401(client, world, username, password):
    response = client.post(LOGIN_URL, json={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {
        "detail": {"code": "invalid_credentials", "message": "Invalid username or password."}
    }
    assert "set-cookie" not in response.headers


def test_login_validates_request_body(client, world):
    assert client.post(LOGIN_URL, json={"username": "mcuk.fc"}).status_code == 422
    assert client.post(LOGIN_URL, json={"username": "", "password": ""}).status_code == 422


def test_audit_rows_for_success_failure_and_logout(client, db_session, world):
    client.post(LOGIN_URL, json={"username": "mcuk.fc", "password": "Not-The-Password-1"})
    client.post(LOGIN_URL, json={"username": "ghost", "password": "Another-Secret-2"})
    login_as(client, "mcuk.fc")
    assert client.post(LOGOUT_URL).status_code == 204

    failed = _audit(db_session, "auth.login.failed")
    assert len(failed) == 2
    for row in failed:
        detail = json.loads(row.detail_json)
        assert "password" not in detail
        assert "Secret" not in row.detail_json
        assert "Not-The-Password" not in row.detail_json
    assert sorted(r.actor_user_id is None for r in failed) == [False, True]
    assert "ghost" not in "".join(r.detail_json for r in failed)

    succeeded = _audit(db_session, "auth.login.succeeded")
    logout = _audit(db_session, "auth.logout")
    assert len(succeeded) == 1
    assert len(logout) == 1
    assert succeeded[0].actor_user_id == world.users["mcuk.fc"]
    assert logout[0].actor_user_id == world.users["mcuk.fc"]


def test_logout_revokes_session_and_clears_cookie(client, db_session, world):
    login_as(client, "mcuk.fc")
    token = client.cookies.get("nsimbe_session")
    response = client.post(LOGOUT_URL)
    assert response.status_code == 204
    assert response.content == b""
    assert "nsimbe_session=" in response.headers["set-cookie"]
    assert "max-age=0" in response.headers["set-cookie"].lower()
    db_session.expire_all()
    session = db_session.scalar(
        select(UserSession).where(UserSession.token_hash == hash_token(token))
    )
    assert session.revoked_at is not None
    client.cookies.set("nsimbe_session", token)
    assert client.get(ME_URL).status_code == 401


def test_me_after_logout_is_401(client, world):
    login_as(client, "mcuk.fc")
    client.post(LOGOUT_URL)
    response = client.get(ME_URL)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_expired_session_is_401(client, db_session, world):
    login_as(client, "mcuk.fc")
    session = db_session.scalar(select(UserSession))
    session.expires_at = utc_now() - timedelta(seconds=1)
    db_session.commit()
    response = client.get(ME_URL)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_session_of_deactivated_user_is_401(client, db_session, world):
    login_as(client, "mcuk.fc")
    user = db_session.scalar(select(User).where(User.username == "mcuk.fc"))
    user.is_active = False
    db_session.commit()
    response = client.get(ME_URL)
    assert response.status_code == 401
    assert response.json() == {
        "detail": {"code": "not_authenticated", "message": "Authentication is required."}
    }


def test_garbage_cookie_is_401(client, world):
    client.cookies.set("nsimbe_session", "not-a-real-token")
    assert client.get(ME_URL).status_code == 401


def test_user_with_only_expired_role_logs_in_with_no_access(client, world):
    body = login_as(client, "expired.user").json()
    assert body["roles"] == []
    assert body["permissions"] == []
    assert body["accessible_company_ids"] == []
    assert client.get("/api/v1/companies").status_code == 403


def test_failed_login_audit_never_logs_unknown_username_text(client, db_session, world):
    typed_into_username = "Hunter2-Not-A-Username"
    client.post(LOGIN_URL, json={"username": typed_into_username, "password": "whatever-1"})
    (row,) = _audit(db_session, "auth.login.failed")
    assert json.loads(row.detail_json) == {
        "username_known": False,
        "attempted_length": len(typed_into_username),
        "reason": "unknown_user",
    }
    assert "Hunter2" not in row.detail_json
    assert row.actor_user_id is None


def test_failed_login_audit_names_an_existing_user(client, db_session, world):
    client.post(LOGIN_URL, json={"username": "mcuk.fc", "password": "wrong-password-1"})
    (row,) = _audit(db_session, "auth.login.failed")
    assert json.loads(row.detail_json) == {"username": "mcuk.fc", "reason": "bad_password"}
    assert row.actor_user_id == world.users["mcuk.fc"]
