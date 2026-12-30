"""Day 9 P5: backup, verify and offline restore (plan decision D12, AC9, AC10, AC12).

Temp databases only (the gl_world template copies); nothing touches data/db/nsimbe.sqlite3.
The scripts are run as real subprocesses against temp files. A backup is "recoverable" only after
verification (PART 8.3).
"""

import hashlib
import json
import socket
import sqlite3
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import gl_world
import pytest
from sqlalchemy import select, text

from app.engines.backup import backup as engine
from app.engines.backup.backup import (
    RestoreError,
    create_backup,
    read_facts,
    recoverable,
    restore_backup_offline,
    verify_backup,
)
from app.engines.errors import DocumentError
from app.engines.ledger.service import approve, create_draft, post, submit
from app.models import AuditLog

world_template = gl_world.world_template
world = gl_world.world

ROOT = Path(__file__).resolve().parents[2]
BACKUP_SCRIPT = ROOT / "scripts" / "backup_db.py"
RESTORE_SCRIPT = ROOT / "scripts" / "restore_db.py"


def post_a_journal(world, amount=1_234_500):
    journal = create_draft(
        world.session,
        world.preparer,
        gl_world.journal_input(world, gl_world.balanced_lines(amount)),
    )
    submit(world.session, world.preparer, journal.id)
    approve(world.session, world.approver, journal.id)
    post(world.session, world.poster, journal.id)
    world.session.commit()


def live_path(world) -> Path:
    return engine.sqlite_path_of(world.session)


def fresh_facts(world):
    """Read the live database through SQL (not the engine's file reader) for comparison."""
    s = world.session
    tables = [
        r[0]
        for r in s.execute(
            text(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite\\_%' "
                "ESCAPE '\\'"
            )
        )
    ]
    counts = {t: s.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar_one() for t in tables}
    count, max_id, sum_debit = s.execute(
        text(
            "SELECT COUNT(id), COALESCE(MAX(id),0), COALESCE(SUM(debit_minor),0) "
            "FROM ledger_entries"
        )
    ).one()
    return counts, f"{count}:{max_id}:{sum_debit}"


def audit_actions(world):
    world.session.expire_all()
    return list(world.session.scalars(select(AuditLog.action).order_by(AuditLog.id)))


@pytest.fixture
def backup_dir(tmp_path):
    return tmp_path / "backups"


@pytest.fixture
def made(world, backup_dir):
    """A world with one posted journal and one unverified backup."""
    post_a_journal(world)
    fresh = fresh_facts(world)  # read before the backup, which adds its own history and audit rows
    row = create_backup(world.session, world.poster, backup_dir=backup_dir)
    world.session.commit()
    row.fresh_before = fresh
    return row


# --- create -------------------------------------------------------------------------------------


def test_create_records_what_a_fresh_read_finds(world, backup_dir, made):
    row = made
    file = backup_dir / row.file_name
    assert file.is_file() and row.file_name.endswith(".sqlite3")
    assert row.size_bytes == file.stat().st_size > 0
    assert row.sha256 == hashlib.sha256(file.read_bytes()).hexdigest()
    counts, fingerprint = row.fresh_before
    assert json.loads(row.table_counts) == counts
    assert row.ledger_fingerprint == fingerprint
    assert not fingerprint.startswith("0:")  # the posted journal is in the fingerprint
    assert row.alembic_revision == read_facts(file).alembic_revision
    assert not any(t.startswith("sqlite_") for t in counts)
    assert row.verify_status == "not_verified" and row.verified_by is None
    assert recoverable(row) is False  # PART 8.3: not recoverable until verified
    assert not list(backup_dir.glob("*-wal")) and not list(backup_dir.glob("*-shm"))


def test_two_backups_get_unique_names(world, backup_dir):
    a = create_backup(world.session, world.poster, backup_dir=backup_dir)
    b = create_backup(world.session, world.poster, backup_dir=backup_dir)
    assert a.file_name != b.file_name
    assert len(list(backup_dir.iterdir())) == 2


def test_the_backup_dir_setting_default_and_env(monkeypatch, tmp_path):
    from app.core import config

    config.get_settings.cache_clear()
    monkeypatch.delenv("NSIMBE_BACKUP_DIR", raising=False)
    assert config.get_settings().backup_dir == config.REPO_ROOT / "data" / "backups"
    config.get_settings.cache_clear()
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(tmp_path / "elsewhere"))
    assert config.get_settings().backup_dir == tmp_path / "elsewhere"
    config.get_settings.cache_clear()


