"""Budgets (Day 8 AC5): by P&L account and month for one company and fiscal year.

Workflow: `create_budget` (draft) -> `set_budget_lines` / `import_budget_csv` (draft only) ->
`submit_budget` -> `approve_budget` (approver != preparer, 403 `segregation_of_duties`) or
`reject_budget` (reason 5-500 characters; `reopen_budget` returns a rejected budget to draft).
One approved budget per company and fiscal year (409 `budget_exists`); an approved budget is
immutable (engine checks and database triggers). Every call writes an `audit_logs` row
(`budget.created|lines_set|imported|submitted|approved|rejected|reopened`). Nothing posts a journal;
nothing is a balance.

Amounts: integer minor units in the company's functional currency, in the account's normal-side
direction (income and costs both positive; see `engines.fpa._common`).

CSV import (`import_budget_csv`): exact header `account_code,period,amount`; `period` = `YYYY-MM`
(a month of the budget's fiscal year); `amount` = major units with exactly 2 decimals (optional
leading minus, no separators). Every row is validated; any error refuses the whole file (nothing
is written) with 422 `validation_error` whose `extra["errors"]` lists
`{row, code, message, ...}` with codes `unknown_account`, `not_pl_account`, `period_not_in_year`
(also used for a malformed period), `bad_amount`, `duplicate_row`, plus `bad_header` and `bad_row`.
Row 1 is the header; data rows are numbered from 2 (file lines). A valid import REPLACES the
budget's lines. `validate_budget_csv` runs the same checks without writing.
"""

import csv
import io
import re
from collections.abc import Iterable, Mapping
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.fpa._common import (
    MAX_AMOUNT_MINOR,
    PL_TYPES,
    account_by_code,
    audit,
    err,
    fiscal_periods,
    load_company,
    period_by_key,
    period_key,
    require_status,
)
from app.engines.treasury._common import clean_reason, next_sequence, require_user
from app.models import Budget, BudgetLine, ChartOfAccount, FinancialPeriod

CSV_HEADER = ["account_code", "period", "amount"]
_AMOUNT = re.compile(r"-?\d+\.\d{2}")
MAX_CSV_ROWS = 5000


def load_budget(session: Session, budget_id: object) -> Budget:
    budget = None
    if isinstance(budget_id, int) and not isinstance(budget_id, bool):
        budget = session.get(Budget, budget_id)
    if budget is None:
        raise err("not_found", "Budget not found.", 404)
    return budget


def create_budget(
    session: Session,
    user_id: int,
    company_id: int,
    fiscal_year: int,
    name: str,
    *,
    code: str | None = None,
) -> Budget:
    """A new DRAFT budget (`fiscal_year` = the year the financial year starts in, as in
    `financial_periods`). Code defaults to `BUD-<company code>-<year>-<nn>`."""
    require_user(session, user_id)
    company = load_company(session, company_id)
    if isinstance(fiscal_year, bool) or not isinstance(fiscal_year, int):
        raise err("validation_error", "fiscal_year must be a whole number.")
    if len(fiscal_periods(session, company.id, fiscal_year)) != 12:
        raise err(
            "validation_error",
            f"{company.code} has no financial year {fiscal_year} (12 periods are needed).",
        )
    clean_name = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(clean_name) <= 150:
        raise err("validation_error", "The budget name must have 1 to 150 characters.")
    if code is None:
        code = next_sequence(session, Budget.code, f"BUD-{company.code}-{fiscal_year}-", 2)
    elif not isinstance(code, str) or not 1 <= len(code.strip()) <= 30:
        raise err("validation_error", "The budget code must have 1 to 30 characters.")
    else:
        code = code.strip()
        if session.scalars(
            select(Budget.id).where(
                Budget.company_id == company.id,
                Budget.fiscal_year == fiscal_year,
                Budget.code == code,
            )
        ).first():
            raise err("duplicate_code", f"Budget code {code} already exists.", 409)
    budget = Budget(
        company_id=company.id,
        fiscal_year=fiscal_year,
        code=code,
        name=clean_name,
        status="draft",
        prepared_by_user_id=user_id,
    )
    session.add(budget)
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "budget",
        budget.id,
        "created",
        code=budget.code,
        fiscal_year=fiscal_year,
    )
    return budget


# --- CSV ---------------------------------------------------------------------------------------


def _file_error(code: str, message: str, row_count: int = 0) -> dict:
    return {
        "lines": [],
        "errors": [{"row": 1, "code": code, "message": message}],
        "row_count": row_count,
    }


