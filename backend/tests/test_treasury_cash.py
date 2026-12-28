"""Day 5 P4: the cash position per account, company and group (AC12)."""

from datetime import datetime, timedelta

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import select

from app.engines.errors import DocumentError
from app.engines.fx.revaluation import approve_fx_revaluation, prepare_fx_revaluation
from app.engines.treasury import (
    approve_intercompany,
    bank_balances,
    cash_position,
    create_intercompany,
)
from app.models import BankStatement, ReconciliationSession
from app.models.banking import SESSION_SNAPSHOT_COLUMNS

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

RATES = ap_world.bar_rates()
OCT = [d for d, _ in RATES if (d.year, d.month) == (RATES[-1][0].year, RATES[-1][0].month)]
FUND_DAY, AS_AT = OCT[0], OCT[-1]
GBP_FUNDS, EUR_FUNDS = 250_000_000, 100_000_000
NO_GROUP_RATE_DAY = AS_AT + timedelta(days=1)  # no EURGBP rate row exists for it


def _mcuk(ap):
    gbp, eur = tw.gbp_bank(ap), tw.eur_bank(ap)
    tw.fund(ap, gbp, GBP_FUNDS, FUND_DAY)
    tw.fund(ap, eur, EUR_FUNDS, FUND_DAY)
    return gbp, eur


def _by_code(company):
    return {account.code: account for account in company.accounts}


def _revalue_october(ap):
    revaluation = prepare_fx_revaluation(
        ap.session, ap.u(tw.REVALUATION_PREPARER), ap.mcuk, tw.period_id(ap, "MCUK", AS_AT)
    )
    approve_fx_revaluation(ap.session, ap.u(tw.REVALUATION_APPROVER), revaluation.id)
    ap.session.commit()


def _statement(ap, bank, closing, period_end, reference="STMT"):
    statement = BankStatement(
        company_id=bank.company_id,
        bank_account_id=bank.id,
        statement_reference=reference,
        period_start=period_end.replace(day=1),
        period_end=period_end,
        opening_balance_minor=0,
        closing_balance_minor=closing,
        file_name=f"{reference}.csv",
        file_sha256=(reference.encode().hex() * 64)[:64],
        rows_imported=0,
        duplicates_excluded=0,
        imported_by_user_id=ap.preparer,
    )
    ap.session.add(statement)
    ap.session.flush()
    return statement


def test_per_account_balance_carrying_statement_and_reconciliation(ap):
    gbp, eur = _mcuk(ap)
    stmt = _statement(ap, eur, 99_999_000, FUND_DAY)
    later = _statement(ap, eur, 12_345, AS_AT, reference="LATER")
    session = ReconciliationSession(
        company_id=ap.mcuk,
        bank_account_id=eur.id,
        statement_id=stmt.id,
        session_number="BR-TEST-0001",
        period_start=stmt.period_start,
        period_end=stmt.period_end,
        status="closed",
        prepared_by_user_id=ap.u("hannah.doyle"),
        submitted_by_user_id=ap.u("james.holloway"),
        submitted_at=datetime(2026, 10, 6),
        signed_off_by_user_id=ap.u("richard.ashworth"),
        signed_off_at=datetime(2026, 10, 7),
        **dict.fromkeys(SESSION_SNAPSHOT_COLUMNS, 0),
    )
    ap.session.add(session)
    ap.session.commit()

    report = cash_position(ap.session, [ap.mcuk], AS_AT)
    (company,) = report.companies
    accounts = _by_code(company)
    assert company.functional_currency == "GBP" and report.group_currency == "GBP"
    assert (
        accounts["BA-UK-GBP-01"].balance_minor
        == GBP_FUNDS
        == accounts["BA-UK-GBP-01"].carrying_minor
    )
    rate = tw.rate_on(FUND_DAY)  # the EUR funding was received at the rate of its day
    assert accounts["BA-UK-EUR-01"].balance_minor == EUR_FUNDS
    assert accounts["BA-UK-EUR-01"].carrying_minor == tw.half_up(EUR_FUNDS, rate)
    assert accounts["BA-UK-EUR-01"].gl_account_code == "1020"
    assert accounts["BA-UK-EUR-01"].currency_code == "EUR"
    assert (
        accounts["BA-UK-EUR-01"].latest_statement_closing_minor == 12_345
    )  # the latest period end
    assert accounts["BA-UK-EUR-01"].latest_statement_date == later.period_end == AS_AT
    assert accounts["BA-UK-EUR-01"].last_reconciled_period_end == stmt.period_end
    assert accounts["BA-UK-GBP-01"].latest_statement_closing_minor is None
    assert accounts["BA-UK-GBP-01"].last_reconciled_period_end is None
    assert company.total_functional_minor == GBP_FUNDS + accounts["BA-UK-EUR-01"].carrying_minor
    # same functional and group currency: no conversion, and the group total is the company total
    assert company.rate_to_group == "1.0000"
    assert company.total_group_minor == company.total_functional_minor == report.group_total_minor
    assert report.missing_rates == []

    # as at before the later statement and the reconciliation only the earlier facts exist
    day_before = max(d for d, _ in RATES if d < AS_AT)
    earlier = cash_position(ap.session, [ap.mcuk], day_before).companies[0]
    assert _by_code(earlier)["BA-UK-EUR-01"].latest_statement_closing_minor == 99_999_000


