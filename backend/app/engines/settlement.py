"""Bank account choice for AP payment batches and AR receipts (Day 5, AC3).

A settlement names a bank account of its company. Default: the company's active operating bank
account in its functional currency (MCUK: BA-UK-GBP-01 on GL 1010, so the Day 3 and bar paths
are unchanged). The bank account must be active, belong to the company, and be in the company's
functional currency or in the currency of the document being settled.

Journal bank line:
- functional-currency bank: the functional amount, converted at the settlement-date rate
  (Day 3: A-J2 line 3, rate 1.0000);
- foreign-currency bank in the document currency: the transaction amount in that currency at the
  settlement-date rate, functional = HALF_UP (K-J2 line 1).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.models import BankAccount, ChartOfAccount, Company


def _err(code: str, message: str, **extra) -> DocumentError:
    return DocumentError(code, message, 422, extra)


def bank_gl_code(session: Session, bank: BankAccount) -> str:
    return session.get(ChartOfAccount, bank.gl_account_id).code


def default_bank_account(session: Session, company: Company) -> BankAccount:
    """The company's active operating bank account in its functional currency (lowest id)."""
    bank = session.scalars(
        select(BankAccount)
        .where(
            BankAccount.company_id == company.id,
            BankAccount.is_active.is_(True),
            BankAccount.purpose == "operating",
            BankAccount.currency_code == company.functional_currency_code,
        )
        .order_by(BankAccount.id)
    ).first()
    if bank is None:
        raise _err(
            "unknown_bank_account",
            f"{company.code} has no active operating bank account in "
            f"{company.functional_currency_code}; choose a bank account.",
        )
    return bank


def resolve_bank_account(
    session: Session,
    company: Company,
    bank_account_id: object = None,
    bank_account_code: object = None,
) -> BankAccount:
    """The bank account a settlement posts to.

    `bank_account_id` wins. `bank_account_code` (the GL code, Day 3 input such as "1010") is still
    accepted: it names the company's active bank account on that GL account. Neither given: the
    default account. 422 `unknown_bank_account` when it is not an active bank account of the
    company.
    """
    if bank_account_id is None and bank_account_code in (None, ""):
        return default_bank_account(session, company)
    if bank_account_id is not None:
        bank = (
            session.get(BankAccount, bank_account_id)
            if isinstance(bank_account_id, int) and not isinstance(bank_account_id, bool)
            else None
        )
        if bank is None or bank.company_id != company.id:
            raise _err(
                "unknown_bank_account",
                f"Bank account {bank_account_id!r} is not a bank account of {company.code}.",
            )
        if bank_account_code not in (None, "") and bank_gl_code(session, bank) != bank_account_code:
            raise _err(
                "unknown_bank_account",
                f"Bank account {bank.code} is on GL {bank_gl_code(session, bank)}, "
                f"not {bank_account_code!r}.",
            )
    else:
        bank = (
            session.scalars(
                select(BankAccount)
                .join(ChartOfAccount, ChartOfAccount.id == BankAccount.gl_account_id)
                .where(
                    BankAccount.company_id == company.id,
                    BankAccount.is_active.is_(True),
                    ChartOfAccount.code == bank_account_code,
                )
                .order_by(BankAccount.id)
            ).first()
            if isinstance(bank_account_code, str)
            else None
        )
        if bank is None:
            raise _err(
                "unknown_bank_account",
                f"{company.code} has no active bank account on GL {bank_account_code!r}.",
            )
    if not bank.is_active:
        raise _err("unknown_bank_account", f"Bank account {bank.code} is not active.")
    return bank


def require_bank_currency(bank: BankAccount, company: Company, currency_code: str) -> None:
    """422 `bank_currency_mismatch` unless the bank account is in the functional currency or in
    the currency of the document(s) settled."""
    if bank.currency_code not in (company.functional_currency_code, currency_code):
        raise _err(
            "bank_currency_mismatch",
            f"Bank account {bank.code} is in {bank.currency_code}; a {currency_code} settlement "
            f"needs a {company.functional_currency_code} or {currency_code} bank account.",
            bank_currency=bank.currency_code,
            document_currency=currency_code,
        )
