"""Bank accounts, their matching rules and their statement CSV mappings (Day 4, piece P1).

UI-agnostic: a SQLAlchemy session and a user id in, no HTTP, never commits. Every refusal is a
`DocumentError` raised before anything changes. This module also holds the few helpers the other
banking engine modules share (`err`, `audit`, `clean_text`, `as_date`, `as_minor_text`).

Bank account code: `BA-{UK|EU|ME}-{CCY}-{NN}`. The prefix must be the company's (MCUK UK, MIEG EU,
MPME ME) and CCY the account currency. The GL account must be an active asset account of the chart
and is unique per company. The code, company and currency never change; the GL account can change
only while the account has no statement.
"""

import json
import re
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.ledger.service import ENTITY_PREFIXES
from app.models import (
    AuditLog,
    BankAccount,
    BankStatement,
    ChartOfAccount,
    Company,
    Currency,
    ReconciliationRule,
    StatementImportMapping,
)
from app.models.banking import BANK_ACCOUNT_PURPOSES, DATE_FORMATS, DELIMITERS

BANK_CODE = re.compile(r"^BA-(UK|EU|ME)-([A-Z]{3})-(\d{2})\Z")
MASKED_NUMBER = re.compile(r"^SYN-\*{4}\d{4}\Z")
DEFAULT_TOLERANCE_DAYS = 3
DEFAULT_FEE_KEYWORDS = "FEE,CHARGE"
DEFAULT_FEE_ACCOUNT = "6500"
DEFAULT_SUSPENSE_ACCOUNT = "2900"
FEE_ACCOUNT_TYPES = ("expense", "finance")
SUSPENSE_ACCOUNT_TYPES = ("liability", "asset")
BANK_GL_PREFIX = "10"
MAX_MINOR = 10**13
_DELIMITER_ALIASES = {"tab": "\t", "\\t": "\t", "comma": ",", "semicolon": ";"}
_DECIMAL_TEXT = re.compile(r"^[+-]?(\d+|\d{1,3}(,\d{3})+)(\.\d{1,2})?\Z")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")


# --- shared helpers ------------------------------------------------------------------------


def err(code: str, message: str, http_status: int = 422, **extra: Any) -> DocumentError:
    return DocumentError(code, message, http_status, extra)


def audit(
    session: Session,
    user_id: int,
    company_id: int,
    entity_type: str,
    entity_id: int,
    verb: str,
    **detail: Any,
) -> None:
    """One audit_logs row: entity_type = the banking entity, action = `{entity_type}.{verb}`."""
    session.add(
        AuditLog(
            actor_user_id=user_id,
            company_id=company_id,
            action=f"{entity_type}.{verb}",
            entity_type=entity_type,
            entity_id=str(entity_id),
            detail_json=json.dumps(detail, sort_keys=True, default=str) if detail else None,
        )
    )


_write_audit = audit  # the `audit` keyword of the creators below shadows the function name


def clean_text(value: Any, label: str, maximum: int, *, required: bool = True) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise err("invalid_text", f"{label} is required.")
        return None
    if not isinstance(value, str):
        raise err("invalid_text", f"{label} must be text.")
    value = value.strip()
    if len(value) > maximum:
        raise err("invalid_text", f"{label} must be at most {maximum} characters.")
    return value


def as_date(value: Any, label: str, *, required: bool = True) -> date | None:
    if value is None:
        if required:
            raise err("invalid_date", f"{label} is required.")
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _ISO_DATE.match(value.strip()):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise err("invalid_date", f"{label} must be a date (YYYY-MM-DD).")


def decimal_text_to_minor(text: str) -> int | None:
    """`'1,234.50'` -> 123450. Text only, at most 2 dp, optional sign, correct thousands commas.

    Returns None when the text is not an amount in this form (the caller words the error).
    Never uses float; no exponent, NaN or Infinity can get through the pattern.
    """
    cleaned = text.strip()
    if not _DECIMAL_TEXT.match(cleaned):
        return None
    try:
        value = Decimal(cleaned.replace(",", ""))
    except InvalidOperation:  # pragma: no cover - the pattern already excludes this
        return None
    return int(value * 100)


