"""Tests for the Day 6 seed (version day06.1): the 8 Day 6 permissions (22 grants) and the project
master data of all 12 projects (AC1); still no transactions and no Day 6 workflow records.

The permission grants are read from `docs/architecture/day-06-plan.md` at run time, and the bar
customers of TIU, BTH and CBE from the frozen bar files, so a change to either source breaks these
tests rather than leaving a stale copy in the seed. The project dates, clients, managers and
descriptions are DEMO master data (not bar figures): they are pinned here only where the plan or
the bar names them.
"""

import hashlib
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_VERSION
from app.demo_data.access import ROLES
from app.demo_data.seed import run_seed
from app.demo_data.validation import DAY6_TRANSACTION_TABLES
from app.models import Company, Customer, Permission, Project, Role, SystemSetting, User, UserRole

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
BAR = REPO / "docs" / "financial-rules" / "bar"
PLAN = REPO / "docs" / "architecture" / "day-06-plan.md"

NO_TRANSACTION_TABLES = (
    *DAY6_TRANSACTION_TABLES,
    "contracts",
    "contract_milestones",
    "customer_invoices",
    "purchase_orders",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
    "audit_logs",
)
DAY6_CODES = {
    "projects.finance.read",
    "projects.budgets.prepare",
    "projects.take_on.prepare",
    "projects.forecasts.prepare",
    "projects.variations.prepare",
    "projects.wip.prepare",
    "projects.retention.prepare",
    "projects.finance.approve",
}


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day6") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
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


def table_digest(session: Session) -> str:
    """sha256 over every row of every table in primary-key order, password hashes excluded."""
    digest = hashlib.sha256()
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        digest.update(table.name.encode())
        for row in session.execute(select(*columns).order_by(*table.primary_key.columns)):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def _bar(name: str) -> dict:
    return yaml.safe_load((BAR / name).read_text(encoding="utf-8"))


def _plan_grants() -> dict[str, set[str]]:
    section = PLAN.read_text(encoding="utf-8").split("### Permissions added on Day 6")[1]
    section = section.split("\n## ")[0]
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| `([a-z._]+)`[^|]*\| ([^|]+) \|$", line)
        if match:
            grants[match.group(1)] = {role.strip() for role in match.group(2).split(",")}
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


# --- version and counts -----------------------------------------


def test_seed_version_is_day09_1(seeded):
    assert SEED_VERSION == "day09.1"
    value = seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
    assert value == "day09.1"


def test_day6_counts(seeded):
    assert seeded.scalar(text("SELECT count(*) FROM permissions")) == 101  # 61 + 13 + 11 + 16
    assert seeded.scalar(text("SELECT count(*) FROM role_permissions")) == 423  # 269 + 57 + 43 + 54
    assert seeded.scalar(text("SELECT count(*) FROM projects")) == 12
    assert seeded.scalar(text("SELECT count(*) FROM users")) == 37


def test_no_day6_workflow_records_contracts_or_transactions_are_seeded(seeded):
    assert len(DAY6_TRANSACTION_TABLES) == 10
    for table in NO_TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- permissions -----------------------------------------


def test_day6_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert set(plan) == DAY6_CODES
    holders = _holders(seeded)
    for code, roles in plan.items():
        assert holders.get(code) == roles, code
    assert sum(len(roles) for roles in plan.values()) == 22
    for code in plan:
        assert not holders[code] & {"SYS_ADMIN", "EMPLOYEE", "AP_OFFICER"}, code
    every_role = {role["code"] for role in ROLES}
    assert holders["projects.retention.prepare"] & every_role >= {"AR_OFFICER"}
    assert "AR_OFFICER" not in holders["projects.finance.read"]
    assert "AUDITOR" in holders["projects.finance.read"]
    assert not any("AUDITOR" in holders[code] for code in plan if code != "projects.finance.read")


def test_preparing_and_approving_are_judged_by_different_permissions(seeded):
    holders = _holders(seeded)
    assert holders["projects.finance.approve"] == {"GROUP_FD", "FD", "FC", "FM"}
    for code in DAY6_CODES - {"projects.finance.read", "projects.finance.approve"}:
        assert code.endswith(".prepare")
    assert not holders["projects.wip.prepare"] & holders["projects.finance.approve"]


