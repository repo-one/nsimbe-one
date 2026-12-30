"""Day 9 P3: evidence files (plan D11) - validation, content-addressed storage, integrity."""

import base64
import hashlib

import gl_world
import pytest
import test_evidence_support as support
from sqlalchemy import select, text
from test_evidence_support import (
    CSV,
    JPEG,
    PDF,
    PNG,
    TXT,
    audit_actions,
    b64,
    raises,
    upload,
)

from app.engines.controls import evidence as ev
from app.models import Attachment, AuditLog

world = gl_world.world
world_template = gl_world.world_template
evidence_dir = support.evidence_dir


def test_store_each_allowed_type_and_audit(world, evidence_dir):
    cases = [
        (PDF, "a.pdf", "application/pdf"),
        (PNG, "a.png", "image/png"),
        (JPEG, "a.jpg", "image/jpeg"),
        (JPEG, "b.JPEG", "image/jpeg"),
        (CSV, "a.csv", "text/csv"),
        (TXT, "a.txt", "text/plain"),
        (TXT, "c.txt", "text/plain; charset=utf-8"),
    ]
    for content, name, ctype in cases:
        attachment = upload(world, evidence_dir, content, name=name, ctype=ctype)
        digest = hashlib.sha256(content).hexdigest()
        assert attachment.sha256 == digest
        assert attachment.size_bytes == len(content)
        assert attachment.storage_key == f"{digest[:2]}/{digest}"
        assert (evidence_dir / digest[:2] / digest).read_bytes() == content
        assert attachment.company_id == world.mcuk
        assert audit_actions(world, "attachment", attachment.id) == ["attachment.uploaded"]
    assert attachment.content_type == "text/plain"


def test_audit_row_detail(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    row = world.session.scalars(
        select(AuditLog).where(AuditLog.action == "attachment.uploaded")
    ).one()
    assert row.company_id == world.mcuk
    assert row.actor_user_id == world.preparer
    assert attachment.sha256 in row.detail_json


def test_identical_content_reuses_the_file(world, evidence_dir):
    first = upload(world, evidence_dir)
    mtime = (evidence_dir / first.storage_key).stat().st_mtime_ns
    second = upload(world, evidence_dir, name="copy.pdf")
    assert first.id != second.id
    assert first.storage_key == second.storage_key
    assert (evidence_dir / first.storage_key).stat().st_mtime_ns == mtime
    files = [p for p in evidence_dir.rglob("*") if p.is_file()]
    assert len(files) == 1
    assert not [p for p in files if p.name.startswith(".part-")]


def test_same_content_in_two_companies_is_two_rows_one_file(world, evidence_dir):
    one = upload(world, evidence_dir, company="MCUK")
    two = upload(world, evidence_dir, company="MIEG")
    assert one.company_id != two.company_id
    assert one.storage_key == two.storage_key


@pytest.mark.parametrize(
    ("content", "name", "ctype"),
    [
        (b"not a pdf", "a.pdf", "application/pdf"),  # magic bytes
        (PNG, "a.pdf", "application/pdf"),  # content is a PNG, declared PDF
        (PDF, "a.png", "image/png"),
        (JPEG[:2], "a.jpg", "image/jpeg"),
        (PDF, "a.txt", "application/pdf"),  # extension does not match the type
        (PDF, "a.pdf", "text/plain"),  # extension does not match the declared type
        (PDF, "a.pdf", "application/zip"),  # type not allowed
        (PDF, "a.pdf", ""),
        (b"a,b\x001\n", "a.csv", "text/csv"),  # NUL byte
        (b"caf\xe9\n", "a.txt", "text/plain"),  # invalid UTF-8
        (b"MZ\x90\x00", "run.exe", "application/octet-stream"),
        (PDF, "noextension", "application/pdf"),
        (PDF, "a.pdf.exe", "application/pdf"),
        (b"<html></html>", "a.html", "text/html"),
    ],
)
def test_refusals_by_type_magic_and_extension(world, evidence_dir, content, name, ctype):
    raises("attachment_rejected", 422, upload, world, evidence_dir, content, name=name, ctype=ctype)
    assert world.session.scalars(select(Attachment)).first() is None
    assert not evidence_dir.exists() or not [p for p in evidence_dir.rglob("*") if p.is_file()]


def test_refuses_bad_base64(world, evidence_dir):
    for bad in (
        "not base64!",
        "%%%%",
        "QUJD\nREVG",
        "data:application/pdf;base64,QUJD",
        "",
        "   ",
        "QUJ",
    ):
        raises(
            "attachment_rejected",
            422,
            ev.store_attachment,
            world.session,
            world.preparer,
            world.mcuk,
            filename="a.txt",
            content_type="text/plain",
            content_base64=bad,
        )
    raises(
        "attachment_rejected",
        422,
        ev.store_attachment,
        world.session,
        world.preparer,
        world.mcuk,
        filename="a.txt",
        content_type="text/plain",
        content_base64=None,
    )


def test_size_limit_is_two_megabytes_decoded(world, evidence_dir):
    limit = 2 * 1024 * 1024
    ok = b"x" * limit
    attachment = upload(world, evidence_dir, ok, name="big.txt", ctype="text/plain")
    assert attachment.size_bytes == limit
    raises(
        "attachment_rejected",
        422,
        upload,
        world,
        evidence_dir,
        ok + b"y",
        name="bigger.txt",
        ctype="text/plain",
    )
    # an absurdly long base64 string is refused before decoding
    raises(
        "attachment_rejected",
        422,
        ev.store_attachment,
        world.session,
        world.preparer,
        world.mcuk,
        filename="a.txt",
        content_type="text/plain",
        content_base64="QQ==" * 2_000_000,
    )


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        ("..\\..\\windows\\evil.txt", "evil.txt"),
        ("/abs/path/file.txt", "file.txt"),
        ("na me!@#$.txt", "na me____.txt"),
        ("  .hidden.txt ", "hidden.txt"),
        ("repört.txt", "rep_rt.txt"),
        ("a" * 300 + ".txt", "a" * 96 + ".txt"),
    ],
)
def test_filename_is_sanitised(world, evidence_dir, given, expected):
    attachment = upload(world, evidence_dir, TXT, name=given, ctype="text/plain")
    assert attachment.filename == expected
    assert len(attachment.filename) <= ev.MAX_FILENAME_LENGTH
    assert "/" not in attachment.filename and "\\" not in attachment.filename
    # the storage path never depends on the filename
    assert (evidence_dir / attachment.storage_key).is_file()
    assert all(evidence_dir in p.parents for p in evidence_dir.rglob("*") if p.is_file())


