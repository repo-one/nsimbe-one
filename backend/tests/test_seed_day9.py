"""Tests for the Day 9 seed (version day09.1): the 16 Day 9 permissions (54 grants), the control
register (MCUK's nine close controls equal scenario H's `inputs.close_controls`), the approval
matrix and the segregation-of-duties rules, the compliance obligations with their FY2026/27
occurrences; no Day 9 workflow records and no audit rows.

The permission grants are read from `docs/architecture/day-09-plan.md` at run time and the control
text from the frozen bar YAML at run time; no bar figure, control text, account or date is copied
here. The approval thresholds are the plan's synthetic demonstration values (D9).
"""

import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_VERSION
from app.demo_data.access import ROLES
from app.demo_data.access_controls import DOCUMENT_TYPES, seed_access_controls
from app.demo_data.compliance import seed_compliance
from app.demo_data.controls import seed_control_register
from app.demo_data.day9_access import DAY9_PERMISSIONS, DAY9_ROLE_PERMISSIONS
from app.demo_data.seed import ALEMBIC_INI, run_seed
from app.demo_data.validation import DAY9_WORKFLOW_TABLES
from app.engines.access.sod import sod_conflicts, unmitigated
from app.models import Company, ControlRegister, SystemSetting
from app.permissions import codes

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
PLAN = REPO / "docs" / "architecture" / "day-09-plan.md"
BAR = REPO / "docs" / "financial-rules" / "bar"
ALL_ROLES = {role["code"] for role in ROLES}
DAY9_CODES = {
    codes.AUDIT_READ,
    codes.AUDIT_EXPORT,
    codes.CONTROLS_READ,
    codes.CONTROLS_TEST,
    codes.CONTROLS_SIGNOFF,
    codes.PERIODS_CLOSE,
    codes.PERIODS_REOPEN,
    codes.FINDINGS_READ,
    codes.FINDINGS_RAISE,
    codes.FINDINGS_CLOSE,
    codes.FINDINGS_RESPOND,
    codes.COMPLIANCE_READ,
    codes.COMPLIANCE_COMPLETE,
    codes.ACCESS_READ,
    codes.BACKUPS_READ,
    codes.BACKUPS_MANAGE,
}
THRESHOLDS = {"MCUK": 100_000_000, "MIEG": 115_000_000, "MPME": 460_000_000}  # plan D9, synthetic
COMPANIES = tuple(THRESHOLDS)
UPPER = {"GROUP_FD", "FD"}


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("seed_day9") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
        assert report.ok, report.to_text()
    finally:
        engine.dispose()
    return path


@pytest.fixture
def seeded(seeded_template, tmp_path) -> Session:
    path = Path(shutil.copy(seeded_template, tmp_path / "seeded.sqlite3"))
    seeded_engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=seeded_engine) as session:
        yield session
    seeded_engine.dispose()


def count(session: Session, table: str) -> int:
    return session.scalar(text(f"SELECT count(*) FROM {table}"))


