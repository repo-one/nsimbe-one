"""Treasury views (Day 5): the cash position, the liquidity forecast and the bank accounts a
payment batch or receipt may settle through.

Read-only. Permissions are per company; the group cash position lists only the companies where the
caller holds `fx.read`.
"""

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.settlement import default_bank_account
from app.engines.treasury import cash as cash_engine
from app.engines.treasury import liquidity as liquidity_engine
from app.models import BankAccount, ChartOfAccount, Company
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import treasury as schemas
from app.services.documents import require_any, run
from app.services.errors import ApiError, not_found

CURRENCY_CODE = re.compile(r"[A-Z]{3}")


def _cash_company(company: cash_engine.CashCompany, group_currency: str) -> schemas.CashCompany:
    return schemas.CashCompany(
        company=schemas.CompanyCodeRef(
            id=company.company_id, code=company.code, short_name=company.short_name
        ),
        functional_currency=company.functional_currency,
        accounts=[
            schemas.CashAccount(
                bank_account=schemas.CashBankRef(
                    id=a.bank_account_id,
                    code=a.code,
                    name=a.name,
                    currency_code=a.currency_code,
                    gl_account_code=a.gl_account_code,
                ),
                balance_minor=a.balance_minor,
                carrying_minor=a.carrying_minor,
                latest_statement_closing_minor=a.latest_statement_closing_minor,
                latest_statement_date=a.latest_statement_date,
                last_reconciled_period_end=a.last_reconciled_period_end,
            )
            for a in company.accounts
        ],
        total_functional_minor=company.total_functional_minor,
        # null when the company's currency is the group's, or when no rate exists
        rate_to_group=None
        if company.functional_currency == group_currency
        else company.rate_to_group,
        total_group_minor=company.total_group_minor,
    )


def cash_position(
    db: Session, access: AccessContext, company_id: int | None, as_at: date
) -> schemas.CashPosition:
    """One company (`fx.read` there) or, with no company, every company where the caller holds
    `fx.read` (an empty list when there is none)."""
    if company_id is not None:
        require_any(access, company_id, codes.FX_READ)
        ids = [company_id]
    else:
        ids = sorted(
            c for c in access.accessible_company_ids if codes.FX_READ in access.permissions_for(c)
        )
    report = run(db, lambda: cash_engine.cash_position(db, ids, as_at))
    return schemas.CashPosition(
        scope="company" if company_id is not None else "group",
        as_at=report.as_at,
        companies=[_cash_company(c, report.group_currency) for c in report.companies],
        group_currency=report.group_currency,
        group_total_minor=report.group_total_minor if company_id is None and ids else None,
        missing_rates=report.missing_rates,
    )


def liquidity_forecast(
    db: Session, access: AccessContext, company_id: int, as_at: date, weeks: int
) -> schemas.LiquidityForecast:
    require_any(access, company_id, codes.FX_READ)
    forecast = run(db, lambda: liquidity_engine.forecast_liquidity(db, company_id, as_at, weeks))
    return schemas.LiquidityForecast(
        company_id=forecast.company_id,
        as_at=forecast.as_at,
        weeks=forecast.weeks,
        functional_currency=forecast.functional_currency,
        currencies=[
            schemas.LiquidityCurrency(
                currency_code=c.currency_code,
                opening_cash_minor=c.opening_cash_minor,
                buckets=[
                    schemas.LiquidityBucket(
                        key=b.key,
                        label=b.label,
                        start_date=b.start_date,
                        end_date=b.end_date,
                        opening_minor=b.opening_minor,
                        receipts_minor=b.receipts_minor,
                        payments_minor=b.payments_minor,
                        closing_minor=b.closing_minor,
                    )
                    for b in c.buckets
                ],
                closing_minor=c.closing_minor,
                beyond_horizon_receipts_minor=c.beyond_horizon_receipts_minor,
                beyond_horizon_payments_minor=c.beyond_horizon_payments_minor,
                rate=c.rate,
                opening_functional_minor=c.opening_functional_minor,
                closing_functional_minor=c.closing_functional_minor,
            )
            for c in forecast.currencies
        ],
        total_closing_functional_minor=forecast.total_closing_functional_minor,
        assumptions=forecast.assumptions,
    )


def settlement_bank_accounts(
    db: Session,
    access: AccessContext,
    company_id: int,
    kind: str,
    currencies: list[str],
) -> schemas.SettlementBankAccountList:
    """Active bank accounts of the company a batch (`ap_payment`) or receipt (`ar_receipt`) may
    use: in the functional currency or in any of `currencies` (all active accounts when none is
    given). Needs the AP payment-batch prepare or the AR receipt record permission in the company,
    not `bank.read`."""
    permission = codes.AP_PAYMENTS_PREPARE if kind == "ap_payment" else codes.AR_RECEIPTS_RECORD
    require_any(access, company_id, permission)
    if len(currencies) > 10 or any(not CURRENCY_CODE.fullmatch(c) for c in currencies):
        raise ApiError(422, "invalid_currency", "currency must be a 3-letter code (at most 10).")
    company = db.get(Company, company_id)
    if company is None:
        raise not_found()
    try:
        default_id = default_bank_account(db, company).id
    except DocumentError:
        default_id = None
    usable = {company.functional_currency_code, *currencies} if currencies else None
    rows = db.execute(
        select(BankAccount, ChartOfAccount.code)
        .join(ChartOfAccount, ChartOfAccount.id == BankAccount.gl_account_id)
        .where(BankAccount.company_id == company_id, BankAccount.is_active.is_(True))
        .order_by(BankAccount.code)
    ).all()
    return schemas.SettlementBankAccountList(
        items=[
            schemas.SettlementBankAccount(
                id=bank.id,
                code=bank.code,
                name=bank.name,
                currency_code=bank.currency_code,
                gl_account_code=gl_code,
                is_default=bank.id == default_id,
            )
            for bank, gl_code in rows
            if usable is None or bank.currency_code in usable
        ]
    )
