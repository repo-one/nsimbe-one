"""Tests for the Day 3 seed data (written for day03.1, now day07.1): deterministic, bar-exact.

The bar's rates, party codes and attributes are read from `docs/financial-rules/bar/` at run time,
and the Day 3 permission grants from `docs/architecture/day-03-plan.md`, so a change to either
source file breaks these tests rather than leaving a stale copy in the seed.
"""

import hashlib
import re
import shutil
from datetime import date
from pathlib import Path

import pytest
import yaml
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_VERSION, contractors, customers, suppliers
from app.demo_data.access import ROLES
from app.demo_data.seed import run_seed
from app.engines.numbering import validate_party_code
from app.models import (
    Contractor,
    ContractorAssignment,
    Customer,
    ExchangeRate,
    Permission,
    Supplier,
    SystemSetting,
)

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
BAR = REPO / "docs" / "financial-rules" / "bar"
PLAN = REPO / "docs" / "architecture" / "day-03-plan.md"

TRANSACTION_TABLES = (
    "purchase_orders",
    "purchase_order_lines",
    "goods_receipts",
    "goods_receipt_lines",
    "supplier_invoices",
    "supplier_invoice_lines",
    "supplier_credit_notes",
    "payment_batches",
    "payment_batch_lines",
    "supplier_payments",
    "customer_invoices",
    "customer_invoice_lines",
    "customer_receipts",
    "receipt_allocations",
    "timesheets",
    "timesheet_lines",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
)
BAR_CODES = {
    "SUP-DE-RHEIN",
    "SUP-UK-KESTR",
    "SUP-UK-NORTH",
    "SUP-UK-APEX",
    "SUP-UK-MIDCV",
    "SUP-DE-BAYRN",
    "CON-UK-OKAFOR",
    "CUS-UK-THAMES",
    "CUS-UK-HARBR",
    "CUS-NL-NOORD",
    "CUS-UK-WMTP",
}


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day3") / "template.sqlite3"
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
    """sha256 over every row of every table in primary-key order, password hashes excluded
    (each is salted and differs between runs by design)."""
    digest = hashlib.sha256()
    for table in Base.metadata.sorted_tables:
        columns = [column for column in table.c if column.name != "password_hash"]
        digest.update(table.name.encode())
        for row in session.execute(select(*columns).order_by(*table.primary_key.columns)):
            digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


def bar_yaml(name: str) -> dict:
    return yaml.safe_load((BAR / name).read_text(encoding="utf-8"))


# --- counts, split, codes -------------------------------------------------------------------------


def test_seed_version_is_day07_1_the_day3_data_is_unchanged(seeded):
    assert SEED_VERSION == "day07.1"
    assert (
        seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
        == "day07.1"
    )


def test_party_and_assignment_counts_meet_part_4_1(seeded):
    counts = {
        table: seeded.scalar(text(f"SELECT count(*) FROM {table}"))
        for table in (
            "suppliers",
            "customers",
            "contractors",
            "contractor_assignments",
            "exchange_rates",
        )
    }
    assert counts == {
        "suppliers": 180,
        "customers": 35,
        "contractors": 120,
        "contractor_assignments": 120,
        "exchange_rates": 8 + 496,  # the 8 bar EURGBP rates + the Day 5 synthetic demo rates
    }


def test_split_across_the_companies_and_currencies(seeded):
    def split(table: str) -> dict[tuple[str, str], int]:
        rows = seeded.execute(
            text(
                f"SELECT c.code, t.currency_code, count(*) FROM {table} t "
                "JOIN companies c ON c.id = t.company_id GROUP BY c.code, t.currency_code"
            )
        )
        return {(company, currency): count for company, currency, count in rows}

    assert split("suppliers") == {
        ("MCUK", "GBP"): 100,
        ("MCUK", "EUR"): 20,
        ("MIEG", "EUR"): 35,
        ("MPME", "AED"): 18,
        ("MPME", "USD"): 7,
    }
    assert split("customers") == {
        ("MCUK", "GBP"): 18,
        ("MCUK", "EUR"): 2,
        ("MIEG", "EUR"): 8,
        ("MPME", "AED"): 5,
        ("MPME", "USD"): 2,
    }
    assert split("contractors") == {
        ("MCUK", "GBP"): 70,
        ("MIEG", "EUR"): 25,
        ("MPME", "AED"): 18,
        ("MPME", "USD"): 7,
    }