def as_minor_text(value: Any, label: str) -> int:
    """A balance given as a decimal string ('1,611,397.13', '-250.00') to minor units."""
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, str | Decimal):
        raise err("invalid_amount", f"{label} must be a decimal string such as 1250000.00.")
    minor = decimal_text_to_minor(str(value))
    if minor is None:
        raise err(
            "invalid_amount", f"{label} {value!r} must be a decimal amount with at most 2 places."
        )
    if abs(minor) > MAX_MINOR:
        raise err("invalid_amount", f"{label} is too large.")
    return minor


def load(session: Session, model: type, row_id: Any, label: str):
    row = (
        session.get(model, row_id)
        if isinstance(row_id, int) and not isinstance(row_id, bool)
        else None
    )
    if row is None:
        raise err("not_found", f"{label} not found.", 404)
    return row


def company_prefix(company: Company) -> str:
    prefix = ENTITY_PREFIXES.get(company.code)
    if prefix is None:
        raise err(
            "journal_series_missing", f"No document number prefix for company {company.code}.", 500
        )
    return prefix


# --- bank accounts -------------------------------------------------------------------------


def _currency(session: Session, code: Any) -> str:
    currency = session.get(Currency, code) if isinstance(code, str) else None
    if currency is None:
        raise err("unknown_currency", f"Currency {code!r} does not exist.")
    if not currency.is_active:
        raise err("inactive_currency", f"Currency {code} is not active.")
    return currency.code


def _gl_account(session: Session, data: Mapping[str, Any]) -> ChartOfAccount:
    if data.get("gl_account_code") is not None:
        account = session.scalars(
            select(ChartOfAccount).where(ChartOfAccount.code == data["gl_account_code"])
        ).first()
    elif data.get("gl_account_id") is not None:
        account = load(session, ChartOfAccount, data["gl_account_id"], "GL account")
    else:
        raise err("invalid_gl_account", "A GL account (gl_account_code) is required.")
    if account is None:
        raise err(
            "invalid_gl_account", f"GL account {data.get('gl_account_code')!r} does not exist."
        )
    if not account.is_active:
        raise err("invalid_gl_account", f"GL account {account.code} is inactive.")
    if account.account_type != "asset":
        raise err(
            "invalid_gl_account",
            f"GL account {account.code} is a {account.account_type} account; a bank account needs "
            "an asset account.",
        )
    return account


def validate_bank_account_code(code: Any, company: Company, currency_code: str) -> str:
    """`BA-{UK|EU|ME}-{CCY}-{NN}`: company prefix and account currency must agree with the code."""
    match = BANK_CODE.match(code) if isinstance(code, str) else None
    if match is None:
        raise err(
            "invalid_bank_account_code",
            f"Bank account code {code!r} must look like BA-UK-GBP-01: BA, the company prefix "
            "(UK, EU or ME), the currency and a two-digit number.",
        )
    prefix = company_prefix(company)
    if match.group(1) != prefix:
        raise err(
            "invalid_bank_account_code",
            f"Bank account code {code} must use the prefix {prefix} of company {company.code}.",
        )
    if match.group(2) != currency_code:
        raise err(
            "invalid_bank_account_code",
            f"Bank account code {code} names currency {match.group(2)} but the account is in "
            f"{currency_code}.",
        )
    return code


def _purpose(value: Any) -> str:
    if value not in BANK_ACCOUNT_PURPOSES:
        raise err("invalid_purpose", f"Purpose must be one of {', '.join(BANK_ACCOUNT_PURPOSES)}.")
    return value


def _masked_number(value: Any) -> str:
    text = clean_text(value, "Masked account number", 20)
    if not MASKED_NUMBER.match(text or ""):
        raise err(
            "invalid_masked_number",
            "The masked account number must be synthetic, written SYN-****NNNN (four digits).",
        )
    return text  # type: ignore[return-value]