@pytest.mark.parametrize("name", ["", "..", "/", "...", "___", None, 5, "../"])
def test_unusable_filenames_refused(world, evidence_dir, name):
    raises(
        "attachment_rejected",
        422,
        ev.store_attachment,
        world.session,
        world.preparer,
        world.mcuk,
        filename=name,
        content_type="text/plain",
        content_base64=b64(TXT),
    )


def test_open_returns_row_and_bytes(world, evidence_dir):
    attachment = upload(world, evidence_dir, PNG, name="p.png", ctype="image/png")
    row, content = ev.open_attachment(world.session, attachment.id)
    assert row.id == attachment.id
    assert content == PNG


def test_open_rechecks_sha(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    (evidence_dir / attachment.storage_key).write_bytes(PDF + b"tampered")
    err = raises(
        "attachment_integrity_failed", 409, ev.open_attachment, world.session, attachment.id
    )
    assert "sha256" in err.message


def test_open_missing_file_and_missing_row(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    (evidence_dir / attachment.storage_key).unlink()
    raises("attachment_file_missing", 404, ev.open_attachment, world.session, attachment.id)
    raises("not_found", 404, ev.open_attachment, world.session, 99999)


def test_open_refuses_a_storage_key_outside_the_store(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    world.session.execute(text("DROP TRIGGER trg_attachments_no_update"))
    world.session.execute(
        text("UPDATE attachments SET storage_key = :k WHERE id = :i"),
        {"k": "../../secret", "i": attachment.id},
    )
    world.session.expire_all()
    raises("attachment_integrity_failed", 409, ev.open_attachment, world.session, attachment.id)


def test_healing_overwrites_a_corrupt_file_on_re_upload(world, evidence_dir):
    first = upload(world, evidence_dir)
    (evidence_dir / first.storage_key).write_bytes(b"corrupt")
    upload(world, evidence_dir, name="again.pdf")
    assert (evidence_dir / first.storage_key).read_bytes() == PDF


def test_require_attachment_is_company_scoped(world, evidence_dir):
    attachment = upload(world, evidence_dir, company="MCUK")
    assert ev.require_attachment(world.session, attachment.id, world.mcuk).id == attachment.id
    raises(
        "not_found",
        404,
        ev.require_attachment,
        world.session,
        attachment.id,
        world.company_ids["MIEG"],
    )
    raises("not_found", 404, ev.require_attachment, world.session, 12345, world.mcuk)


def test_attachments_are_insert_only_at_the_database(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    with pytest.raises(Exception, match="insert-only"):
        world.session.execute(text("DELETE FROM attachments WHERE id = :i"), {"i": attachment.id})


def test_default_directory_is_data_evidence_in_the_repo(monkeypatch):
    monkeypatch.delenv("NSIMBE_EVIDENCE_DIR", raising=False)
    path = ev.evidence_dir()
    assert path.parts[-2:] == ("data", "evidence")
    assert (path.parent.parent / "backend").is_dir()
    monkeypatch.setenv("NSIMBE_EVIDENCE_DIR", "somewhere")
    assert str(ev.evidence_dir()) == "somewhere"


def test_attachment_summary_shows_the_hash(world, evidence_dir):
    attachment = upload(world, evidence_dir)
    summary = ev.attachment_summary(attachment)
    assert summary["sha256"] == hashlib.sha256(PDF).hexdigest()
    assert summary["filename"] == "report.pdf"
    assert base64.b64decode(b64(PDF)) == PDF