def test_every_party_code_is_valid_for_its_type_and_unique_group_wide(seeded):
    codes: list[str] = []
    for kind, model in (("supplier", Supplier), ("customer", Customer), ("contractor", Contractor)):
        for code in seeded.scalars(select(model.code)):
            assert validate_party_code(code, kind) == code
            codes.append(code)
    assert len(codes) == 335
    assert len(set(codes)) == len(codes)


def test_names_are_unique_per_company_and_clearly_synthetic_in_form(seeded):
    for model in (Supplier, Customer):
        pairs = list(seeded.execute(select(model.company_id, model.name)))
        assert len(set(pairs)) == len(pairs)
        assert all(name.strip() == name and 3 < len(name) <= 200 for _c, name in pairs)
    names = list(seeded.scalars(select(Contractor.name)))
    assert all(name.strip() for name in names)


def test_the_active_flag_is_exercised_but_bar_parties_are_active(seeded):
    inactive = {
        code
        for model in (Supplier, Customer, Contractor)
        for code in seeded.scalars(select(model.code).where(model.is_active.is_(False)))
    }
    assert inactive and not inactive & BAR_CODES
    assert (
        seeded.scalar(select(func.count()).select_from(Contractor).where(~Contractor.is_active))
        == 0
    )


def test_generators_are_deterministic_in_process():
    assert suppliers._build() == suppliers.SUPPLIERS
    assert customers._build() == customers.CUSTOMERS
    assert contractors._build() == (contractors.CONTRACTORS, contractors.ASSIGNMENTS)


# --- determinism over the whole database ----------------------------------------------------------


def test_two_resets_give_identical_tables_by_sha256(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        with SessionLocal(bind=engine) as session:
            digests.append(table_digest(session))
    assert digests[0] == digests[1] == digests[2]


def test_reset_with_draft_day3_documents_present_keeps_triggers_and_is_deterministic(engine):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean_digest = table_digest(session)
        triggers = set(session.scalars(text("SELECT name FROM sqlite_master WHERE type='trigger'")))
        company = session.scalar(text("SELECT id FROM companies WHERE code='MCUK'"))
        supplier = session.execute(
            text("SELECT id, code FROM suppliers WHERE code='SUP-UK-APEX'")
        ).one()
        user = session.scalar(text("SELECT id FROM users WHERE username='sophie.hartley'"))
        session.execute(
            text(
                "INSERT INTO supplier_invoices (company_id, invoice_type, supplier_id, "
                "counterparty_code, supplier_invoice_number, normalised_number, invoice_date, "
                "due_date, currency_code, exchange_rate, total_minor, functional_total_minor, "
                "status, prepared_by_user_id, prepared_at, created_at, updated_at) VALUES "
                f"({company}, 'standard', {supplier[0]}, '{supplier[1]}', 'D-1', 'D1', "
                "'2026-11-02', '2026-12-02', 'GBP', '1.0000', 5000, 5000, 'draft', "
                f"{user}, '2026-11-02', '2026-11-02', '2026-11-02')"
            )
        )
        session.commit()
        assert session.scalar(text("SELECT count(*) FROM supplier_invoices")) == 1
    report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True)
    assert report.ok
    with SessionLocal(bind=engine) as session:
        assert session.scalar(text("SELECT count(*) FROM supplier_invoices")) == 0
        assert (
            set(session.scalars(text("SELECT name FROM sqlite_master WHERE type='trigger'")))
            == triggers
        )
        assert table_digest(session) == clean_digest


def test_no_transactions_are_seeded_and_the_ledger_is_empty(seeded):
    for table in TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- the bar, read at run time --------------------------------------------------------------------


def _party(seeded, model, code):
    return seeded.scalars(select(model).where(model.code == code)).one()


def test_scenario_a_supplier_matches_the_yaml(seeded):
    data = bar_yaml("scenario-A.yaml")["inputs"]
    supplier = data["supplier"]
    row = _party(seeded, Supplier, supplier["code"])
    assert (row.name, row.currency_code) == (supplier["name"], supplier["currency"])
    assert seeded.scalar(text(f"SELECT code FROM companies WHERE id = {row.company_id}")) == "MCUK"
    terms = int(re.match(r"\d+", data["supplier_invoice"]["terms"]).group())
    assert row.payment_terms_days == terms == 30
    assert row.country_code == "DE" and row.is_active