def _gl_taken(
    session: Session, company_id: int, gl_account_id: int, exclude_id: int | None
) -> bool:
    query = select(BankAccount.id).where(
        BankAccount.company_id == company_id, BankAccount.gl_account_id == gl_account_id
    )
    if exclude_id is not None:
        query = query.where(BankAccount.id != exclude_id)
    return session.scalars(query).first() is not None


def create_bank_account(
    session: Session, user_id: int, data: Mapping[str, Any], *, audit: bool = True
) -> BankAccount:
    """Create a bank account and its reconciliation rules (defaults unless `rules` is given).

    `audit=False` writes no audit_logs row (for the seed baseline only, which is not a user
    action; audit_logs is insert-only so the seed must never create-then-delete rows).

    Needs company_id, code, name, bank_name, masked_account_number (`SYN-****NNNN`), currency_code,
    purpose and gl_account_code (or gl_account_id); opened_on and is_active are optional.
    """
    company = load(session, Company, data.get("company_id"), "Company")
    currency_code = _currency(session, data.get("currency_code"))
    code = validate_bank_account_code(data.get("code"), company, currency_code)
    if session.scalars(select(BankAccount.id).where(BankAccount.code == code)).first() is not None:
        raise err("duplicate_code", f"Bank account code {code} is already used.", 409)
    gl_account = _gl_account(session, data)
    if _gl_taken(session, company.id, gl_account.id, None):
        raise err(
            "duplicate_gl_account",
            f"GL account {gl_account.code} already belongs to a bank account of {company.code}.",
            409,
        )
    account = BankAccount(
        company_id=company.id,
        code=code,
        name=clean_text(data.get("name"), "Name", 100),
        bank_name=clean_text(data.get("bank_name"), "Bank name", 100),
        masked_account_number=_masked_number(data.get("masked_account_number")),
        currency_code=currency_code,
        purpose=_purpose(data.get("purpose")),
        gl_account_id=gl_account.id,
        is_active=bool(data.get("is_active", True)),
        opened_on=as_date(data.get("opened_on"), "Opened on", required=False),
    )
    session.add(account)
    session.flush()
    if audit:
        _write_audit(
            session,
            user_id,
            company.id,
            "bank_account",
            account.id,
            "created",
            code=code,
            gl_account=gl_account.code,
            currency=currency_code,
        )
    create_reconciliation_rules(session, user_id, account.id, data.get("rules") or {}, audit=audit)
    return account


def update_bank_account(
    session: Session, user_id: int, bank_account_id: int, data: Mapping[str, Any]
) -> BankAccount:
    """Change name, bank name, masked number, purpose, opened_on, active flag or GL account.

    Code, company and currency are fixed. The GL account is fixed once a statement exists.
    """
    account = load(session, BankAccount, bank_account_id, "Bank account")
    for field in ("code", "company_id", "currency_code"):
        if field in data and data[field] != getattr(account, field):
            raise err("immutable_field", f"{field} cannot be changed.")
    changes: dict[str, Any] = {}
    if "name" in data:
        changes["name"] = clean_text(data["name"], "Name", 100)
    if "bank_name" in data:
        changes["bank_name"] = clean_text(data["bank_name"], "Bank name", 100)
    if "masked_account_number" in data:
        changes["masked_account_number"] = _masked_number(data["masked_account_number"])
    if "purpose" in data:
        changes["purpose"] = _purpose(data["purpose"])
    if "opened_on" in data:
        changes["opened_on"] = as_date(data["opened_on"], "Opened on", required=False)
    if "is_active" in data:
        changes["is_active"] = bool(data["is_active"])
    if "gl_account_code" in data or "gl_account_id" in data:
        gl_account = _gl_account(session, data)
        if gl_account.id != account.gl_account_id:
            if (
                session.scalars(
                    select(BankStatement.id).where(BankStatement.bank_account_id == account.id)
                ).first()
                is not None
            ):
                raise err(
                    "gl_account_locked",
                    "The GL account cannot change once the bank account has statements.",
                    409,
                )
            if _gl_taken(session, account.company_id, gl_account.id, account.id):
                raise err(
                    "duplicate_gl_account",
                    f"GL account {gl_account.code} already belongs to another bank account.",
                    409,
                )
            changes["gl_account_id"] = gl_account.id
    for field, value in changes.items():
        setattr(account, field, value)
    session.flush()
    audit(
        session, user_id, account.company_id, "bank_account", account.id, "updated",
        changed=sorted(changes),
    )  # fmt: skip
    return account


