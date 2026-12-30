"""Tests for the Day 5 seed (written for day05.1, now day09.1): the 10 Day 5 permissions, the 2
intercompany GL accounts (chart 40 -> 42) and the 496 synthetic demo exchange rates; still no
transactions.

The permission grants are read from `docs/architecture/day-05-plan.md` at run time and the bar's
EURGBP rates from the frozen `CONVENTIONS.md`, so a change to either source breaks these tests
rather than leaving a stale copy in the seed. The demo rates are SYNTHETIC (not market data): their
formula is documented in `app/demo_data/exchange_rates.py`.
"""

import hashlib
import re
import shutil
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import SessionLocal, create_db_engine
from app.demo_data import SEED_TIMESTAMP, SEED_VERSION, exchange_rates
from app.demo_data.access import ROLES
from app.demo_data.seed import run_seed
from app.engines.errors import DocumentError
from app.engines.fx_rates import rate_for
from app.models import ChartOfAccount, ExchangeRate, Permission, SystemSetting

DEMO_PASSWORD = "unit-test-password-1"
DEMO_DATE = date(2026, 11, 16)
REPO = Path(__file__).resolve().parents[2]
BAR = REPO / "docs" / "financial-rules" / "bar"
PLAN = REPO / "docs" / "architecture" / "day-05-plan.md"

NO_TRANSACTION_TABLES = (
    "fx_revaluations",
    "fx_revaluation_lines",
    "contracts",
    "contract_milestones",
    "fx_transactions",
    "intercompany_transactions",
    "bank_statements",
    "bank_transactions",
    "reconciliation_sessions",
    "journal_headers",
    "journal_lines",
    "ledger_entries",
    "journal_sequences",
    "payment_batches",
    "customer_receipts",
    "audit_logs",
)
DEMO_PAIRS = {
    ("USD", "GBP"),
    ("AED", "GBP"),
    ("GBP", "EUR"),
    ("USD", "EUR"),
    ("AED", "EUR"),
    ("GBP", "AED"),
    ("EUR", "AED"),
    ("USD", "AED"),
}
FIRST_DAY, LAST_DAY = date(2026, 9, 30), date(2026, 11, 30)
RATE_TRIGGERS = ("trg_exchange_rates_no_update", "trg_exchange_rates_no_delete")


@pytest.fixture(scope="module")
def seeded_template(tmp_path_factory) -> Path:
    from alembic import command
    from alembic.config import Config

    from app.demo_data.seed import ALEMBIC_INI

    path = tmp_path_factory.mktemp("seed_day5") / "template.sqlite3"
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


def trigger_names(session: Session) -> list[str]:
    return [
        name
        for (name,) in session.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'trigger' ORDER BY name")
        )
    ]


def demo_rows(session: Session) -> list[ExchangeRate]:
    return list(
        session.scalars(
            select(ExchangeRate)
            .where(ExchangeRate.source == "synthetic_demo")
            .order_by(ExchangeRate.id)
        )
    )


# --- version, counts, ledger -----------------------------------------


def test_seed_version_is_day09_1(seeded):
    assert SEED_VERSION == "day09.1"
    assert (
        seeded.scalar(select(SystemSetting.value).where(SystemSetting.key == "seed.version"))
        == "day09.1"
    )


def test_day5_counts(seeded):
    counts = {
        "chart_of_accounts": 46,
        "permissions": 13 + 21 + 9 + 10 + 8 + 13 + 11 + 16,  # + Day 6, 7, 8, 9
        "role_permissions": 212 + 35 + 22 + 57 + 43 + 54,  # + Day 6, 7, 8, 9 grants
        "exchange_rates": 8 + 496,
        "bank_accounts": 15,
    }
    for table, expected in counts.items():
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == expected, table


def test_no_contracts_revaluations_fx_ic_records_or_journals_are_seeded(seeded):
    for table in NO_TRANSACTION_TABLES:
        assert seeded.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


# --- chart -----------------------------------------


def test_the_two_intercompany_accounts_are_added_and_the_rest_is_untouched(seeded):
    rows = {row.code: row for row in seeded.scalars(select(ChartOfAccount))}
    assert len(rows) == 46
    receivable, payable = rows["1300"], rows["2300"]
    assert (receivable.name, receivable.account_type, receivable.normal_side) == (
        "Intercompany receivable",
        "asset",
        "Dr",
    )
    assert (payable.name, payable.account_type, payable.normal_side) == (
        "Intercompany payable",
        "liability",
        "Cr",
    )
    for row in (receivable, payable):
        assert (row.is_active, row.is_contra, row.control_type) == (True, False, None)
    assert rows["1010"].name == "Bank – GBP operating account"
    assert rows["1030"].name == "Bank – AED operating account"
    assert rows["7200"].account_type == "finance"