def validate_budget_csv(
    session: Session, company_id: int, fiscal_year: int, content: str | bytes
) -> dict:
    """Parse and validate a budget CSV against the chart and the fiscal year without writing.
    Returns `{lines: [{account_id, account_code, period_id, period, amount_minor}],
    errors: [...], row_count}`; `lines` is only trustworthy when `errors` is empty."""
    try:
        text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    except UnicodeDecodeError:
        return _file_error("bad_row", "The file is not UTF-8 text.")
    text = text.removeprefix("﻿")
    periods = fiscal_periods(session, company_id, fiscal_year)
    errors: list[dict] = []
    lines: list[dict] = []
    seen: dict[tuple[int, int], int] = {}
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        return _file_error("bad_row", f"Not a readable CSV: {exc}")
    if not rows or [cell.strip() for cell in rows[0]] != CSV_HEADER:
        return _file_error("bad_header", f"The first row must be exactly {','.join(CSV_HEADER)}.")
    data_rows = [(number, row) for number, row in enumerate(rows[1:], start=2) if any(row)]
    if len(data_rows) > MAX_CSV_ROWS:
        return _file_error(
            "bad_row", f"At most {MAX_CSV_ROWS} data rows are accepted.", len(data_rows)
        )
    for number, row in data_rows:
        if len(row) != 3:
            errors.append(
                {
                    "row": number,
                    "code": "bad_row",
                    "message": f"Expected 3 columns ({','.join(CSV_HEADER)}), found {len(row)}.",
                }
            )
            continue
        code_text, period_text, amount_text = (cell.strip() for cell in row)
        row_ok = True
        account = account_by_code(session, code_text)
        if account is None:
            errors.append(
                {
                    "row": number,
                    "code": "unknown_account",
                    "message": f"Account {code_text!r} is not in the chart of accounts.",
                    "account_code": code_text,
                }
            )
            row_ok = False
        elif account.account_type not in PL_TYPES:
            errors.append(
                {
                    "row": number,
                    "code": "not_pl_account",
                    "message": f"Account {code_text} is a {account.account_type} account; budgets "
                    "are for profit and loss accounts only.",
                    "account_code": code_text,
                }
            )
            row_ok = False
        period = period_by_key(periods, period_text)
        if period is None:
            errors.append(
                {
                    "row": number,
                    "code": "period_not_in_year",
                    "message": f"Period {period_text!r} is not a month (YYYY-MM) of financial "
                    f"year {fiscal_year}.",
                    "period": period_text,
                }
            )
            row_ok = False
        amount_minor = 0
        if not _AMOUNT.fullmatch(amount_text):
            errors.append(
                {
                    "row": number,
                    "code": "bad_amount",
                    "message": f"Amount {amount_text!r} must be in major units with exactly 2 "
                    "decimals, e.g. 1250000.00.",
                    "amount": amount_text,
                }
            )
            row_ok = False
        else:
            whole, pence = amount_text.lstrip("-").split(".")
            amount_minor = int(whole) * 100 + int(pence)
            if amount_text.startswith("-"):
                amount_minor = -amount_minor
            if abs(amount_minor) > MAX_AMOUNT_MINOR:
                errors.append(
                    {
                        "row": number,
                        "code": "bad_amount",
                        "message": "Amount is too large.",
                        "amount": amount_text,
                    }
                )
                row_ok = False
        if not row_ok:
            continue
        key = (account.id, period.id)
        if key in seen:
            errors.append(
                {
                    "row": number,
                    "code": "duplicate_row",
                    "message": f"Account {code_text} and period {period_text} already appear on "
                    f"row {seen[key]}.",
                    "first_row": seen[key],
                }
            )
            continue
        seen[key] = number
        lines.append(
            {
                "account_id": account.id,
                "account_code": account.code,
                "period_id": period.id,
                "period": period_key(period),
                "amount_minor": amount_minor,
            }
        )
    if not errors and not lines:
        errors.append({"row": 1, "code": "bad_row", "message": "The file has no data rows."})
    return {"lines": lines, "errors": errors, "row_count": len(data_rows)}


def import_budget_csv(session: Session, user_id: int, budget_id: int, content: str | bytes) -> dict:
    """Replace a DRAFT budget's lines with a validated CSV (all rows or none)."""
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "draft", "budget")
    result = validate_budget_csv(session, budget.company_id, budget.fiscal_year, content)
    if result["errors"]:
        raise err(
            "validation_error",
            f"The budget CSV has {len(result['errors'])} error(s); nothing was imported.",
            422,
            errors=result["errors"],
            row_count=result["row_count"],
        )
    session.execute(delete(BudgetLine).where(BudgetLine.budget_id == budget.id))
    session.flush()
    for line in result["lines"]:
        session.add(
            BudgetLine(
                budget_id=budget.id,
                account_id=line["account_id"],
                period_id=line["period_id"],
                amount_minor=line["amount_minor"],
            )
        )
    budget.updated_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [budget.company_id],
        "budget",
        budget.id,
        "imported",
        lines=len(result["lines"]),
    )
    return {"budget_id": budget.id, "imported": len(result["lines"]), "errors": []}


