"""Liquidity forecast (Day 5 AC12): open receivables and payables by due date, per currency.

`forecast_liquidity(session, company_id, as_at, weeks=13)` (weeks 1-26, else 422 `invalid_weeks`),
computed live, never stored. Per currency (each currency of an active bank account, of an open
receivable or of an open payable; the functional currency first, then alphabetical):

- opening cash: the ledger balances (account currency, revaluation lines excluded) of the company's
  bank accounts in that currency at `as_at`;
- buckets: `overdue` (due before as_at), then `week_1` .. `week_N` (week k covers
  as_at + 7(k-1) .. as_at + 7k - 1). Receipts: APPROVED customer invoices dated <= as_at with an
  outstanding balance (amount due less approved receipts dated <= as_at), at their due date, in the
  invoice currency. Payments: APPROVED supplier invoices dated <= as_at with an open amount (total
  less approved credit notes not yet cleared less released payments; an invoice in an unreleased
  batch is still open), at their due date. Closing of a bucket = opening + receipts - payments; the
  opening of a bucket is the previous closing;
- items due after the last week are not in any bucket; they are totalled in
  `beyond_horizon_receipts_minor` / `beyond_horizon_payments_minor`;
- indicative functional value of the opening and closing cash at the as-at rate of the currency to
  the functional currency (None when no such rate exists).

Assumptions (also returned in `assumptions`): no probability weighting or slippage; the AP open
amount is the current one (the AP engine has no historical view), AR is as at `as_at`; retention
held is not receivable; payroll, tax and other flows arrive with Days 7+ and are not forecast;
committed but unapproved documents are not included.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ap.invoices import calculate_invoice_balance
from app.engines.ar.balances import calculate_outstanding_balance
from app.engines.errors import DocumentError
from app.engines.fx_rates import rate_for
from app.engines.ledger.money import convert_half_up
from app.engines.treasury.cash import bank_balances
from app.models import BankAccount, Company, CustomerInvoice, SupplierInvoice

MIN_WEEKS, MAX_WEEKS = 1, 26
ASSUMPTIONS = (
    "No probability weighting: every open invoice is assumed to be settled on its due date.",
    "Receipts are approved customer invoices dated on or before the as-at date, less approved "
    "receipts; retention held is not receivable.",
    "Payments are approved supplier invoices dated on or before the as-at date that are still "
    "open (not cleared by a released payment batch); the open amount is the current one.",
    "Overdue items are shown in the first bucket as if settled at the as-at date.",
    "Payroll, tax and other flows arrive with Day 7 and later: they are not forecast.",
    "Opening cash is the ledger balance of the company's bank accounts at the as-at date, "
    "per currency; no cross-currency conversion is forecast.",
    "Computed live from the ledger and sub-ledgers; nothing is stored.",
)


@dataclass(frozen=True)
class LiquidityBucket:
    key: str
    label: str
    start_date: date | None
    end_date: date | None
    opening_minor: int
    receipts_minor: int
    payments_minor: int

    @property
    def closing_minor(self) -> int:
        return self.opening_minor + self.receipts_minor - self.payments_minor


@dataclass
class LiquidityCurrency:
    currency_code: str
    opening_cash_minor: int
    buckets: list[LiquidityBucket]
    beyond_horizon_receipts_minor: int = 0
    beyond_horizon_payments_minor: int = 0
    rate: str | None = None
    opening_functional_minor: int | None = None
    closing_functional_minor: int | None = None

    @property
    def closing_minor(self) -> int:
        return self.buckets[-1].closing_minor if self.buckets else self.opening_cash_minor


@dataclass
class LiquidityForecast:
    company_id: int
    as_at: date
    weeks: int
    functional_currency: str
    currencies: list[LiquidityCurrency]
    assumptions: list[str] = field(default_factory=lambda: list(ASSUMPTIONS))
    total_closing_functional_minor: int | None = None


def _open_receivables(
    session: Session, company_id: int, as_at: date
) -> list[tuple[str, date, int]]:
    rows = []
    invoices = session.scalars(
        select(CustomerInvoice).where(
            CustomerInvoice.company_id == company_id,
            CustomerInvoice.status == "approved",
            CustomerInvoice.invoice_date <= as_at,
        )
    )
    for invoice in invoices:
        outstanding = calculate_outstanding_balance(session, invoice.id, as_at).outstanding_minor
        if outstanding > 0:
            rows.append((invoice.currency_code, invoice.due_date, outstanding))
    return rows


def _open_payables(session: Session, company_id: int, as_at: date) -> list[tuple[str, date, int]]:
    rows = []
    invoices = session.scalars(
        select(SupplierInvoice).where(
            SupplierInvoice.company_id == company_id,
            SupplierInvoice.status == "approved",
            SupplierInvoice.invoice_date <= as_at,
        )
    )
    for invoice in invoices:
        open_minor = calculate_invoice_balance(session, invoice.id)["open_minor"]
        if open_minor > 0:
            rows.append((invoice.currency_code, invoice.due_date, open_minor))
    return rows


def forecast_liquidity(
    session: Session, company_id: int, as_at: date, weeks: int = 13
) -> LiquidityForecast:
    """The forecast of a company (see the module docstring)."""
    company = session.get(Company, company_id)
    if company is None:
        raise DocumentError("not_found", "Company not found.", 404)
    if not isinstance(as_at, date) or hasattr(as_at, "hour"):
        raise DocumentError("invalid_date", "as_at must be a date (YYYY-MM-DD).", 422)
    if isinstance(weeks, bool) or not isinstance(weeks, int) or not MIN_WEEKS <= weeks <= MAX_WEEKS:
        raise DocumentError(
            "invalid_weeks", f"weeks must be a whole number from {MIN_WEEKS} to {MAX_WEEKS}.", 422
        )
    functional = company.functional_currency_code
    cash: dict[str, int] = {}
    for bank in session.scalars(select(BankAccount).where(BankAccount.company_id == company_id)):
        balance = bank_balances(session, bank, as_at)[0]
        if bank.is_active or balance:  # an inactive account still holding money counts
            cash[bank.currency_code] = cash.get(bank.currency_code, 0) + balance
    receivables = _open_receivables(session, company_id, as_at)
    payables = _open_payables(session, company_id, as_at)
    currencies = sorted(
        {*cash, *(r[0] for r in receivables), *(p[0] for p in payables)},
        key=lambda code: (code != functional, code),
    )
    horizon_end = as_at + timedelta(days=7 * weeks - 1)

    forecast = LiquidityForecast(company_id, as_at, weeks, functional, [])
    total_functional = 0
    all_rates_exist = True
    for currency in currencies:
        edges: list[tuple[str, str, date | None, date | None]] = [
            ("overdue", "Overdue", None, as_at - timedelta(days=1))
        ]
        for week in range(1, weeks + 1):
            start = as_at + timedelta(days=7 * (week - 1))
            edges.append((f"week_{week}", f"Week {week}", start, start + timedelta(days=6)))
        receipts = dict.fromkeys((edge[0] for edge in edges), 0)
        payments = dict.fromkeys((edge[0] for edge in edges), 0)
        beyond_receipts = beyond_payments = 0

        def bucket_key(due: date) -> str | None:
            if due < as_at:
                return "overdue"
            if due > horizon_end:
                return None
            return f"week_{(due - as_at).days // 7 + 1}"

        for code, due, amount in receivables:
            if code == currency:
                key = bucket_key(due)
                if key is None:
                    beyond_receipts += amount
                else:
                    receipts[key] += amount
        for code, due, amount in payables:
            if code == currency:
                key = bucket_key(due)
                if key is None:
                    beyond_payments += amount
                else:
                    payments[key] += amount

        opening = cash.get(currency, 0)
        buckets = []
        running = opening
        for key, label, start, end in edges:
            bucket = LiquidityBucket(
                key=key,
                label=label,
                start_date=start,
                end_date=end,
                opening_minor=running,
                receipts_minor=receipts[key],
                payments_minor=payments[key],
            )
            buckets.append(bucket)
            running = bucket.closing_minor
        entry = LiquidityCurrency(
            currency_code=currency,
            opening_cash_minor=opening,
            buckets=buckets,
            beyond_horizon_receipts_minor=beyond_receipts,
            beyond_horizon_payments_minor=beyond_payments,
        )
        try:
            entry.rate = rate_for(session, currency, functional, as_at)
            entry.opening_functional_minor = convert_half_up(opening, entry.rate)
            entry.closing_functional_minor = convert_half_up(entry.closing_minor, entry.rate)
            total_functional += entry.closing_functional_minor
        except DocumentError:
            all_rates_exist = False
        forecast.currencies.append(entry)
    forecast.total_closing_functional_minor = total_functional if all_rates_exist else None
    return forecast