# --- permissions -----------------------------------------


def _plan_grants() -> dict[str, set[str]]:
    section = PLAN.read_text(encoding="utf-8").split("### Permissions added on Day 5")[1]
    section = section.split("\n## ")[0]
    every_role = {role["code"] for role in ROLES}
    grants: dict[str, set[str]] = {}
    for line in section.splitlines():
        match = re.match(r"^\| `([a-z._]+)`[^|]*\| ([^|]+) \|$", line)
        if not match:
            continue
        code, roles = match.group(1), match.group(2).strip()
        if roles.startswith("every role except"):
            grants[code] = every_role - set(re.findall(r"[A-Z_]{4,}", roles))
        else:
            grants[code] = {role.strip() for role in roles.split(",")}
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


def test_day5_permissions_and_grants_equal_the_plan_table(seeded):
    plan = _plan_grants()
    assert set(plan) == {
        "fx.read",
        "fx.rates.manage",
        "fx.revaluations.prepare",
        "fx.revaluations.approve",
        "treasury.transactions.prepare",
        "treasury.transactions.approve",
        "treasury.intercompany.prepare",
        "treasury.intercompany.approve",
        "contracts.read",
        "contracts.manage",
    }
    holders = _holders(seeded)
    for code, roles in plan.items():
        assert holders.get(code) == roles, code
    assert sum(len(roles) for roles in plan.values()) == 35
    assert seeded.scalar(text("SELECT count(*) FROM role_permissions")) == (
        212 + 35 + 22 + 57 + 43 + 54
    )
    for code in plan:
        assert not holders[code] & {"SYS_ADMIN", "EMPLOYEE"}, code
    read_only = {"fx.read", "contracts.read"}
    assert not any("AUDITOR" in holders[code] for code in plan if code not in read_only)
    assert all("AUDITOR" in holders[code] for code in read_only)


def test_fx_rates_read_is_unchanged_and_still_reads_rates(seeded):
    holders = _holders(seeded)
    assert holders["fx.rates.read"] == {role["code"] for role in ROLES} - {"SYS_ADMIN", "EMPLOYEE"}


def test_day5_permission_modules(seeded):
    modules = dict(seeded.execute(select(Permission.code, Permission.module)).all())
    assert {code: module for code, module in modules.items() if code.startswith("fx.")} == {
        "fx.rates.read": "fx",
        "fx.read": "fx",
        "fx.rates.manage": "fx",
        "fx.revaluations.prepare": "fx",
        "fx.revaluations.approve": "fx",
    }
    assert modules["treasury.transactions.approve"] == modules["treasury.intercompany.approve"]
    assert modules["contracts.read"] == modules["contracts.manage"] == "contracts"


def test_preparing_and_approving_are_judged_by_different_permissions(seeded):
    plan = _plan_grants()
    assert not plan["treasury.transactions.prepare"] & plan["treasury.transactions.approve"]
    assert not plan["treasury.intercompany.prepare"] & plan["treasury.intercompany.approve"]
    assert plan["treasury.intercompany.approve"] == {"GROUP_FD", "FD"}


# --- synthetic demo rates -----------------------------------------


def test_the_demo_rates_are_one_per_pair_per_day_2026_09_30_to_2026_11_30(seeded):
    rows = demo_rows(seeded)
    assert len(rows) == 8 * 62 == exchange_rates.DEMO_RATE_COUNT
    days = {FIRST_DAY + timedelta(days=offset) for offset in range(62)}
    assert max(days) == LAST_DAY
    assert {(row.from_currency, row.to_currency) for row in rows} == DEMO_PAIRS
    for pair in DEMO_PAIRS:
        assert sorted(
            row.rate_date for row in rows if (row.from_currency, row.to_currency) == pair
        ) == sorted(days)
    assert {row.source for row in rows} == {"synthetic_demo"}
    assert all(row.created_by_user_id is None for row in rows)
    assert all(row.created_at == SEED_TIMESTAMP for row in rows)
    for row in rows:
        assert re.fullmatch(r"\d+\.\d{4}", row.rate), row.rate
        assert Decimal(row.rate) > 0