# --- lines -------------------------------------------------------------------------------------


def set_budget_lines(
    session: Session,
    user_id: int,
    budget_id: int,
    lines: Iterable[Mapping],
    *,
    replace: bool = False,
) -> Budget:
    """Edit a DRAFT budget's lines: each `{account_code, period 'YYYY-MM', amount_minor}` is
    inserted or updated; `amount_minor: None` removes the line. `replace=True` first removes every
    existing line."""
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "draft", "budget")
    periods = fiscal_periods(session, budget.company_id, budget.fiscal_year)
    parsed: dict[tuple[int, int], int | None] = {}
    for index, item in enumerate(list(lines), start=1):
        if not isinstance(item, Mapping):
            raise err("validation_error", f"Line {index} must be an object.")
        account = account_by_code(session, item.get("account_code"))
        if account is None:
            raise err(
                "unknown_account", f"Line {index}: unknown account {item.get('account_code')!r}."
            )
        if account.account_type not in PL_TYPES:
            raise err(
                "not_pl_account", f"Line {index}: {account.code} is not a profit and loss account."
            )
        period = period_by_key(periods, item.get("period"))
        if period is None:
            raise err(
                "period_not_in_year",
                f"Line {index}: period {item.get('period')!r} is not a month of year "
                f"{budget.fiscal_year}.",
            )
        amount = item.get("amount_minor")
        if amount is not None and (
            isinstance(amount, bool)
            or not isinstance(amount, int)
            or abs(amount) > MAX_AMOUNT_MINOR
        ):
            raise err("bad_amount", f"Line {index}: amount_minor must be a whole number or null.")
        key = (account.id, period.id)
        if key in parsed:
            raise err("duplicate_row", f"Line {index}: account and period appear twice.")
        parsed[key] = amount
    if replace:
        session.execute(delete(BudgetLine).where(BudgetLine.budget_id == budget.id))
        session.flush()
    existing = {
        (line.account_id, line.period_id): line
        for line in session.scalars(select(BudgetLine).where(BudgetLine.budget_id == budget.id))
    }
    for key, amount in parsed.items():
        line = existing.get(key)
        if amount is None:
            if line is not None:
                session.delete(line)
        elif line is not None:
            line.amount_minor = amount
        else:
            session.add(
                BudgetLine(
                    budget_id=budget.id, account_id=key[0], period_id=key[1], amount_minor=amount
                )
            )
    budget.updated_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [budget.company_id],
        "budget",
        budget.id,
        "lines_set",
        changed=len(parsed),
        replace=replace,
    )
    return budget


# --- workflow ----------------------------------------------------------------------------------


def submit_budget(session: Session, user_id: int, budget_id: int) -> Budget:
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "draft", "budget")
    if (
        session.scalars(select(BudgetLine.id).where(BudgetLine.budget_id == budget.id)).first()
        is None
    ):
        raise err("no_lines", "A budget with no lines cannot be submitted.")
    budget.status = "submitted"
    budget.submitted_by_user_id = user_id
    budget.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, [budget.company_id], "budget", budget.id, "submitted")
    return budget


def _require_other_user(budget: Budget, user_id: int, action: str) -> None:
    if budget.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            f"A budget must be {action} by a different user from the preparer.",
            403,
        )


def approve_budget(session: Session, user_id: int, budget_id: int) -> Budget:
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "submitted", "budget")
    _require_other_user(budget, user_id, "approved")
    other = session.scalars(
        select(Budget).where(
            Budget.company_id == budget.company_id,
            Budget.fiscal_year == budget.fiscal_year,
            Budget.status == "approved",
        )
    ).first()
    if other is not None:
        raise err(
            "budget_exists",
            f"Budget {other.code} is already approved for this company and year; an approved "
            "budget is immutable and only one may be approved.",
            409,
            approved_budget_id=other.id,
        )
    budget.status = "approved"
    budget.approved_by_user_id = user_id
    budget.approved_at = utc_now()
    session.flush()
    audit(session, user_id, [budget.company_id], "budget", budget.id, "approved")
    return budget


