"""Backups API (Day 9, plan D12): create, list, verify; a backup is recoverable only after a
verified restore; corrupted, missing and mismatched files; an unusable directory is a clean error.
Temporary directories only; the database under test is the test world's own file.
"""

import sqlite3

import api_factories
import pytest
from api_factories import D9_ROLE_USERS
from sqlalchemy import func, select

from app.models import AuditLog, BackupHistory

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

ADMIN, AUDITOR, FC = D9_ROLE_USERS["SYS_ADMIN"], D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["FC"]
READERS = ("GROUP_FD", "FD", "FC", "AUDITOR", "SYS_ADMIN")
NO_ACCESS = sorted(set(D9_ROLE_USERS) - set(READERS))


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def count(env, model) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(model))


def files(d9_dirs) -> list:
    return sorted(p for p in d9_dirs["backups"].glob("*.sqlite3"))


def test_a_new_backup_is_not_recoverable_until_it_is_verified(d9, d9_dirs):
    backup = d9.post(ADMIN, "/backups", None, 201)
    assert backup["verify_status"] == "not_verified" and backup["recoverable"] is False
    assert backup["status_text"] == "Not yet verified"
    assert backup["verified_by"] is None and backup["verified_at"] is None
    assert backup["created_by"]["id"] == d9.env.user_ids[ADMIN]
    assert backup["alembic_revision"] and backup["ledger_fingerprint"].count(":") == 2
    assert backup["table_counts"]["users"] > 0 and backup["size_bytes"] > 0
    assert len(backup["sha256"]) == 64 and backup["allowed_actions"] == ["verify"]
    assert [p.name for p in files(d9_dirs)] == [backup["file_name"]]
    listing = d9.get(ADMIN, "/backups")
    assert listing["total"] == 1 and listing["allowed_actions"] == ["create"] and listing["labels"]
    assert listing["items"][0]["recoverable"] is False
    with d9.env.session() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "backup.created")).one()


def test_a_verified_restore_makes_the_backup_recoverable_and_says_so(d9, d9_dirs):
    backup = d9.post(ADMIN, "/backups", None, 201)
    verified = d9.post(ADMIN, f"/backups/{backup['id']}/verify")
    assert verified["verify_status"] == "verified" and verified["recoverable"] is True
    assert verified["status_text"].startswith("Recoverable — restored and verified at ")
    assert verified["verified_by"]["id"] == d9.env.user_ids[ADMIN] and verified["verified_at"]
    assert "restored into a temporary database" in verified["verify_detail"]
    assert verified["allowed_actions"] == []
    assert d9.get(AUDITOR, "/backups")["items"][0]["recoverable"] is True
    again = d9.call(ADMIN, "POST", f"/backups/{backup['id']}/verify")
    assert again.status_code == 409 and code(again) == "already_verified"
    with d9.env.session() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "backup.verified")).one()


def test_a_corrupted_file_fails_verification_and_is_never_recoverable(d9, d9_dirs):
    backup = d9.post(ADMIN, "/backups", None, 201)
    path = d9_dirs["backups"] / backup["file_name"]
    data = bytearray(path.read_bytes())
    data[len(data) // 2 : len(data) // 2 + 64] = b"\x00" * 64
    path.write_bytes(bytes(data))
    result = d9.post(ADMIN, f"/backups/{backup['id']}/verify")
    assert result["verify_status"] == "failed" and result["recoverable"] is False
    assert result["status_text"] == "Verification failed — not recoverable"
    assert "sha256" in result["verify_detail"]
    assert d9.get(ADMIN, "/backups")["items"][0]["recoverable"] is False
    with d9.env.session() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "backup.verify_failed")).one()


def test_a_missing_file_fails_verification(d9, d9_dirs):
    backup = d9.post(ADMIN, "/backups", None, 201)
    (d9_dirs["backups"] / backup["file_name"]).unlink()
    result = d9.post(ADMIN, f"/backups/{backup['id']}/verify")
    assert result["verify_status"] == "failed" and "missing" in result["verify_detail"]
    assert result["recoverable"] is False