def validate_bank_account(session: Session, bank_account_id: Any, *, active: bool = True):
    """The bank account, or 404 `not_found`; `active=True` also refuses an inactive one (409)."""
    account = load(session, BankAccount, bank_account_id, "Bank account")
    if active and not account.is_active:
        raise err("bank_account_inactive", f"Bank account {account.code} is not active.", 409)
    return account


# --- reconciliation rules ------------------------------------------------------------------


def _rule_account(
    session: Session, code: Any, label: str, types: tuple[str, ...], gl_id: int | None
):
    account = (
        session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == code)).first()
        if isinstance(code, str)
        else None
    )
    if account is None:
        raise err("invalid_rule_account", f"{label} {code!r} does not exist.")
    if not account.is_active:
        raise err("invalid_rule_account", f"{label} {account.code} is inactive.")
    if account.account_type not in types or account.code.startswith(BANK_GL_PREFIX):
        raise err(
            "invalid_rule_account",
            f"{label} {account.code} ({account.account_type}) cannot be used here; allowed "
            f"account types: {', '.join(types)}, and not a bank account.",
        )
    if gl_id is not None and account.id == gl_id:
        raise err("invalid_rule_account", f"{label} cannot be the bank GL account itself.")
    return account


def parse_fee_keywords(value: Any) -> str:
    """Comma-separated keywords, trimmed, upper case, no blanks or duplicates (kept in order)."""
    if not isinstance(value, str):
        raise err("invalid_fee_keywords", "Fee keywords must be text such as FEE,CHARGE.")
    seen: list[str] = []
    for part in value.split(","):
        keyword = re.sub(r"\s+", "", part.upper())
        if keyword and keyword not in seen:
            seen.append(keyword)
    if not seen:
        raise err("invalid_fee_keywords", "At least one fee keyword is required.")
    if len(",".join(seen)) > 200:
        raise err("invalid_fee_keywords", "Fee keywords must total at most 200 characters.")
    return ",".join(seen)