def reject_budget(session: Session, user_id: int, budget_id: int, reason: str) -> Budget:
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "submitted", "budget")
    _require_other_user(budget, user_id, "rejected")
    text = clean_reason(reason)
    budget.status = "rejected"
    budget.rejected_by_user_id = user_id
    budget.rejected_at = utc_now()
    budget.reject_reason = text
    session.flush()
    audit(session, user_id, [budget.company_id], "budget", budget.id, "rejected", reason=text)
    return budget


def reopen_budget(session: Session, user_id: int, budget_id: int) -> Budget:
    """A rejected budget goes back to draft (to be edited and submitted again)."""
    require_user(session, user_id)
    budget = load_budget(session, budget_id)
    require_status(budget, "rejected", "budget")
    budget.status = "draft"
    session.flush()
    audit(session, user_id, [budget.company_id], "budget", budget.id, "reopened")
    return budget


# --- reads -------------------------------------------------------------------------------------


def approved_budget(session: Session, company_id: int, fiscal_year: int) -> Budget | None:
    return session.scalars(
        select(Budget).where(
            Budget.company_id == company_id,
            Budget.fiscal_year == fiscal_year,
            Budget.status == "approved",
        )
    ).first()


def budget_header(budget: Budget) -> dict:
    return {
        "id": budget.id,
        "company_id": budget.company_id,
        "fiscal_year": budget.fiscal_year,
        "code": budget.code,
        "name": budget.name,
        "status": budget.status,
        "prepared_by_user_id": budget.prepared_by_user_id,
        "submitted_by_user_id": budget.submitted_by_user_id,
        "approved_by_user_id": budget.approved_by_user_id,
        "rejected_by_user_id": budget.rejected_by_user_id,
        "reject_reason": budget.reject_reason,
    }


def list_budgets(session: Session, company_id: int, fiscal_year: int | None = None) -> dict:
    stmt = select(Budget).where(Budget.company_id == company_id)
    if fiscal_year is not None:
        stmt = stmt.where(Budget.fiscal_year == fiscal_year)
    items = [
        budget_header(b) for b in session.scalars(stmt.order_by(Budget.fiscal_year, Budget.id))
    ]
    return {"items": items, "total": len(items)}


def budget_detail(session: Session, budget_id: int) -> dict:
    """The budget header, its lines (account, month, amount) and the total per account."""
    budget = load_budget(session, budget_id)
    rows = session.execute(
        select(ChartOfAccount.code, ChartOfAccount.name, FinancialPeriod, BudgetLine.amount_minor)
        .join(BudgetLine, BudgetLine.account_id == ChartOfAccount.id)
        .join(FinancialPeriod, FinancialPeriod.id == BudgetLine.period_id)
        .where(BudgetLine.budget_id == budget.id)
        .order_by(ChartOfAccount.code, FinancialPeriod.period_number)
    ).all()
    lines = [
        {
            "account_code": code,
            "account_name": name,
            "period": period_key(period),
            "amount_minor": amount,
        }
        for code, name, period, amount in rows
    ]
    totals: dict[str, int] = {}
    for line in lines:
        totals[line["account_code"]] = totals.get(line["account_code"], 0) + line["amount_minor"]
    return {
        **budget_header(budget),
        "lines": lines,
        "totals_by_account": totals,
        "note": "Amounts are in the account's normal-side direction (income and costs positive).",
    }


def budget_amounts(session: Session, budget_id: int) -> dict[tuple[int, int], int]:
    """{(account_id, period_id): amount_minor} of a budget (normal side)."""
    return {
        (account_id, period_id): amount
        for account_id, period_id, amount in session.execute(
            select(BudgetLine.account_id, BudgetLine.period_id, BudgetLine.amount_minor).where(
                BudgetLine.budget_id == budget_id
            )
        )
    }


def budget_for_range(
    session: Session, budget_id: int, date_from: date, date_to: date
) -> dict[int, int]:
    """Budget per account (normal side) for the months from `date_from` to `date_to`. The range
    must start on a period start and end on a period end of the budget's year (422
    `range_not_period_aligned`): a part month has no budget."""
    budget = load_budget(session, budget_id)
    periods = fiscal_periods(session, budget.company_id, budget.fiscal_year)
    inside = [p for p in periods if p.start_date >= date_from and p.end_date <= date_to]
    if (
        not inside
        or min(p.start_date for p in inside) != date_from
        or max(p.end_date for p in inside) != date_to
    ):
        raise err(
            "range_not_period_aligned",
            "The date range must start on the first day and end on the last day of months of the "
            "budget's financial year.",
        )
    ids = {p.id for p in inside}
    totals: dict[int, int] = {}
    for (account_id, period_id), amount in budget_amounts(session, budget.id).items():
        if period_id in ids:
            totals[account_id] = totals.get(account_id, 0) + amount
    return totals
