"""Pure journal validation (no database, no HTTP). CONVENTIONS s.6; Day 2 plan AC3 and AC7.

`validate_journal` never raises for a bad journal: it returns every reason it finds.
Reason codes: too_few_lines, missing_debit_or_credit, zero_amount, unbalanced,
currency_unbalanced, conversion_mismatch, account_inactive, counterparty_required,
counterparty_type_mismatch, dimension_wrong_company, period_not_found, period_closed,
period_future.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from app.engines.ledger.money import convert_half_up, format_minor, format_rate, parse_rate

DR = "Dr"
CR = "Cr"
UNIT_RATE = "1.0000"
# Day 7: 2240 Employee expenses payable is the employee control account. The chart's control_type
# CHECK allows only customer / supplier, so 2240 has control_type NULL and this rule (mirrored by
# the migration 0007 triggers) stands in for it: every 2240 line carries an employee counterparty,
# and an employee counterparty is accepted on 2240 and on 1190 (employee loans) only.
EMPLOYEE_CONTROL_ACCOUNT = "2240"
EMPLOYEE_COUNTERPARTY_ACCOUNTS = (EMPLOYEE_CONTROL_ACCOUNT, "1190")


@dataclass(frozen=True)
class JournalLineInput:
    """One line as the validator sees it. Dimension company ids are None when no dimension."""

    line_number: int
    account_code: str
    side: str
    currency_code: str
    transaction_amount_minor: int
    exchange_rate: str
    functional_amount_minor: int
    counterparty_type: str | None = None
    counterparty_code: str | None = None
    project_company_id: int | None = None
    cost_centre_company_id: int | None = None


@dataclass(frozen=True)
class AccountInfo:
    code: str
    is_active: bool
    control_type: str | None = None  # 'customer' (1100), 'supplier' (2100) or None


@dataclass(frozen=True)
class PeriodInfo:
    name: str
    status: str  # 'future' | 'open' | 'closed'


@dataclass(frozen=True)
class Reason:
    code: str
    message: str
    line_number: int | None = None

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    reasons: tuple[Reason, ...]
    total_debit_minor: int
    total_credit_minor: int
    imbalance_minor: int  # total debits minus total credits (functional); 0 when balanced


def _is_revaluation(line: JournalLineInput, functional_currency: str) -> bool:
    """Revaluation line: transaction amount 0, functional amount > 0, in a FOREIGN currency.

    CONVENTIONS s.6. A functional-currency line has no revaluation, so it never qualifies (B2-P1-1).
    """
    return (
        line.currency_code != functional_currency
        and line.transaction_amount_minor == 0
        and line.functional_amount_minor > 0
    )


def _allowed_counterparty_types(control_type: str) -> tuple[str, ...]:
    """1100 takes customers only; 2100 takes suppliers or contractors (Day 3)."""
    return ("supplier", "contractor") if control_type == "supplier" else (control_type,)


def _unbalanced_message(total_debit: int, total_credit: int) -> str:
    difference = abs(total_debit - total_credit)
    exceeds = "debits exceed credits" if total_debit > total_credit else "credits exceed debits"
    return (
        f"Debits {format_minor(total_debit)} do not equal credits {format_minor(total_credit)}: "
        f"difference {format_minor(difference)} ({exceeds})."
    )


def _period_reasons(gl_date: date, period: PeriodInfo | None) -> list[Reason]:
    if period is None:
        return [Reason("period_not_found", f"No financial period exists for GL date {gl_date}.")]
    if period.status == "closed":
        return [Reason("period_closed", f"Period {period.name} is closed; GL date {gl_date}.")]
    if period.status == "future":
        return [
            Reason("period_future", f"Period {period.name} is not open yet; GL date {gl_date}.")
        ]
    return []


def _line_reasons(
    line: JournalLineInput,
    *,
    company_id: int,
    functional_currency: str,
    accounts: Mapping[str, AccountInfo],
) -> list[Reason]:
    reasons: list[Reason] = []
    label = f"Line {line.line_number}"

    revaluation = _is_revaluation(line, functional_currency)
    if line.functional_amount_minor <= 0 or (
        line.transaction_amount_minor <= 0 and not revaluation
    ):
        reasons.append(
            Reason(
                "zero_amount", f"{label}: the amount must be greater than zero.", line.line_number
            )
        )

    if not revaluation:
        try:
            expected = convert_half_up(line.transaction_amount_minor, line.exchange_rate)
        except (TypeError, ValueError):
            reasons.append(
                Reason(
                    "conversion_mismatch",
                    f"{label}: exchange rate {line.exchange_rate!r} is not valid.",
                    line.line_number,
                )
            )
        else:
            if expected != line.functional_amount_minor:
                reasons.append(
                    Reason(
                        "conversion_mismatch",
                        f"{label}: {format_minor(line.transaction_amount_minor)} "
                        f"{line.currency_code} at {format_rate(line.exchange_rate)} converts to "
                        f"{format_minor(expected)}, not "
                        f"{format_minor(line.functional_amount_minor)}.",
                        line.line_number,
                    )
                )
    if line.currency_code == functional_currency:
        try:
            unit = parse_rate(line.exchange_rate) == parse_rate(UNIT_RATE)
        except (TypeError, ValueError):
            unit = False
        if not unit:
            reasons.append(
                Reason(
                    "conversion_mismatch",
                    f"{label}: a {functional_currency} line in a {functional_currency} entity "
                    f"must carry rate {UNIT_RATE}.",
                    line.line_number,
                )
            )

    account = accounts.get(line.account_code)
    if account is None:
        reasons.append(
            Reason(
                "account_inactive",
                f"{label}: account {line.account_code} does not exist.",
                line.line_number,
            )
        )
    else:
        if not account.is_active:
            reasons.append(
                Reason(
                    "account_inactive",
                    f"{label}: account {line.account_code} is inactive.",
                    line.line_number,
                )
            )
        if account.control_type is not None:
            if not line.counterparty_type or not line.counterparty_code:
                reasons.append(
                    Reason(
                        "counterparty_required",
                        f"{label}: control account {line.account_code} requires a "
                        f"{' or '.join(_allowed_counterparty_types(account.control_type))} "
                        "counterparty.",
                        line.line_number,
                    )
                )
            elif line.counterparty_type not in _allowed_counterparty_types(account.control_type):
                wanted = " or ".join(_allowed_counterparty_types(account.control_type))
                reasons.append(
                    Reason(
                        "counterparty_type_mismatch",
                        f"{label}: account {line.account_code} requires a {wanted} "
                        f"counterparty, not a {line.counterparty_type}.",
                        line.line_number,
                    )
                )
        if account.code == EMPLOYEE_CONTROL_ACCOUNT and (
            line.counterparty_type != "employee" or not line.counterparty_code
        ):
            reasons.append(
                Reason(
                    "counterparty_required",
                    f"{label}: account {account.code} requires an employee counterparty.",
                    line.line_number,
                )
            )
        elif (
            line.counterparty_type == "employee"
            and account.code not in EMPLOYEE_COUNTERPARTY_ACCOUNTS
        ):
            reasons.append(
                Reason(
                    "counterparty_type_mismatch",
                    f"{label}: an employee counterparty is only allowed on accounts "
                    f"{' and '.join(EMPLOYEE_COUNTERPARTY_ACCOUNTS)}, not {account.code}.",
                    line.line_number,
                )
            )

    for dimension, owner in (
        ("project", line.project_company_id),
        ("cost centre", line.cost_centre_company_id),
    ):
        if owner is not None and owner != company_id:
            reasons.append(
                Reason(
                    "dimension_wrong_company",
                    f"{label}: the {dimension} belongs to another company.",
                    line.line_number,
                )
            )
    return reasons


def validate_journal(
    *,
    company_id: int,
    functional_currency: str,
    gl_date: date,
    period: PeriodInfo | None,
    lines: Sequence[JournalLineInput],
    accounts: Mapping[str, AccountInfo],
) -> ValidationResult:
    """Check a journal against every Day 2 rule and return all failures.

    Balance is on functional minor units. The per-currency check (currency_unbalanced) applies
    when every line is in one foreign transaction currency; for a journal wholly in the
    functional currency it would repeat `unbalanced`, so it is not raised twice.
    """
    total_debit = sum(line.functional_amount_minor for line in lines if line.side == DR)
    total_credit = sum(line.functional_amount_minor for line in lines if line.side == CR)
    reasons: list[Reason] = []

    if len(lines) < 2:
        reasons.append(Reason("too_few_lines", "A journal needs at least two lines."))
    elif not any(line.side == DR for line in lines) or not any(line.side == CR for line in lines):
        reasons.append(
            Reason("missing_debit_or_credit", "A journal needs at least one debit and one credit.")
        )

    if total_debit != total_credit:
        reasons.append(Reason("unbalanced", _unbalanced_message(total_debit, total_credit)))

    currencies = {line.currency_code for line in lines}
    if len(currencies) == 1 and currencies != {functional_currency}:
        (currency,) = currencies
        txn_debit = sum(line.transaction_amount_minor for line in lines if line.side == DR)
        txn_credit = sum(line.transaction_amount_minor for line in lines if line.side == CR)
        if txn_debit != txn_credit:
            reasons.append(
                Reason(
                    "currency_unbalanced",
                    f"{currency} debits {format_minor(txn_debit)} do not equal {currency} credits "
                    f"{format_minor(txn_credit)} in transaction currency.",
                )
            )

    for line in lines:
        reasons.extend(
            _line_reasons(
                line,
                company_id=company_id,
                functional_currency=functional_currency,
                accounts=accounts,
            )
        )
    reasons.extend(_period_reasons(gl_date, period))

    return ValidationResult(
        ok=not reasons,
        reasons=tuple(reasons),
        total_debit_minor=total_debit,
        total_credit_minor=total_credit,
        imbalance_minor=total_debit - total_credit,
    )