def test_scenario_b_contractor_and_assignment_match_the_yaml(seeded):
    data = bar_yaml("scenario-B.yaml")["inputs"]
    contractor = data["contractor"]
    row = _party(seeded, Contractor, contractor["code"])
    assert row.name == contractor["name"]
    assert "limited company" in contractor["note"] and row.engagement_type == "limited_company"
    assert row.currency_code == data["rate"]["currency"] == "GBP"
    assignment = seeded.scalars(
        select(ContractorAssignment).where(
            ContractorAssignment.assignment_number == data["assignment"]["id"]
        )
    ).one()
    assert assignment.assignment_number == "ASG-UK-2026-031"
    assert assignment.contractor_id == row.id
    assert assignment.start_date == date.fromisoformat(data["assignment"]["start_date"])
    assert assignment.end_date == date.fromisoformat(data["assignment"]["end_date"])
    assert assignment.hourly_rate_minor == data["rate"]["hourly_rate_minor"] == 6250
    assert assignment.currency_code == "GBP"
    project, approver = seeded.execute(
        text(
            "SELECT p.code, u.username FROM contractor_assignments a "
            "JOIN projects p ON p.id = a.project_id JOIN users u ON u.id = a.approver_user_id "
            "WHERE a.assignment_number = 'ASG-UK-2026-031'"
        )
    ).one()
    assert project in data["assignment"]["description"] and project == "LCT"
    assert approver == "michael.brennan"  # named in the Day 3 plan's demo actors
    assert assignment.status == "active"


def test_scenario_c_customer_matches_the_yaml(seeded):
    data = bar_yaml("scenario-C.yaml")["inputs"]
    customer = data["customer"]
    row = _party(seeded, Customer, customer["code"])
    assert row.name == customer["name"] and row.currency_code == "GBP"
    assert row.payment_terms_days == int(
        re.match(r"\d+", data["payment_terms"]["description"]).group()
    )


