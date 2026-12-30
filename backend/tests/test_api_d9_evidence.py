"""Evidence files API (Day 9, plan D11): upload, metadata, download, company isolation.

Seeded world (Day 9 seed). Files are the TESTS' own bytes (nothing from the bar). The evidence
directory is a temporary directory per test.
"""

import base64
import hashlib

import api_factories
import pytest
from api_factories import D9_OTHER_COMPANY_FC, D9_ROLE_USERS, d9_file_body
from sqlalchemy import func, select

from app.models import Attachment, AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d9_dirs = api_factories.d9_dirs
d9 = api_factories.d9

FC, AUDITOR, FM = D9_ROLE_USERS["FC"], D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["FM"]
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PDF = b"%PDF-1.4\n%test\n"


def count(env, model) -> int:
    with env.session() as db:
        return db.scalar(select(func.count()).select_from(model))


def code(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else "validation_error"


def test_upload_returns_metadata_with_the_sha256_and_audits(d9):
    content = b"working paper 1\n"
    body = d9_file_body(d9.mcuk, content=content)
    attachment = d9.post(FC, "/attachments", body, 201)
    assert attachment["sha256"] == hashlib.sha256(content).hexdigest()
    assert attachment["size_bytes"] == len(content)
    assert attachment["content_type"] == "text/plain" and attachment["filename"] == "evidence.txt"
    assert attachment["company_id"] == d9.mcuk
    assert attachment["uploaded_by"]["id"] == d9.env.user_ids[FC]
    assert attachment["download_url"] == f"/api/v1/attachments/{attachment['id']}/download"
    assert attachment["allowed_actions"] == ["download"]
    with d9.env.session() as db:
        row = db.scalars(select(AuditLog).where(AuditLog.action == "attachment.uploaded")).one()
        assert row.entity_id == str(attachment["id"]) and row.company_id == d9.mcuk


def test_download_is_an_attachment_with_nosniff_and_the_exact_bytes(d9):
    content = b"a,b\n1,2\n"
    attachment = d9.upload(FC, filename="rec.csv", content_type="text/csv", content=content)
    response = d9.call(AUDITOR, "GET", f"/attachments/{attachment['id']}/download")
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-disposition"] == 'attachment; filename="rec.csv"'
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["x-attachment-sha256"] == hashlib.sha256(content).hexdigest()


def test_the_metadata_route_matches_the_upload(d9):
    uploaded = d9.upload(FM)
    assert d9.get(AUDITOR, f"/attachments/{uploaded['id']}") == {
        **uploaded,
        "allowed_actions": ["download"],
    }


def test_an_unsafe_file_name_is_reduced_to_a_safe_basename(d9):
    attachment = d9.upload(FC, filename="..\\..\\etc/pass wd<script>.txt")
    assert attachment["filename"] == "pass wd_script_.txt"
    response = d9.call(FC, "GET", f"/attachments/{attachment['id']}/download")
    assert response.headers["content-disposition"] == 'attachment; filename="pass wd_script_.txt"'


@pytest.mark.parametrize(
    ("filename", "content_type", "content"),
    [
        ("evidence.exe", "application/octet-stream", b"MZ"),
        ("evidence.txt", "text/html", b"<html>"),
        ("evidence.pdf", "application/pdf", b"not a pdf"),
        ("picture.png", "image/png", b"GIF89a"),
        ("evidence.png", "image/jpeg", b"\xff\xd8\xff\xe0"),
        ("evidence.txt", "text/plain", b"nul\x00byte"),
        ("evidence.txt", "text/plain", b"\xff\xfe\xfa"),
    ],
)
def test_a_rejected_file_is_a_422_attachment_rejected_and_stores_nothing(
    d9, filename, content_type, content
):
    before = count(d9.env, Attachment)
    body = d9_file_body(d9.mcuk, filename=filename, content_type=content_type, content=content)
    response = d9.call(FC, "POST", "/attachments", body)
    assert response.status_code == 422 and code(response) == "attachment_rejected"
    assert count(d9.env, Attachment) == before
    assert not any(d9.env.session().scalars(select(Attachment)))


def test_good_pdf_and_png_files_are_accepted(d9):
    d9.upload(FC, filename="a.pdf", content_type="application/pdf", content=PDF)
    d9.upload(FC, filename="b.png", content_type="image/png", content=PNG)


def test_base64_must_be_valid_and_not_empty_and_at_most_2_mb(d9):
    body = d9_file_body(d9.mcuk)
    bad = {**body, "content_base64": "not*base64!"}
    response = d9.call(FC, "POST", "/attachments", bad)
    assert response.status_code == 422 and code(response) == "attachment_rejected"
    over = d9_file_body(d9.mcuk, content=b"x" * (2 * 1024 * 1024 + 1))
    response = d9.call(FC, "POST", "/attachments", over)
    assert response.status_code == 422 and code(response) == "attachment_rejected"
    exactly = d9_file_body(d9.mcuk, content=b"x" * (2 * 1024 * 1024))
    assert d9.call(FC, "POST", "/attachments", exactly).status_code == 201
    huge = {**body, "content_base64": "A" * 3_000_001}
    assert d9.call(FC, "POST", "/attachments", huge).status_code == 422
    assert d9.call(FC, "POST", "/attachments", {**body, "content_base64": ""}).status_code == 422


def test_text_and_unknown_fields_are_bounded_and_clean(d9):
    body = d9_file_body(d9.mcuk)
    for patch in (
        {"filename": "x" * 101},
        {"filename": ""},
        {"content_type": "t" * 101},
        {"filename": "bad\x00name.txt"},
        {"company_id": 0},
        {"company_id": "1"},
        {"surprise": True},
    ):
        response = d9.call(FC, "POST", "/attachments", {**body, **patch})
        assert response.status_code == 422, patch
        assert code(response) in ("validation_error", "attachment_rejected"), patch


def test_unauthenticated_and_forbidden_callers(d9):
    anonymous = d9.env.client()
    body = d9_file_body(d9.mcuk)
    assert anonymous.post("/api/v1/attachments", json=body).status_code == 401
    assert anonymous.get("/api/v1/attachments/1").status_code == 401
    assert anonymous.get("/api/v1/attachments/1/download").status_code == 401
    for role in ("AP_OFFICER", "AR_OFFICER", "EMPLOYEE", "SYS_ADMIN", "PROJECT_MANAGER"):
        response = d9.call(D9_ROLE_USERS[role], "POST", "/attachments", body)
        assert response.status_code == 403, role
        assert code(response) == "forbidden"
    assert count(d9.env, Attachment) == 0
    attachment = d9.upload(FC)
    for role in ("AP_OFFICER", "EMPLOYEE", "SYS_ADMIN", "PROJECT_ACCOUNTANT"):
        user = D9_ROLE_USERS[role]
        for suffix in ("", "/download"):
            response = d9.call(user, "GET", f"/attachments/{attachment['id']}{suffix}")
            assert response.status_code == 403, (role, suffix)


def test_a_file_of_another_company_is_a_404_for_get_and_download(d9):
    mieg_file = d9.upload(D9_OTHER_COMPANY_FC, company=d9.mieg)
    mcuk_file = d9.upload(FC)
    for suffix in ("", "/download"):
        # the MCUK finance controller cannot reach MIEG's file; MIEG's cannot reach MCUK's
        assert d9.call(FC, "GET", f"/attachments/{mieg_file['id']}{suffix}").status_code == 404
        response = d9.call(D9_OTHER_COMPANY_FC, "GET", f"/attachments/{mcuk_file['id']}{suffix}")
        assert response.status_code == 404
        assert code(response) == "not_found"
    # the group auditor sees both
    assert d9.call(AUDITOR, "GET", f"/attachments/{mieg_file['id']}").status_code == 200
    assert d9.call(AUDITOR, "GET", f"/attachments/{mcuk_file['id']}/download").status_code == 200
    assert d9.call(FC, "GET", "/attachments/999999").status_code == 404


def test_uploading_into_an_inaccessible_company_is_a_404(d9):
    response = d9.call(FC, "POST", "/attachments", d9_file_body(d9.mieg))
    assert response.status_code == 404
    assert d9.call(FC, "POST", "/attachments", d9_file_body(999999)).status_code == 404
    assert count(d9.env, Attachment) == 0


def test_a_changed_stored_file_is_refused_on_download(d9, d9_dirs):
    attachment = d9.upload(FC)
    stored = next(path for path in d9_dirs["evidence"].rglob("*") if path.is_file())
    stored.write_bytes(b"tampered")
    response = d9.call(FC, "GET", f"/attachments/{attachment['id']}/download")
    assert response.status_code == 409 and code(response) == "attachment_integrity_failed"
    stored.unlink()
    response = d9.call(FC, "GET", f"/attachments/{attachment['id']}/download")
    assert response.status_code == 404 and code(response) == "attachment_file_missing"


def test_the_same_content_is_stored_once(d9, d9_dirs):
    first = d9.upload(FC, content=b"same\n")
    second = d9.upload(FM, content=b"same\n")
    assert first["id"] != second["id"] and first["sha256"] == second["sha256"]
    assert len([p for p in d9_dirs["evidence"].rglob("*") if p.is_file()]) == 1
    assert base64.b64decode(base64.b64encode(b"same\n")) == b"same\n"