def test_month_end_days_are_closing_rates_and_every_other_day_is_daily(seeded):
    closing = {row.rate_date for row in demo_rows(seeded) if row.rate_type == "closing"}
    assert closing == {date(2026, 9, 30), date(2026, 10, 31), date(2026, 11, 30)}
    assert {row.rate_type for row in demo_rows(seeded)} == {"daily", "closing"}
    assert sum(1 for row in demo_rows(seeded) if row.rate_type == "closing") == 3 * 8


def test_the_usd_aed_rate_is_the_fixed_peg_on_every_day(seeded):
    rates = {
        row.rate
        for row in demo_rows(seeded)
        if (row.from_currency, row.to_currency) == ("USD", "AED")
    }
    assert rates == {"3.6725"}


def test_the_demo_rates_are_cross_consistent_every_day(seeded):
    """Each day: USD->EUR = USD->GBP x GBP->EUR and AED->GBP x 3.6725 = USD->GBP, within the
    rounding of 4 dp rates; the implied EUR/GBP stays around 0.87 (the plan's 'around')."""
    by_day: dict[date, dict[tuple[str, str], Decimal]] = {}
    for row in demo_rows(seeded):
        by_day.setdefault(row.rate_date, {})[(row.from_currency, row.to_currency)] = Decimal(
            row.rate
        )
    assert len(by_day) == 62
    for day, rate in by_day.items():
        assert abs(rate["USD", "GBP"] * rate["GBP", "EUR"] - rate["USD", "EUR"]) < Decimal(
            "0.0006"
        ), day
        assert abs(rate["AED", "GBP"] * Decimal("3.6725") - rate["USD", "GBP"]) < Decimal(
            "0.0003"
        ), day
        assert abs(rate["AED", "EUR"] * Decimal("3.6725") - rate["USD", "EUR"]) < Decimal(
            "0.0006"
        ), day
        assert abs(rate["GBP", "AED"] * rate["USD", "GBP"] - Decimal("3.6725")) < Decimal(
            "0.0006"
        ), day
        assert abs(rate["EUR", "AED"] * rate["AED", "EUR"] - 1) < Decimal("0.0005"), day
        assert Decimal("0.85") < 1 / rate["GBP", "EUR"] < Decimal("0.89"), day
        assert Decimal("0.77") < rate["USD", "GBP"] < Decimal("0.81"), day


def test_the_movement_is_small_and_smooth_not_random(seeded):
    for pair in sorted(DEMO_PAIRS - {("USD", "AED")}):
        series = [
            Decimal(row.rate)
            for row in demo_rows(seeded)
            if (row.from_currency, row.to_currency) == pair
        ]
        steps = [abs(b - a) / a for a, b in zip(series, series[1:], strict=False)]
        assert max(steps) < Decimal("0.004"), pair  # under 0.4% a day
        assert max(series) / min(series) < Decimal("1.06"), pair  # within a few per cent in all
        assert len(set(series)) > 15, pair  # it does move


def test_a_few_pinned_demo_rates_guard_the_documented_formula(seeded):
    """Regression pins of the synthetic generator (not bar figures): any change to the formula in
    exchange_rates.py must be a deliberate change here and in DEMO_DATA_SPECIFICATION.md."""
    found = {
        (row.from_currency, row.to_currency, row.rate_date.isoformat()): row.rate
        for row in demo_rows(seeded)
    }
    assert found["USD", "GBP", "2026-09-30"] == "0.7900"
    assert found["AED", "GBP", "2026-09-30"] == "0.2151"
    assert found["GBP", "EUR", "2026-09-30"] == "1.1494"
    assert found["USD", "GBP", "2026-10-31"] == "0.7810"
    assert found["GBP", "AED", "2026-10-31"] == "4.7025"
    assert found["EUR", "AED", "2026-11-30"] == "3.9764"


def test_the_generator_is_a_pure_function_of_the_date():
    first = exchange_rates.demo_rows()
    assert first == exchange_rates.demo_rows()
    assert len(first) == 496
    assert exchange_rates.demo_rates_on(date(2026, 10, 15)) == exchange_rates.demo_rates_on(
        date(2026, 10, 15)
    )
    assert exchange_rates.demo_rate_type(date(2026, 11, 29)) == "daily"
    assert exchange_rates.demo_rate_type(date(2026, 11, 30)) == "closing"