def test_every_bar_counterparty_code_in_the_bar_files_is_seeded_with_the_bars_currency(seeded):
    found: set[str] = set()
    bar_text = ""
    for path in sorted(BAR.glob("*.yaml")) + sorted(BAR.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        bar_text += content
        if path.suffix == ".yaml":
            found |= set(re.findall(r"\b(?:SUP|CUS|CON)-[A-Z]{2}-[A-Z0-9]{2,12}\b", content))
    assert found == BAR_CODES
    models = {"SUP": Supplier, "CUS": Customer, "CON": Contractor}
    rows = {code: _party(seeded, models[code[:3]], code) for code in found}
    # every journal line of every scenario that names a counterparty carries its currency
    checked = 0
    for path in BAR.glob("scenario-*.yaml"):
        for journal in bar_yaml(path.name).get("expected", {}).get("journals", []):
            for line in journal.get("lines", []):
                dims = line.get("dimensions") or {}
                for key in ("supplier", "customer", "contractor"):
                    if key in dims:
                        checked += 1
                        assert rows[dims[key]].currency_code == line["txn_currency"], (
                            path.name,
                            journal["id"],
                            dims[key],
                        )
    assert checked >= 10
    for code, row in rows.items():
        stem = re.sub(r"\s+(Ltd|GmbH|B\.V\.)$", "", row.name)
        assert stem.lower() in bar_text.lower(), (code, row.name)
        assert (
            seeded.scalar(text(f"SELECT code FROM companies WHERE id = {row.company_id}")) == "MCUK"
        )
        assert row.payment_terms_days == 30


def test_exchange_rates_equal_conventions_section_4_parsed_at_run_time(seeded):
    markdown = (BAR / "CONVENTIONS.md").read_text(encoding="utf-8")
    section = markdown.split("## 4. Exchange rates")[1].split("\n## ")[0]
    parsed = re.findall(r"^\| (\d{4}-\d{2}-\d{2}) \| (\d\.\d{4}) \|", section, flags=re.MULTILINE)
    assert len(parsed) == 8
    rows = seeded.scalars(
        select(ExchangeRate)
        .where(ExchangeRate.from_currency == "EUR", ExchangeRate.to_currency == "GBP")
        .order_by(ExchangeRate.rate_date)
    ).all()
    assert [(row.rate_date.isoformat(), row.rate) for row in rows] == sorted(parsed)
    for row in rows:
        assert (row.from_currency, row.to_currency, row.source) == ("EUR", "GBP", "synthetic_bar")
        expected_type = (
            "closing" if row.rate_date.isoformat() in ("2026-09-30", "2026-10-31") else "daily"
        )
        assert row.rate_type == expected_type


# --- Day 3 grants equal the plan table parsed at run time -----------------------------------------


def _plan_grants() -> dict[str, set[str]]:
    plan = PLAN.read_text(encoding="utf-8")
    section = plan.split("### Permissions added on Day 3")[1].split("\n## ")[0]
    every_role = {role["code"] for role in ROLES}
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| `([a-z.]+)`[^|]*\| ([^|]+) \|$", line)
        if not match:
            continue
        code, roles = match.group(1), match.group(2).strip()
        if roles.startswith("every role except"):
            excluded = set(re.findall(r"[A-Z_]{4,}", roles))
            grants[code] = every_role - excluded
        else:
            grants[code] = {role.strip() for role in roles.split(",")}
    return grants


def test_day3_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert len(plan) == 21
    holders: dict[str, set[str]] = {}
    for permission_code, role_code in seeded.execute(
        text(
            "SELECT p.code, r.code FROM role_permissions rp "
            "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
        )
    ):
        holders.setdefault(permission_code, set()).add(role_code)
    for code, roles in plan.items():
        assert holders.get(code) == roles, code
    assert seeded.scalar(select(func.count()).select_from(Permission)) == (
        13 + 21 + 9 + 10 + 8 + 13  # + the 8 Day 6 and 13 Day 7 permissions
    )
    day3_codes = set(plan)
    day3_grant_count = sum(len(roles) for roles in plan.values())
    assert day3_grant_count == 80
    for code in day3_codes:
        assert not holders[code] & ({"SYS_ADMIN", "EMPLOYEE"}), code
    write_codes = {c for c in day3_codes if not c.endswith(".read")}
    assert not any("AUDITOR" in holders[code] for code in write_codes)
    assert "PROJECT_MANAGER" not in holders["ap.read"]


# --- assignments ----------------------------------------------------------------------------------


def test_every_contractor_has_an_assignment_on_a_project_of_its_company_with_a_valid_approver(
    seeded,
):
    rows = seeded.execute(
        text(
            "SELECT k.code, c.code, a.assignment_number, a.hourly_rate_minor, a.start_date, "
            "a.end_date, a.status, a.currency_code, k.currency_code, p.company_id, a.company_id, "
            "k.company_id, u.username, a.approver_user_id "
            "FROM contractors k JOIN contractor_assignments a ON a.contractor_id = k.id "
            "JOIN companies c ON c.id = a.company_id JOIN projects p ON p.id = a.project_id "
            "JOIN users u ON u.id = a.approver_user_id ORDER BY a.id"
        )
    ).all()
    assert len(rows) == 120
    assert len({row[0] for row in rows}) == 120  # every contractor has one
    for row in rows:
        (_code, _co, number, rate, start, end, status, a_cur, k_cur, p_co, a_co, k_co, _u, uid) = (
            row
        )
        assert rate > 0 and start <= end and a_cur == k_cur and p_co == a_co == k_co
        assert status == ("ended" if date.fromisoformat(end) < DEMO_DATE else "active")
        holds = seeded.scalar(
            text(
                "SELECT count(*) FROM user_roles ur "
                "JOIN role_permissions rp ON rp.role_id = ur.role_id "
                "JOIN permissions p ON p.id = rp.permission_id "
                f"WHERE ur.user_id = {uid} AND p.code = 'timesheets.approve' "
                f"AND ur.company_id = {a_co}"
            )
        )
        assert holds == 1, number
    numbers = [row[2] for row in rows]
    assert len(set(numbers)) == 120
    per_company: dict[str, list[int]] = {}
    for _c, company, number, *_rest in rows:
        match = re.fullmatch(r"ASG-(UK|EU|ME)-2026-(\d{3})", number)
        assert match, number
        per_company.setdefault(company, []).append(int(match.group(2)))
    assert max(per_company["MIEG"]) == 25 and max(per_company["MPME"]) == 25
    assert 31 in per_company["MCUK"] and per_company["MCUK"].count(31) == 1
    assert len(per_company["MCUK"]) == 70


def test_assignment_numbers_follow_the_numbering_formats_company_prefixes(seeded):
    for company, prefix in (("MCUK", "UK"), ("MIEG", "EU"), ("MPME", "ME")):
        numbers = seeded.scalars(
            text(
                "SELECT a.assignment_number FROM contractor_assignments a "
                f"JOIN companies c ON c.id = a.company_id WHERE c.code = '{company}'"
            )
        ).all()
        assert numbers and all(n.startswith(f"ASG-{prefix}-2026-") for n in numbers)