def _tolerance(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 31:
        raise err(
            "invalid_tolerance", "The date tolerance must be a whole number of days, 0 to 31."
        )
    return value


def create_reconciliation_rules(
    session: Session,
    user_id: int,
    bank_account_id: int,
    data: Mapping[str, Any] | None = None,
    *,
    audit: bool = True,
) -> ReconciliationRule:
    """The one rules row of a bank account. Defaults: tolerance 3 days, `FEE,CHARGE`, fee account
    6500, suspense account 2900 (the bar values)."""
    data = data or {}
    account = load(session, BankAccount, bank_account_id, "Bank account")
    if (
        session.scalars(
            select(ReconciliationRule.id).where(ReconciliationRule.bank_account_id == account.id)
        ).first()
        is not None
    ):
        raise err(
            "rules_exist", f"Bank account {account.code} already has reconciliation rules.", 409
        )
    fee = _rule_account(
        session,
        data.get("fee_account_code", DEFAULT_FEE_ACCOUNT),
        "Fee account",
        FEE_ACCOUNT_TYPES,
        account.gl_account_id,
    )
    suspense = _rule_account(
        session,
        data.get("suspense_account_code", DEFAULT_SUSPENSE_ACCOUNT),
        "Suspense account",
        SUSPENSE_ACCOUNT_TYPES,
        account.gl_account_id,
    )
    rules = ReconciliationRule(
        bank_account_id=account.id,
        date_tolerance_days=_tolerance(data.get("date_tolerance_days", DEFAULT_TOLERANCE_DAYS)),
        fee_keywords=parse_fee_keywords(data.get("fee_keywords", DEFAULT_FEE_KEYWORDS)),
        fee_account_id=fee.id,
        suspense_account_id=suspense.id,
    )
    session.add(rules)
    session.flush()
    if audit:
        _write_audit(
            session, user_id, account.company_id, "bank_account", account.id, "rules_created",
            tolerance=rules.date_tolerance_days, fee_keywords=rules.fee_keywords,
            fee_account=fee.code, suspense_account=suspense.code,
        )  # fmt: skip
    return rules


def update_reconciliation_rules(
    session: Session, user_id: int, bank_account_id: int, data: Mapping[str, Any]
) -> ReconciliationRule:
    account = load(session, BankAccount, bank_account_id, "Bank account")
    rules = get_reconciliation_rules(session, account.id)
    changes: dict[str, Any] = {}
    if "date_tolerance_days" in data:
        changes["date_tolerance_days"] = _tolerance(data["date_tolerance_days"])
    if "fee_keywords" in data:
        changes["fee_keywords"] = parse_fee_keywords(data["fee_keywords"])
    if "fee_account_code" in data:
        fee = _rule_account(
            session,
            data["fee_account_code"],
            "Fee account",
            FEE_ACCOUNT_TYPES,
            account.gl_account_id,
        )
        changes["fee_account_id"] = fee.id
    if "suspense_account_code" in data:
        suspense = _rule_account(
            session,
            data["suspense_account_code"],
            "Suspense account",
            SUSPENSE_ACCOUNT_TYPES,
            account.gl_account_id,
        )
        changes["suspense_account_id"] = suspense.id
    for field, value in changes.items():
        setattr(rules, field, value)
    session.flush()
    audit(
        session, user_id, account.company_id, "bank_account", account.id, "rules_updated",
        changed=sorted(changes),
    )  # fmt: skip
    return rules


def get_reconciliation_rules(session: Session, bank_account_id: int) -> ReconciliationRule:
    rules = session.scalars(
        select(ReconciliationRule).where(ReconciliationRule.bank_account_id == bank_account_id)
    ).first()
    if rules is None:
        raise err("rules_missing", "The bank account has no reconciliation rules.", 409)
    return rules


# --- CSV mappings --------------------------------------------------------------------------


def _column(value: Any, label: str, *, has_header: bool, required: bool) -> str | None:
    """A header name (has_header) or a 1-based index written as digits (always allowed)."""
    text = clean_text(value, label, 100, required=required)
    if text is None:
        return None
    if not has_header and not (text.isascii() and text.isdigit() and int(text) >= 1):
        raise err(
            "invalid_mapping",
            f"{label}: a file without a header row needs a 1-based column number, not {text!r}.",
        )
    return text


def validate_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """The cleaned column mapping fields, or `DocumentError` 422 `invalid_mapping`.

    Rules: a name; has_header; delimiter one of `,` `;` tab; date format `YYYY-MM-DD` or
    `DD/MM/YYYY`; columns for bank_txn_id, date and reference; then either `amount` (signed) or
    both `debit` and `credit` (both positive, credit = money in) - never both forms, never half.
    Without a header every column is a 1-based index; the columns must all be different.
    """
    name = clean_text(data.get("name"), "Mapping name", 100)
    has_header = data.get("has_header", True)
    if not isinstance(has_header, bool):
        raise err("invalid_mapping", "has_header must be true or false.")
    delimiter = data.get("delimiter", ",")
    delimiter = _DELIMITER_ALIASES.get(delimiter, delimiter) if isinstance(delimiter, str) else None
    if delimiter not in DELIMITERS:
        raise err("invalid_mapping", "The delimiter must be a comma, a semicolon or a tab.")
    date_format = data.get("date_format", "YYYY-MM-DD")
    if date_format not in DATE_FORMATS:
        raise err("invalid_mapping", f"The date format must be one of {', '.join(DATE_FORMATS)}.")
    txn = _column(
        data.get("col_bank_txn_id"), "Transaction ID column", has_header=has_header, required=True
    )
    date_col = _column(data.get("col_date"), "Date column", has_header=has_header, required=True)
    reference = _column(
        data.get("col_reference"), "Reference column", has_header=has_header, required=True
    )
    amount = _column(data.get("col_amount"), "Amount column", has_header=has_header, required=False)
    debit = _column(data.get("col_debit"), "Debit column", has_header=has_header, required=False)
    credit = _column(data.get("col_credit"), "Credit column", has_header=has_header, required=False)
    if amount is not None and (debit is not None or credit is not None):
        raise err(
            "invalid_mapping", "Use either one signed amount column or debit and credit columns."
        )
    if amount is None and (debit is None or credit is None):
        raise err(
            "invalid_mapping",
            "Give a signed amount column, or both a debit and a credit column.",
        )
    used = [c for c in (txn, date_col, reference, amount, debit, credit) if c is not None]
    keys = [c.lower() if has_header else str(int(c)) for c in used]
    if len(set(keys)) != len(keys):
        raise err("invalid_mapping", "Each field needs its own column; a column is used twice.")
    return {
        "name": name,
        "has_header": has_header,
        "delimiter": delimiter,
        "date_format": date_format,
        "col_bank_txn_id": txn,
        "col_date": date_col,
        "col_reference": reference,
        "col_amount": amount,
        "col_debit": debit,
        "col_credit": credit,
    }


def create_mapping(
    session: Session,
    user_id: int,
    bank_account_id: int,
    data: Mapping[str, Any],
    *,
    audit: bool = True,
) -> StatementImportMapping:
    account = load(session, BankAccount, bank_account_id, "Bank account")
    fields = validate_mapping(data)
    if (
        session.scalars(
            select(StatementImportMapping.id).where(
                StatementImportMapping.bank_account_id == account.id,
                StatementImportMapping.name == fields["name"],
            )
        ).first()
        is not None
    ):
        raise err("duplicate_name", f"A mapping named {fields['name']!r} already exists.", 409)
    mapping = StatementImportMapping(bank_account_id=account.id, **fields)
    session.add(mapping)
    session.flush()
    if audit:
        _write_audit(
            session, user_id, account.company_id, "statement_mapping", mapping.id, "created",
            bank_account=account.code, name=mapping.name,
        )  # fmt: skip
    return mapping


def update_mapping(
    session: Session, user_id: int, mapping_id: int, data: Mapping[str, Any]
) -> StatementImportMapping:
    """Replace the mapping's fields (the merged result is validated as a whole)."""
    mapping = load(session, StatementImportMapping, mapping_id, "Mapping")
    merged = {
        "name": mapping.name,
        "has_header": mapping.has_header,
        "delimiter": mapping.delimiter,
        "date_format": mapping.date_format,
        "col_bank_txn_id": mapping.col_bank_txn_id,
        "col_date": mapping.col_date,
        "col_reference": mapping.col_reference,
        "col_amount": mapping.col_amount,
        "col_debit": mapping.col_debit,
        "col_credit": mapping.col_credit,
    }
    merged.update({key: value for key, value in data.items() if key in merged})
    fields = validate_mapping(merged)
    if (
        fields["name"] != mapping.name
        and session.scalars(
            select(StatementImportMapping.id).where(
                StatementImportMapping.bank_account_id == mapping.bank_account_id,
                StatementImportMapping.name == fields["name"],
            )
        ).first()
        is not None
    ):
        raise err("duplicate_name", f"A mapping named {fields['name']!r} already exists.", 409)
    changed = sorted(k for k, v in fields.items() if getattr(mapping, k) != v)
    for field, value in fields.items():
        setattr(mapping, field, value)
    session.flush()
    account = session.get(BankAccount, mapping.bank_account_id)
    audit(
        session, user_id, account.company_id, "statement_mapping", mapping.id, "updated",
        changed=changed,
    )  # fmt: skip
    return mapping