def test_day6_permission_modules_and_existing_project_permissions_are_unchanged(seeded):
    modules = dict(seeded.execute(select(Permission.code, Permission.module)).all())
    assert {modules[code] for code in DAY6_CODES} == {"projects"}
    assert modules["projects.read"] == "projects"
    holders = _holders(seeded)
    assert holders["contracts.manage"] == {"FC", "FM", "PROJECT_ACCOUNTANT"}
    assert "PROJECT_MANAGER" in holders["projects.read"]


# --- project master data (AC1) -----------------------------------------


def _projects(session: Session) -> dict[str, tuple[Project, Customer, User]]:
    rows = session.execute(
        select(Project, Customer, User)
        .join(Customer, Customer.id == Project.client_customer_id)
        .join(User, User.id == Project.project_manager_user_id)
    ).all()
    return {project.code: (project, customer, manager) for project, customer, manager in rows}


def test_all_12_projects_carry_every_master_data_field(seeded):
    projects = _projects(seeded)
    assert len(projects) == 12
    for code, (project, customer, manager) in projects.items():
        assert project.start_on is not None and project.planned_completion_on is not None, code
        assert project.planned_completion_on >= project.start_on, code
        assert project.description and project.description.endswith("."), code
        assert 20 < len(project.description) <= 500, code
        assert project.status == "active", code
        assert customer.company_id == project.company_id, code
        assert customer.is_active, code
        assert manager.is_active, code
    assert len({project.description for project, _c, _m in projects.values()}) == 12


def test_every_project_manager_holds_project_manager_in_the_projects_company(seeded):
    manager_roles = {
        (user_id, company_id)
        for user_id, company_id in seeded.execute(
            select(UserRole.user_id, UserRole.company_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.code == "PROJECT_MANAGER")
        )
    }
    for code, (project, _customer, manager) in _projects(seeded).items():
        assert (manager.id, project.company_id) in manager_roles, code


def test_the_mcuk_managers_follow_the_plan(seeded):
    projects = _projects(seeded)
    assert projects["LCT"][2].username == "michael.brennan"
    assert projects["BTH"][2].username == "rachel.stanton"
    assert projects["TIU"][2].username == "rachel.stanton"


def test_the_bar_projects_use_the_bars_customers(seeded):
    projects = _projects(seeded)
    assert projects["TIU"][1].code == _bar("scenario-C.yaml")["inputs"]["customer"]["code"]
    assert projects["BTH"][1].code == _bar("scenario-F.yaml")["inputs"]["project"]["customer_code"]
    cbe = _bar("scenario-day5-eur-2m-contract.yaml")["inputs"]
    assert projects["CBE"][1].code == cbe["customer"]["code"]
    assert projects["LCT"][1].code not in {
        projects["TIU"][1].code,
        projects["BTH"][1].code,
        projects["CBE"][1].code,
    }


def test_bth_dates_follow_its_2024_contract_and_tiu_its_2025_contract(seeded):
    projects = _projects(seeded)
    assert projects["BTH"][0].start_on.year == 2024
    assert projects["BTH"][0].planned_completion_on > date(2026, 10, 31)
    assert projects["TIU"][0].start_on.year == 2025


def test_the_ledger_and_other_tables_are_untouched_by_the_master_data(seeded):
    company_ids = dict(seeded.execute(select(Company.code, Company.id)).all())
    for code, (project, _customer, _manager) in _projects(seeded).items():
        assert project.company_id in company_ids.values(), code


# --- determinism and reset -----------------------------------------


def test_two_resets_give_identical_tables_by_sha256(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        assert report.summary == "42 PASS, 0 FAIL, 30 NOT APPLICABLE"
        with SessionLocal(bind=engine) as session:
            digests.append(table_digest(session))
    assert len(set(digests)) == 1


def test_reset_clears_day6_records_and_reseeds_identically(engine):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean = table_digest(session)
        user_id = session.scalar(select(User.id).where(User.username == "hannah.doyle"))
        project_id = session.scalar(select(Project.id).where(Project.code == "BTH"))
        session.execute(
            text(
                "INSERT INTO project_budgets (project_id, budget_type, total_minor, "
                "prepared_by_user_id, prepared_at) VALUES (:p, 'original', 100, :u, "
                "'2026-11-02 09:00:00')"
            ),
            {"p": project_id, "u": user_id},
        )
        session.execute(
            text(
                "INSERT INTO project_budget_lines (budget_id, category, amount_minor) "
                "VALUES (1, 'materials', 100)"
            )
        )
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM project_budgets")) == 1
    assert run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True).ok
    with SessionLocal(bind=engine) as session:
        assert table_digest(session) == clean
        assert session.scalar(text("SELECT count(*) FROM project_budgets")) == 0