def test_revaluation_lines_change_the_carrying_amount_not_the_balance(ap):
    _, eur = _mcuk(ap)
    before = _by_code(cash_position(ap.session, [ap.mcuk], AS_AT).companies[0])["BA-UK-EUR-01"]
    _revalue_october(ap)
    after = _by_code(cash_position(ap.session, [ap.mcuk], AS_AT).companies[0])["BA-UK-EUR-01"]
    assert after.balance_minor == before.balance_minor == EUR_FUNDS  # revaluation lines excluded
    assert after.carrying_minor == tw.half_up(
        EUR_FUNDS, tw.rate_on(AS_AT)
    )  # carrying includes them
    assert after.carrying_minor != before.carrying_minor
    assert bank_balances(ap.session, eur, AS_AT) == (after.balance_minor, after.carrying_minor)
    # at a date before the revaluation date the carrying amount is the earlier one
    earlier = _by_code(cash_position(ap.session, [ap.mcuk], FUND_DAY).companies[0])["BA-UK-EUR-01"]
    assert earlier.carrying_minor == before.carrying_minor


def _group(ap):
    """MCUK as above, and MIEG (functional EUR) holding GBP funding received by intercompany."""
    mcuk_gbp, _ = _mcuk(ap)
    mieg_gbp = tw.gbp_bank(ap, "MIEG")
    tw.foreign_rate(ap, "GBP", "EUR", AS_AT, "1.1500")
    record = create_intercompany(
        ap.session,
        ap.u("oliver.grant"),
        {
            "from_company_id": ap.mcuk,
            "to_company_id": ap.company_ids["MIEG"],
            "transaction_date": AS_AT,
            "currency_code": "GBP",
            "amount_minor": 20_000_000,
            "from_bank_account_id": mcuk_gbp.id,
            "to_bank_account_id": mieg_gbp.id,
            "description": "Funding",
        },
    )
    approve_intercompany(ap.session, ap.u("james.holloway"), record.id)
    ap.session.commit()
    return record


def test_group_total_in_gbp_when_every_rate_exists(ap):
    _group(ap)
    ids = [ap.mcuk, ap.company_ids["MIEG"], ap.company_ids["MPME"]]
    report = cash_position(ap.session, ids, AS_AT)
    assert [c.code for c in report.companies] == ["MCUK", "MIEG", "MPME"]
    mcuk, mieg, mpme = report.companies
    # MIEG is in EUR: 20,000,000 GBP received at 1.1500 = 23,000,000 EUR carrying
    assert mieg.functional_currency == "EUR"
    assert mieg.total_functional_minor == tw.half_up(20_000_000, "1.1500")
    assert _by_code(mieg)["BA-EU-GBP-01"].balance_minor == 20_000_000  # in the account currency
    assert mieg.rate_to_group == tw.rate_on(AS_AT)
    assert mieg.total_group_minor == tw.half_up(mieg.total_functional_minor, tw.rate_on(AS_AT))
    # MPME holds nothing: no AED rate is needed for a zero total
    assert (
        mpme.total_functional_minor == 0
        and mpme.total_group_minor == 0
        and mpme.rate_to_group is None
    )
    assert report.missing_rates == []
    assert report.group_total_minor == sum(c.total_group_minor for c in report.companies)
    assert _by_code(mcuk)["BA-UK-GBP-01"].balance_minor == GBP_FUNDS - 20_000_000  # the lender paid


def test_group_total_is_none_and_the_missing_pairs_are_listed_without_a_rate(ap):
    _group(ap)
    ids = [ap.mcuk, ap.company_ids["MIEG"]]
    report = cash_position(ap.session, ids, NO_GROUP_RATE_DAY)
    assert report.group_total_minor is None
    assert report.missing_rates == [f"EURGBP on {NO_GROUP_RATE_DAY.isoformat()}"]
    mcuk, mieg = report.companies
    assert mieg.rate_to_group is None and mieg.total_group_minor is None
    assert mcuk.total_group_minor == mcuk.total_functional_minor  # the other companies still show
    assert mieg.total_functional_minor > 0


def test_a_company_view_does_not_need_other_companies_rates(ap):
    _group(ap)
    report = cash_position(ap.session, [ap.mcuk], NO_GROUP_RATE_DAY)
    assert report.group_total_minor == report.companies[0].total_functional_minor
    assert report.missing_rates == []


def test_inactive_accounts_are_listed_only_while_they_hold_money(ap):
    gbp, eur = _mcuk(ap)
    other = ap_world.add_bank_account(
        ap.session, ap.mcuk, code="BA-UK-GBP-03", currency="GBP", gl_code="1012", active=False
    )
    codes = [a.code for a in cash_position(ap.session, [ap.mcuk], AS_AT).companies[0].accounts]
    assert other.code not in codes
    eur.is_active = False
    ap.session.flush()
    codes = [a.code for a in cash_position(ap.session, [ap.mcuk], AS_AT).companies[0].accounts]
    assert eur.code in codes  # inactive but still holds money


def test_validation(ap):
    with pytest.raises(DocumentError) as raised:
        cash_position(ap.session, [ap.mcuk, 9999], AS_AT)
    assert raised.value.http_status == 404
    with pytest.raises(DocumentError) as raised:
        cash_position(ap.session, [ap.mcuk], "2026-10-31")
    assert raised.value.code == "invalid_date"
    assert cash_position(ap.session, [], AS_AT).companies == []
    assert not ap.session.scalars(select(BankStatement)).all()