def test_no_eurgbp_row_is_added_the_eight_bar_rates_stay_the_only_ones(seeded):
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
    assert {row.source for row in rows} == {"synthetic_bar"}
    assert (
        seeded.scalar(
            select(func.count())
            .select_from(ExchangeRate)
            .where(ExchangeRate.source == "synthetic_bar")
        )
        == 8
    )


def test_the_demo_pairs_are_never_eurgbp_and_never_a_same_currency_pair():
    assert ("EUR", "GBP") not in set(exchange_rates.DEMO_PAIRS)
    assert all(a != b for a, b in exchange_rates.DEMO_PAIRS)
    assert set(exchange_rates.DEMO_PAIRS) == DEMO_PAIRS


def test_lookup_stays_exact_date_a_demo_pair_outside_the_range_is_not_found(seeded):
    assert rate_for(seeded, "USD", "GBP", date(2026, 10, 31)).startswith("0.")
    assert rate_for(seeded, "GBP", "AED", date(2026, 11, 30)) == "4.6136"
    for day in (date(2026, 9, 29), date(2026, 12, 1)):
        with pytest.raises(DocumentError) as caught:
            rate_for(seeded, "USD", "GBP", day)
        assert caught.value.code == "rate_not_found"
    with pytest.raises(DocumentError) as caught:  # EURGBP has only the 8 bar days
        rate_for(seeded, "EUR", "GBP", date(2026, 10, 12))
    assert caught.value.code == "rate_not_found"
    with pytest.raises(
        DocumentError
    ) as caught:  # no inverse derivation: EURGBP 2026-10-31 is a bar row
        rate_for(seeded, "GBP", "USD", date(2026, 10, 31))
    assert caught.value.code == "rate_not_found"


# --- determinism and reset -----------------------------------------


def test_two_resets_give_identical_tables_by_sha256(engine):
    digests = []
    for reset in (False, True, True):
        report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=reset)
        assert report.ok
        with SessionLocal(bind=engine) as session:
            digests.append(table_digest(session))
    assert digests[0] == digests[1] == digests[2]


def test_the_insert_only_rate_triggers_exist_after_the_seed_and_refuse_edits(seeded):
    assert set(RATE_TRIGGERS) <= set(trigger_names(seeded))
    with pytest.raises(Exception, match="insert-only|immutable|cannot|refus"):
        seeded.execute(text("UPDATE exchange_rates SET rate = '9.9999' WHERE id = 1"))
    seeded.rollback()
    with pytest.raises(Exception, match="insert-only|immutable|cannot|refus"):
        seeded.execute(text("DELETE FROM exchange_rates WHERE id = 1"))
    seeded.rollback()


def test_reset_clears_the_insert_only_rates_restores_the_triggers_and_reseeds_identically(
    engine,
):
    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        clean = table_digest(session)
        triggers = trigger_names(session)
        assert set(RATE_TRIGGERS) <= set(triggers)
        # a manually entered rate, as the Day 5 app would insert it
        session.execute(
            text(
                "INSERT INTO exchange_rates (from_currency, to_currency, rate_date, rate, "
                "rate_type, source, created_by_user_id, created_at) VALUES "
                "('USD', 'GBP', '2026-12-15', '0.8000', 'daily', 'manual', 1, "
                "'2026-12-15 09:00:00')"
            )
        )
        session.commit()
        assert session.scalar(select(func.count()).select_from(ExchangeRate)) == 505
    report = run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True)
    assert report.ok
    with SessionLocal(bind=engine) as session:
        assert table_digest(session) == clean
        assert session.scalar(select(func.count()).select_from(ExchangeRate)) == 504
        assert trigger_names(session) == triggers  # every trigger is back, none left disabled
        with pytest.raises(Exception, match="insert-only|immutable|cannot|refus"):
            session.execute(text("DELETE FROM exchange_rates WHERE id = 1"))
        session.rollback()


def test_a_failed_reset_rolls_back_rates_and_triggers_together(engine, monkeypatch):
    from app.demo_data import seed as seed_module

    run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=False)
    with SessionLocal(bind=engine) as session:
        before = table_digest(session)
        triggers = trigger_names(session)

    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated failure after the reset deleted every row")

    monkeypatch.setattr(seed_module.exchange_rates, "insert_exchange_rates", boom)
    with pytest.raises(RuntimeError, match="simulated"):
        run_seed(engine, DEMO_DATE, DEMO_PASSWORD, reset=True)
    with SessionLocal(bind=engine) as session:
        assert table_digest(session) == before
        assert trigger_names(session) == triggers