# --- verify -------------------------------------------------------------------------------------


def test_verify_a_good_backup_is_verified_and_recoverable(world, backup_dir, made):
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    world.session.commit()
    assert row.verify_status == "verified"
    assert row.verified_by == world.approver and row.verified_at is not None
    assert "integrity_check ok" in row.verify_detail
    assert recoverable(row) is True
    assert not list(Path(engine.tempfile.gettempdir()).glob("nsimbe-verify-*"))


def test_verify_fails_on_corrupted_bytes_in_a_data_page(world, backup_dir, made):
    file = backup_dir / made.file_name
    data = bytearray(file.read_bytes())
    mid = len(data) // 2
    for i in range(mid, mid + 64):
        data[i] ^= 0xFF
    file.write_bytes(bytes(data))
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert "sha256: recorded" in row.verify_detail
    assert recoverable(row) is False


def test_verify_fails_on_a_destroyed_header(world, backup_dir, made):
    file = backup_dir / made.file_name
    data = bytearray(file.read_bytes())
    data[:100] = b"\x00" * 100
    file.write_bytes(bytes(data))
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert "sha256: recorded" in row.verify_detail
    assert "restore into a temporary database failed" in row.verify_detail


def test_verify_fails_on_a_sha_mismatch_alone(world, backup_dir, made):
    # a value changed inside the file that keeps every count, the head and the integrity intact:
    # only the hash can tell
    file = backup_dir / made.file_name
    con = sqlite3.connect(file)
    con.execute("UPDATE currencies SET name = name || ' x' WHERE code = 'GBP'")
    con.commit()
    con.close()
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert row.verify_detail.startswith("sha256: recorded")
    assert "table " not in row.verify_detail and "alembic" not in row.verify_detail


def test_verify_fails_when_the_file_is_missing(world, backup_dir, made):
    (backup_dir / made.file_name).unlink()
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert "file missing" in row.verify_detail


def test_verify_fails_when_the_alembic_head_differs(world, backup_dir, made):
    file = backup_dir / made.file_name
    con = sqlite3.connect(file)
    con.execute("UPDATE alembic_version SET version_num = '0008_day8_reporting_fpa'")
    con.commit()
    con.close()
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert "alembic revision: recorded" in row.verify_detail
    assert "0008_day8_reporting_fpa" in row.verify_detail


def test_verify_names_a_row_count_difference(world, backup_dir, made):
    file = backup_dir / made.file_name
    con = sqlite3.connect(file)
    con.execute("INSERT INTO currencies VALUES ('ZZZ', 'Extra', 'z', 2, 1)")
    con.commit()
    con.close()
    row = verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert row.verify_status == "failed"
    assert "table currencies: recorded" in row.verify_detail


def test_a_second_verify_is_refused_409_already_verified(world, backup_dir, made):
    verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    world.session.commit()
    with pytest.raises(DocumentError) as caught:
        verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert caught.value.code == "already_verified" and caught.value.http_status == 409
    # and the trigger refuses it independently of the engine
    con = sqlite3.connect(live_path(world))
    with pytest.raises(sqlite3.IntegrityError, match="verified once"):
        con.execute(
            "UPDATE backup_history SET verify_status = 'failed', verify_detail = 'x' WHERE id = ?",
            (made.id,),
        )
    con.close()


def test_a_failed_verify_is_final_too(world, backup_dir, made):
    (backup_dir / made.file_name).unlink()
    verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    world.session.commit()
    with pytest.raises(DocumentError) as caught:
        verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert caught.value.code == "already_verified"


def test_verify_an_unknown_backup_is_404(world, backup_dir):
    with pytest.raises(DocumentError) as caught:
        verify_backup(world.session, world.approver, 9999, backup_dir=backup_dir)
    assert caught.value.http_status == 404


def test_audit_rows_are_written_for_create_and_verify(world, backup_dir, made):
    verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    world.session.commit()
    assert audit_actions(world)[-2:] == ["backup.created", "backup.verified"]
    created = world.session.scalars(
        select(AuditLog).where(AuditLog.action == "backup.created")
    ).one()
    assert created.entity_type == "backup" and created.entity_id == str(made.id)
    assert created.actor_user_id == world.poster
    assert made.file_name in created.detail_json


def test_a_failed_verify_is_audited_as_failed(world, backup_dir, made):
    (backup_dir / made.file_name).unlink()
    verify_backup(world.session, world.approver, made.id, backup_dir=backup_dir)
    assert audit_actions(world)[-1] == "backup.verify_failed"