def test_a_changed_database_row_count_is_a_mismatch_not_a_pass(d9, d9_dirs):
    """The backup file is replaced by a copy with an extra row: the sha256 and the recorded row
    counts both differ from what was recorded, so the verification fails."""
    backup = d9.post(ADMIN, "/backups", None, 201)
    path = d9_dirs["backups"] / backup["file_name"]
    con = sqlite3.connect(path)
    con.execute("DELETE FROM system_settings WHERE key = 'data.classification'")
    con.commit()
    con.close()
    result = d9.post(ADMIN, f"/backups/{backup['id']}/verify")
    assert result["verify_status"] == "failed" and result["recoverable"] is False
    assert "system_settings" in result["verify_detail"]


def test_an_unusable_backup_directory_is_a_clean_422_and_never_a_500(d9, d9_dirs, monkeypatch):
    from app.core.config import get_settings

    blocker = d9_dirs["backups"].parent / "blocker"
    blocker.write_text("a file where a directory should be")
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(blocker / "backups"))
    get_settings.cache_clear()
    response = d9.call(ADMIN, "POST", "/backups")
    assert response.status_code == 422 and code(response) == "backup_dir_unusable"
    assert response.json()["detail"]["message"]
    assert count(d9.env, BackupHistory) == 0
    with d9.env.session() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "backup.created")
            )
            == 0
        )
    # a backup made earlier whose directory later becomes unusable verifies as failed, not 500
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(d9_dirs["backups"]))
    get_settings.cache_clear()
    backup = d9.post(ADMIN, "/backups", None, 201)
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(blocker / "gone"))
    get_settings.cache_clear()
    result = d9.call(ADMIN, "POST", f"/backups/{backup['id']}/verify")
    assert result.status_code == 200 and result.json()["verify_status"] == "failed"


@pytest.mark.parametrize("role", READERS)
def test_the_readers_list_the_history(d9, role):
    d9.post(ADMIN, "/backups", None, 201)
    page = d9.get(D9_ROLE_USERS[role], "/backups")
    assert page["total"] == 1
    expected = ["create"] if role == "SYS_ADMIN" else []
    assert page["allowed_actions"] == expected
    assert page["items"][0]["allowed_actions"] == (["verify"] if role == "SYS_ADMIN" else [])


@pytest.mark.parametrize("role", sorted(set(D9_ROLE_USERS) - {"SYS_ADMIN"}))
def test_only_the_system_administrator_creates_and_verifies(d9, d9_dirs, role):
    backup = d9.post(ADMIN, "/backups", None, 201)
    user = D9_ROLE_USERS[role]
    before = (count(d9.env, BackupHistory), len(files(d9_dirs)))
    for path in ("/backups", f"/backups/{backup['id']}/verify"):
        response = d9.call(user, "POST", path)
        assert response.status_code == 403 and code(response) == "forbidden", (role, path)
    assert (count(d9.env, BackupHistory), len(files(d9_dirs))) == before
    status = d9.call(user, "GET", "/backups").status_code
    assert status == (200 if role in READERS else 403)
    unverified = d9.get(ADMIN, "/backups")["items"][0]
    assert unverified["verify_status"] == "not_verified"


def test_session_and_unknown_backup(d9):
    anonymous = d9.env.client()
    assert anonymous.get("/api/v1/backups").status_code == 401
    assert anonymous.post("/api/v1/backups").status_code == 401
    assert anonymous.post("/api/v1/backups/1/verify").status_code == 401
    missing = d9.call(ADMIN, "POST", "/backups/999999/verify")
    assert missing.status_code == 404 and code(missing) == "not_found"
    assert d9.call(ADMIN, "POST", "/backups/0/verify").status_code == 422


def test_there_is_no_api_that_restores_the_live_database(d9):
    for method, path in (
        ("POST", "/backups/1/restore"),
        ("PUT", "/backups/1"),
        ("DELETE", "/backups/1"),
    ):
        assert d9.call(ADMIN, method, path).status_code in (404, 405), (method, path)