def _plan_grants() -> dict[str, set[str]]:
    """The roles of each code in the plan's Day 9 permission table."""
    section = PLAN.read_text(encoding="utf-8").split("### Permissions added on Day 9")[1]
    section = section.split("\n## ")[0]
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| (`[^|]+) \| ([^|]+) \|$", line)
        if not match:
            continue
        roles = {
            token for token in re.findall(r"\b[A-Z][A-Z_]+\b", match.group(2)) if token in ALL_ROLES
        }
        for code in re.findall(r"`([a-z._]+)`", match.group(1)):
            grants[code] = roles
    return grants


def _holders(session: Session) -> dict[str, set[str]]:
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in session.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    return holders


def lower_role_differences(session: Session) -> list[str]:
    """Every approval-matrix band whose roles differ from what the seeded grants say: a lower band
    (from 0) must be exactly the holders of the document's approve permission; an upper band must be
    FD and GROUP_FD only, limited to those that hold it. Roles are derived from the DB grants, not
    from the seed's own constants."""
    holders = _holders(session)
    differences = []
    rows = session.execute(
        text(
            "SELECT c.code, m.document_type, m.min_amount_minor, m.approver_roles "
            "FROM approval_matrix m JOIN companies c ON c.id = m.company_id "
            "ORDER BY c.code, m.document_type, m.min_amount_minor"
        )
    ).all()
    permissions = {doc.code: doc.permission for doc in DOCUMENT_TYPES}
    for company, document_type, minimum, roles_json in rows:
        roles = set(json.loads(roles_json))
        holding = holders.get(permissions[document_type], set())
        expected = holding if minimum == 0 else holding & UPPER
        if roles != expected:
            differences.append(
                f"{company} {document_type} from {minimum}: {sorted(roles)} != {sorted(expected)}"
            )
    return differences


# --- version and counts -----------------------------------------


def test_seed_version_is_day09_1(seeded):
    assert SEED_VERSION == "day09.1"
    value = seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
    assert value == "day09.1"


def test_day9_counts(seeded):
    assert count(seeded, "permissions") == 85 + 16
    assert count(seeded, "role_permissions") == 369 + 54
    assert count(seeded, "control_register") == 3 * (9 + 5)
    assert count(seeded, "approval_matrix") == 3 * 23  # per company: 2 open + 10 x 2 + 1 bands
    assert count(seeded, "sod_rules") == 17
    assert count(seeded, "compliance_obligations") == 11
    assert count(seeded, "compliance_calendar") == 83
    assert count(seeded, "chart_of_accounts") == 46  # Day 9 adds no chart account
    assert count(seeded, "users") == 37 and count(seeded, "projects") == 12


def test_no_day9_workflow_records_audit_rows_or_transactions_are_seeded(seeded):
    assert len(DAY9_WORKFLOW_TABLES) == 10
    for table in (
        *DAY9_WORKFLOW_TABLES,
        "audit_logs",
        "journal_headers",
        "journal_lines",
        "ledger_entries",
        "journal_sequences",
    ):
        assert count(seeded, table) == 0, table


# --- permissions -----------------------------------------


def test_the_plan_table_has_the_16_day9_permissions():
    assert set(_plan_grants()) == DAY9_CODES and len(DAY9_CODES) == 16


def test_day9_permissions_have_a_module_and_a_description(seeded):
    assert {p["code"] for p in DAY9_PERMISSIONS} == DAY9_CODES
    for row in DAY9_PERMISSIONS:
        assert row["module"].strip() and len(row["description"]) > 20, row["code"]
    rows = seeded.execute(text("SELECT code, module, description FROM permissions")).all()
    by_code = {code: (module, description) for code, module, description in rows}
    for code in DAY9_CODES:
        assert code in by_code and all(by_code[code]), code


def test_day9_grants_equal_the_plan_table(seeded):
    holders = _holders(seeded)
    plan = _plan_grants()
    for code in DAY9_CODES:
        assert holders.get(code, set()) == plan[code], code
    assert sum(len(roles) for roles in plan.values()) == 54
    assert sum(len(held) for held in DAY9_ROLE_PERMISSIONS.values()) == 54


def test_sys_admin_holds_only_access_and_backup_permissions_of_day9(seeded):
    held = {
        code
        for code, roles in _holders(seeded).items()
        if "SYS_ADMIN" in roles and code in DAY9_CODES
    }
    assert held == {codes.ACCESS_READ, codes.BACKUPS_READ, codes.BACKUPS_MANAGE}
    assert set(DAY9_ROLE_PERMISSIONS["SYS_ADMIN"]) == held


def test_auditor_reads_and_raises_findings_but_changes_nothing_else(seeded):
    held = {
        code
        for code, roles in _holders(seeded).items()
        if "AUDITOR" in roles and code in DAY9_CODES
    }
    assert held == DAY9_CODES - {
        codes.CONTROLS_SIGNOFF,
        codes.PERIODS_CLOSE,
        codes.PERIODS_REOPEN,
        codes.FINDINGS_RESPOND,
        codes.COMPLIANCE_COMPLETE,
        codes.BACKUPS_MANAGE,
    }
    assert {codes.FINDINGS_RAISE, codes.FINDINGS_CLOSE} <= held


def test_only_the_planned_roles_close_and_reopen_a_period(seeded):
    holders = _holders(seeded)
    assert holders[codes.PERIODS_CLOSE] == {"GROUP_FD", "FD", "FC"}
    assert holders[codes.PERIODS_REOPEN] == {"GROUP_FD", "FD"}
    assert holders[codes.FINDINGS_CLOSE] == {"AUDITOR"} == holders[codes.FINDINGS_RAISE]
    planned = {"GROUP_FD", "FD", "FC", "FM", "HR_PAYROLL", "AUDITOR", "SYS_ADMIN"}
    for code in DAY9_CODES:
        assert holders[code] <= planned, code  # no operational role holds a Day 9 permission


# --- control register -----------------------------------------


def _bar_close_controls() -> list[dict]:
    scenario = yaml.safe_load((BAR / "scenario-H.yaml").read_text(encoding="utf-8"))
    return scenario["inputs"]["close_controls"]


def test_mcuk_close_controls_equal_the_bar_yaml(seeded):
    expected = _bar_close_controls()
    rows = seeded.scalars(
        select(ControlRegister)
        .join(Company, Company.id == ControlRegister.company_id)
        .where(ControlRegister.category == "close", Company.code == "MCUK")
        .order_by(ControlRegister.sort_order)
    ).all()
    assert [(r.code, r.name, r.pass_condition) for r in rows] == [
        (c["id"], c["control"], c["pass_condition"]) for c in expected
    ]
    assert len(rows) == 9 and all(r.is_active and r.evaluator for r in rows)


def test_every_company_has_nine_close_controls_and_five_manual_key_controls(seeded):
    for company in COMPANIES:
        rows = seeded.execute(
            text(
                "SELECT r.category, r.control_type, count(*), sum(r.is_active), "
                "sum(r.evaluator IS NOT NULL) FROM control_register r "
                "JOIN companies c ON c.id = r.company_id WHERE c.code = :c "
                "GROUP BY r.category, r.control_type ORDER BY r.category"
            ),
            {"c": company},
        ).all()
        assert rows == [("close", "automated", 9, 9, 9), ("key", "manual", 5, 5, 0)], company


def test_manual_key_controls_are_labelled_synthetic_and_never_close_controls(seeded):
    keys = seeded.scalars(select(ControlRegister).where(ControlRegister.category == "key")).all()
    assert len(keys) == 15
    for row in keys:
        assert "synthetic" in (row.description or "").lower(), row.code
        assert row.evaluator is None and row.control_type == "manual"


def test_close_controls_are_bound_to_the_companys_own_accounts(seeded):
    rows = seeded.execute(
        text(
            "SELECT c.code, r.code, r.parameters FROM control_register r "
            "JOIN companies c ON c.id = r.company_id WHERE r.category = 'close' "
            "AND r.code IN ('CC2', 'CC3')"
        )
    ).all()
    banks = {
        code: company
        for code, company in seeded.execute(
            text(
                "SELECT b.code, c.code FROM bank_accounts b JOIN companies c ON c.id = b.company_id"
            )
        )
    }
    assert len(rows) == 6
    for company, control, parameters in rows:
        bound = json.loads(parameters).get("bank_account")
        assert bound is not None, (company, control)
        assert banks[bound] == company, (company, control, bound)


# --- approval matrix and consistency -----------------------------------------


def test_every_company_and_document_type_has_bands(seeded):
    for company in COMPANIES:
        found = {
            row[0]
            for row in seeded.execute(
                text(
                    "SELECT m.document_type FROM approval_matrix m "
                    "JOIN companies c ON c.id = m.company_id WHERE c.code = :c"
                ),
                {"c": company},
            )
        }
        assert found == {doc.code for doc in DOCUMENT_TYPES}, company


def test_thresholds_are_the_plans_synthetic_values_and_labelled(seeded):
    for company, threshold in THRESHOLDS.items():
        highs = {
            row[0]
            for row in seeded.execute(
                text(
                    "SELECT m.max_amount_minor FROM approval_matrix m "
                    "JOIN companies c ON c.id = m.company_id WHERE c.code = :c "
                    "AND m.max_amount_minor IS NOT NULL"
                ),
                {"c": company},
            )
        }
        assert highs == {threshold}, company
    notes = [row[0] for row in seeded.execute(text("SELECT note FROM approval_matrix"))]
    assert all("synthetic" in note.lower() for note in notes)


def test_each_band_derives_from_the_seeded_grants(seeded):
    """Close and reopen bands hard-code their roles in the matrix data; every band, close and
    reopen included, must equal what the seeded grants say."""
    assert lower_role_differences(seeded) == []
    bands = {
        document_type: set(json.loads(roles))
        for document_type, roles in seeded.execute(
            text(
                "SELECT m.document_type, m.approver_roles FROM approval_matrix m "
                "JOIN companies c ON c.id = m.company_id WHERE c.code = 'MCUK' "
                "AND m.min_amount_minor = 0 AND m.document_type IN "
                "('period_close', 'period_reopen')"
            )
        )
    }
    assert bands == {
        "period_close": _holders(seeded)[codes.PERIODS_CLOSE],
        "period_reopen": _holders(seeded)[codes.PERIODS_REOPEN],
    }


@pytest.mark.parametrize(
    ("permission", "role"),
    [
        (codes.PERIODS_CLOSE, "FC"),  # the close band lists FC
        (codes.PERIODS_REOPEN, "FD"),  # the reopen band lists FD
        ("gl.journals.approve", "FD"),  # a money band
        ("ap.invoices.approve", "FC"),
        ("expenses.finance.approve", "FM"),
    ],
)
def test_a_changed_grant_makes_the_consistency_check_fail(seeded, permission, role):
    seeded.execute(
        text(
            "DELETE FROM role_permissions WHERE role_id = (SELECT id FROM roles WHERE code = :r) "
            "AND permission_id = (SELECT id FROM permissions WHERE code = :p)"
        ),
        {"r": role, "p": permission},
    )
    differences = lower_role_differences(seeded)
    assert differences and all(role in difference for difference in differences)


def test_an_added_grant_makes_the_consistency_check_fail(seeded):
    seeded.execute(
        text(
            "INSERT INTO role_permissions (role_id, permission_id) VALUES "
            "((SELECT id FROM roles WHERE code = 'FM'), "
            "(SELECT id FROM permissions WHERE code = 'periods.close'))"
        )
    )
    assert any("period_close" in d for d in lower_role_differences(seeded))


# --- segregation of duties -----------------------------------------


def test_the_seed_has_no_unmitigated_segregation_of_duties_conflict(seeded):
    assert unmitigated(sod_conflicts(seeded)) == []


# --- compliance -----------------------------------------


def test_compliance_obligations_per_company_and_labels(seeded):
    rows = seeded.execute(
        text(
            "SELECT c.code, o.code, o.note FROM compliance_obligations o "
            "JOIN companies c ON c.id = o.company_id ORDER BY c.code, o.code"
        )
    ).all()
    per_company = {}
    for company, code, note in rows:
        per_company.setdefault(company, set()).add(code)
        assert "not legal advice" in note, (company, code)
    assert per_company["MCUK"] == {
        "PAYE_RTI",
        "CIS_RETURN",
        "VAT_RETURN",
        "CH_CONFIRMATION",
        "CH_ACCOUNTS",
        "CT600",
        "MONTH_END_CLOSE",
    }
    assert per_company["MIEG"] == {"USTVA", "MONTH_END_CLOSE"}
    assert per_company["MPME"] == {"UAE_VAT", "MONTH_END_CLOSE"}


def test_every_obligation_has_fy2026_27_occurrences_all_open(seeded):
    rows = seeded.execute(
        text(
            "SELECT o.code, count(k.id), min(k.due_date), sum(k.status = 'open'), "
            "sum(k.completed_by IS NOT NULL) FROM compliance_obligations o "
            "LEFT JOIN compliance_calendar k ON k.obligation_id = o.id GROUP BY o.id"
        )
    ).all()
    assert len(rows) == 11
    for code, occurrences, first_due, still_open, completed in rows:
        assert occurrences > 0, code
        assert first_due >= "2026-10-01", code
        assert still_open == occurrences and not completed, code
    months = [
        row[0]
        for row in seeded.execute(
            text(
                "SELECT count(k.id) FROM compliance_obligations o JOIN compliance_calendar k "
                "ON k.obligation_id = o.id WHERE o.code = 'MONTH_END_CLOSE' GROUP BY o.id"
            )
        )
    ]
    assert months == [12, 12, 12]  # one close deadline per FY2026/27 month and company


# --- idempotence, determinism and reset -----------------------------------------


def test_registering_the_day9_seeds_again_changes_nothing(seeded):
    assert seed_control_register(seeded) == 0
    assert seed_access_controls(seeded) == 0
    assert seed_compliance(seeded) == {"obligations": 0, "occurrences": 0}
    assert count(seeded, "control_register") == 42 and count(seeded, "approval_matrix") == 69


DAY9_DATA_TABLES = (
    "control_register",
    "approval_matrix",
    "sod_rules",
    "compliance_obligations",
    "compliance_calendar",
    "permissions",
    "role_permissions",
)


def _digests(session: Session) -> dict[str, list]:
    order = {"role_permissions": "role_id, permission_id"}
    return {
        table: [
            tuple(row)
            for row in session.execute(
                text(f"SELECT * FROM {table} ORDER BY {order.get(table, 'id')}")
            )
        ]
        for table in DAY9_DATA_TABLES
    }


def test_two_resets_give_identical_day9_rows_and_ids(tmp_path):
    path = tmp_path / "twice.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        snapshots = []
        for reset in (False, True):
            assert run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset).ok
            with SessionLocal(bind=engine) as session:
                snapshots.append(_digests(session))
    finally:
        engine.dispose()
    assert snapshots[0] == snapshots[1]
    assert all(snapshots[0][table] for table in DAY9_DATA_TABLES)