# --- offline restore (engine) ---------------------------------------------------------------------


def make_target(world, tmp_path) -> Path:
    """A separate database file that has drifted from the backup (one extra currency row)."""
    target = tmp_path / "target.sqlite3"
    engine.copy_database(live_path(world), target)
    con = sqlite3.connect(target)
    con.execute("INSERT INTO currencies VALUES ('ZZZ', 'Drift', 'z', 2, 1)")
    con.commit()
    con.close()
    return target


def test_restore_offline_round_trip(world, backup_dir, made, tmp_path):
    target = make_target(world, tmp_path)
    before = read_facts(target)
    result = restore_backup_offline(
        backup_dir / made.file_name, target, safety_dir=tmp_path / "safety"
    )
    after = read_facts(target)
    assert after.integrity == "ok"
    assert after.table_counts == json.loads(made.table_counts)
    assert after.ledger_fingerprint == made.ledger_fingerprint
    assert after.alembic_revision == made.alembic_revision
    con = sqlite3.connect(target)
    assert con.execute("SELECT COUNT(*) FROM currencies WHERE code = 'ZZZ'").fetchone()[0] == 0
    con.close()
    safety = Path(result["safety_backup"])
    assert safety.is_file() and safety.parent == tmp_path / "safety"
    safety_facts = read_facts(safety)
    assert safety_facts.integrity == "ok" and safety_facts.table_counts == before.table_counts
    assert not list(tmp_path.glob("target.sqlite3.restore-tmp-*"))


def test_restore_offline_removes_a_stale_wal_of_the_target(world, backup_dir, made, tmp_path):
    target = make_target(world, tmp_path)
    Path(str(target) + "-wal").write_bytes(b"stale")
    restore_backup_offline(backup_dir / made.file_name, target, safety_dir=tmp_path / "safety")
    assert not Path(str(target) + "-wal").exists()
    assert read_facts(target).integrity == "ok"


def test_restore_offline_into_a_missing_target_has_no_safety_backup(
    world, backup_dir, made, tmp_path
):
    target = tmp_path / "new" / "fresh.sqlite3"
    result = restore_backup_offline(
        backup_dir / made.file_name, target, safety_dir=tmp_path / "safety"
    )
    assert result["safety_backup"] is None
    assert read_facts(target).ledger_fingerprint == made.ledger_fingerprint


def test_restore_offline_refuses_a_corrupt_source_and_leaves_the_target(
    world, backup_dir, made, tmp_path
):
    target = make_target(world, tmp_path)
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    bad = tmp_path / "bad.sqlite3"
    bad.write_bytes(b"this is not a database" * 200)
    with pytest.raises(RestoreError) as caught:
        restore_backup_offline(bad, target, safety_dir=tmp_path / "safety")
    assert caught.value.changed is False
    assert hashlib.sha256(target.read_bytes()).hexdigest() == sha
    assert not (tmp_path / "safety").exists()


def test_restore_offline_refuses_a_different_alembic_head(world, backup_dir, made, tmp_path):
    target = make_target(world, tmp_path)
    con = sqlite3.connect(target)
    con.execute("UPDATE alembic_version SET version_num = '0008_day8_reporting_fpa'")
    con.commit()
    con.close()
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    with pytest.raises(RestoreError, match="Alembic revision differs"):
        restore_backup_offline(backup_dir / made.file_name, target, safety_dir=tmp_path / "safety")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == sha


def test_restore_offline_refuses_a_missing_source_or_the_same_file(tmp_path):
    with pytest.raises(RestoreError, match="not found"):
        restore_backup_offline(
            tmp_path / "nope.sqlite3", tmp_path / "t.sqlite3", safety_dir=tmp_path
        )
    same = tmp_path / "same.sqlite3"
    same.write_bytes(b"x")
    with pytest.raises(RestoreError, match="same file"):
        restore_backup_offline(same, same, safety_dir=tmp_path)


# --- the scripts (real subprocesses, temp files only) ---


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_script(script, *args):
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)], capture_output=True, text=True, timeout=120
    )


class _Health(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):
        pass


@pytest.fixture
def health_server():
    server = HTTPServer(("127.0.0.1", 0), _Health)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/api/v1/health"
    server.shutdown()
    server.server_close()


