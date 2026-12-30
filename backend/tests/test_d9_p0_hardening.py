"""Day 9 P0: cross-day hardening the close depends on.

D14 (this file): `subledger_balance` for 2100 / 1100 includes the adjustments of POSTED FX
revaluations, so after E-J1 the sub-ledger still equals the control account. Isolated H worlds of
Day 8 (`h_before_template` = before E-J1's approval and H-J5; `h_statement_template` = H's full
posted set). Figures are read from scenario-H.yaml at run time. The take-on date rule
(B6-P1-3) is tested in test_project_workflow.py, the payroll pay-date rule (B7-P2-1) in
test_payroll_engine.py, the seed's `audit=False` path (B4-P3-3) below.
"""

from datetime import date

import api_factories
import h_world
import pytest
from bar_journeys import H
from sqlalchemy import func, select

from app.demo_data.banking import STANDARD_MAPPING
from app.engines.banking import accounts
from app.engines.banking.balance_sheet import (
    account_support,
    balance_sheet_overview,
    revaluation_adjustment,
    subledger_balance,
)
from app.engines.ledger import queries
from app.models import AuditLog, BankAccount, ChartOfAccount, Company, FinancialPeriod, User

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
h_statement_template = h_world.h_statement_template

CLOSING = {row["account"]: row for row in H["expected"]["closing_trial_balance"]["rows"]}
AS_AT = date.fromisoformat(H["expected"]["closing_trial_balance"]["date"])
COMPANY = H["entity"]


class World:
    def __init__(self, template, directory):
        self.env = api_factories.open_env(template, directory)
        self.company = self.env.company_ids[COMPANY]
        self.db = self.env.session()

    def close(self):
        self.db.close()
        api_factories.close_env(self.env)

    def ledger(self, code: str) -> int:
        return queries.account_balance(self.db, self.company, code, AS_AT)

    def sub(self, code: str) -> int:
        return subledger_balance(self.db, self.company, code, AS_AT)


@pytest.fixture(scope="module")
def before(h_before_template, tmp_path_factory):
    world = World(h_before_template, tmp_path_factory.mktemp("p0_before"))
    yield world
    world.close()


@pytest.fixture(scope="module")
def after(h_statement_template, tmp_path_factory):
    world = World(h_statement_template, tmp_path_factory.mktemp("p0_after"))
    yield world
    world.close()


@pytest.mark.parametrize("code", ["2100", "1100", "1110"])
def test_subledger_equals_the_control_account_before_e_j1(before, code):
    assert before.sub(code) == before.ledger(code)
    assert revaluation_adjustment(before.db, before.company, code, AS_AT) == 0


@pytest.mark.parametrize("code", ["2100", "1100", "1110"])
def test_subledger_equals_the_control_account_after_e_j1(after, code):
    assert after.sub(code) == after.ledger(code)


def test_the_ledger_after_e_j1_is_the_bar_closing_balance(after):
    assert after.ledger("2100") == -CLOSING["2100"]["cr_minor"]
    assert after.ledger("1100") == CLOSING["1100"]["dr_minor"]
    assert after.ledger("1110") == CLOSING["1110"]["dr_minor"]


def test_posted_revaluation_adjustments_are_what_moved(before, after):
    for code in ("2100", "1100"):
        adjustment = revaluation_adjustment(after.db, after.company, code, AS_AT)
        assert adjustment != 0  # E-J1 revalues both accounts
        assert (
            after.sub(code) - before.sub(code)
            == adjustment
            == after.ledger(code) - before.ledger(code)
        )


def test_the_cut_off_is_the_revaluation_date(after):
    day_before = date.fromordinal(AS_AT.toordinal() - 40)
    for code in ("2100", "1100"):
        assert revaluation_adjustment(after.db, after.company, code, day_before) == 0


def test_balance_sheet_reconciliation_shows_no_difference_after_e_j1(after):
    period = after.db.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == after.company,
            FinancialPeriod.start_date <= AS_AT,
            FinancialPeriod.end_date >= AS_AT,
        )
    ).one()
    rows = {
        r["account_code"]: r for r in balance_sheet_overview(after.db, after.company, period.id)
    }
    for code in ("2100", "1100", "1110"):
        assert rows[code]["support_source"] == "subledger"
        assert rows[code]["difference_minor"] == 0, code
    company = after.db.get(Company, after.company)
    account = after.db.scalars(select(ChartOfAccount).where(ChartOfAccount.code == "2100")).one()
    assert account_support(after.db, company, account, period)["difference_minor"] == 0


# --- B4-P3-3: the seed's audit=False path -------------------------------------------------------


def _new_account(db, company_id, code, gl_code):
    return {
        "company_id": company_id,
        "code": code,
        "name": "P0 test account",
        "bank_name": "Test Bank",
        "masked_account_number": "SYN-****7777",
        "currency_code": "GBP",
        "purpose": "operating",
        "gl_account_code": gl_code,
    }


def test_bank_account_creators_audit_unless_told_not_to(after):
    db = after.db
    actor = db.scalar(select(User.id).limit(1))
    used = set(
        db.scalars(select(BankAccount.gl_account_id).where(BankAccount.company_id == after.company))
    )
    free = [
        a.code
        for a in db.scalars(
            select(ChartOfAccount).where(ChartOfAccount.code.like("10%"), ChartOfAccount.is_active)
        )
        if a.id not in used
    ][:2]

    def count():
        db.flush()
        return db.scalar(select(func.count()).select_from(AuditLog))

    start = count()
    silent = accounts.create_bank_account(
        db, actor, _new_account(db, after.company, "BA-UK-GBP-77", free[0]), audit=False
    )
    accounts.create_mapping(db, actor, silent.id, STANDARD_MAPPING, audit=False)
    assert count() == start  # the seed path writes no audit_logs row (and so deletes none)
    loud = accounts.create_bank_account(
        db, actor, _new_account(db, after.company, "BA-UK-GBP-78", free[1])
    )
    accounts.create_mapping(db, actor, loud.id, STANDARD_MAPPING)
    assert count() == start + 3  # account, its rules and the mapping