def test_restore_script_restores_when_the_server_is_stopped(world, backup_dir, made, tmp_path):
    target = make_target(world, tmp_path)
    proc = run_script(
        RESTORE_SCRIPT,
        "--target", target,
        "--backup", backup_dir / made.file_name,
        "--safety-dir", tmp_path / "safety",
        "--api-url", f"http://127.0.0.1:{free_port()}/api/v1/health",
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    assert "RESTORED and verified" in proc.stdout and "safety backup" in proc.stdout
    assert read_facts(target).ledger_fingerprint == made.ledger_fingerprint
    assert len(list((tmp_path / "safety").iterdir())) == 1


def test_restore_script_refuses_while_the_api_answers(
    world, backup_dir, made, tmp_path, health_server
):
    target = make_target(world, tmp_path)
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    proc = run_script(
        RESTORE_SCRIPT,
        "--target", target,
        "--backup", backup_dir / made.file_name,
        "--safety-dir", tmp_path / "safety",
        "--api-url", health_server,
    )  # fmt: skip
    assert proc.returncode == 2
    assert "the API answers" in proc.stderr
    assert hashlib.sha256(target.read_bytes()).hexdigest() == sha
    assert not (tmp_path / "safety").exists()


def test_restore_script_refuses_when_the_target_is_locked(world, backup_dir, made, tmp_path):
    target = make_target(world, tmp_path)
    sha = hashlib.sha256(target.read_bytes()).hexdigest()
    holder = sqlite3.connect(target, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        proc = run_script(
            RESTORE_SCRIPT,
            "--target", target,
            "--backup", backup_dir / made.file_name,
            "--safety-dir", tmp_path / "safety",
            "--api-url", f"http://127.0.0.1:{free_port()}/api/v1/health",
        )  # fmt: skip
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert proc.returncode == 2
    assert "is locked" in proc.stderr
    assert hashlib.sha256(target.read_bytes()).hexdigest() == sha
    assert not (tmp_path / "safety").exists()


def test_restore_script_requires_target_and_backup(tmp_path):
    proc = run_script(RESTORE_SCRIPT, "--target", tmp_path / "t.sqlite3")
    assert proc.returncode == 2 and "--backup" in proc.stderr
    proc = run_script(RESTORE_SCRIPT, "--backup", tmp_path / "b.sqlite3")
    assert proc.returncode == 2 and "--target" in proc.stderr


def test_backup_script_writes_only_into_the_backup_dir_and_verifies(world, tmp_path):
    post_a_journal(world)
    source = live_path(world)
    engine_copy = tmp_path / "source_copy.sqlite3"
    engine.copy_database(source, engine_copy)
    before = hashlib.sha256(engine_copy.read_bytes()).hexdigest()
    out = tmp_path / "script_backups"
    proc = run_script(BACKUP_SCRIPT, "--database", engine_copy, "--backup-dir", out, "--verify")
    assert proc.returncode == 0, proc.stderr
    assert "VERIFIED" in proc.stdout
    assert len(list(out.iterdir())) == 1
    assert hashlib.sha256(engine_copy.read_bytes()).hexdigest() == before


def test_backup_script_record_mode_writes_history_and_audit(world, tmp_path):
    post_a_journal(world)
    database = tmp_path / "recorded.sqlite3"
    engine.copy_database(live_path(world), database)
    out = tmp_path / "rec_backups"
    proc = run_script(
        BACKUP_SCRIPT,
        "--database", database,
        "--backup-dir", out,
        "--record", "--username", "james.holloway", "--verify",
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    assert "VERIFIED" in proc.stdout
    con = sqlite3.connect(database)
    assert con.execute("SELECT verify_status FROM backup_history").fetchall() == [("verified",)]
    actions = [
        r[0] for r in con.execute("SELECT action FROM audit_logs WHERE action LIKE 'backup.%'")
    ]
    assert actions == ["backup.created", "backup.verified"]
    con.close()


def test_backup_script_refuses_a_missing_database(tmp_path):
    proc = run_script(
        BACKUP_SCRIPT, "--database", tmp_path / "nope.sqlite3", "--backup-dir", tmp_path
    )
    assert proc.returncode == 2 and "not found" in proc.stderr


def test_the_gitignore_covers_backups_and_evidence():
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert "data/backups/" in lines and "data/evidence/" in lines


def test_the_scripts_never_default_to_the_live_database():
    # restore needs --target explicitly; backup needs --database explicitly
    for script in (BACKUP_SCRIPT, RESTORE_SCRIPT):
        assert "nsimbe.sqlite3" not in script.read_text()
