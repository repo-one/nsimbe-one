"""Expense claims (Day 7 AC8): draft -> submitted -> manager approved -> finance approved (posts).

Money is integer minor units in the company's currency (multi-currency claims are not built:
stated). Mileage lines are miles (centi-miles) x the category's ILLUSTRATIVE rate, HALF_UP. Policy
limits per category are ILLUSTRATIVE; a line over its limit is flagged `over_policy` and must carry
a justification (422 `justification_required`, also a CHECK).

Approval chain (engine-enforced; the same rules are CHECKs and triggers in migration 0007):
  manager approve / reject: the claimant's line manager's linked user, never the claimant;
  finance approve / reject: never the claimant and never the manager approver. Finance approval
  POSTS the claim journal (source `expense_claim`, series EX): Dr the category's expense account per
  claim line (project and cost centre on the line) / Cr 2240 Employee expenses payable (one line,
  counterparty `employee`). The journal is prepared in the manager approver's name and approved and
  posted by the finance approver, so the journal's own preparer != approver rule holds whoever
  submitted the claim.

Every call writes an audit row, raises `DocumentError` before it changes anything, never commits.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.ap._common import (
    MAX_AMOUNT_MINOR,
    as_date,
    as_int,
    audit,
    clean_text,
    err,
    get_company,
    load,
    post_journal,
    reason_text,
    require_status,
)
from app.engines.ar.common import require_user
from app.engines.ledger.service import ENTITY_PREFIXES
from app.engines.ledger.subledger import SubledgerLine
from app.models import (
    ChartOfAccount,
    Company,
    CostCentre,
    Employee,
    ExpenseApproval,
    ExpenseCategory,
    ExpenseLine,
    ExpenseReport,
    JournalHeader,
    JournalLine,
    Project,
)

ENTITY = "expense_claim"
EMPLOYEE_PAYABLE_ACCOUNT = "2240"
MAX_LINES = 100
POLICY_LABEL = "Policy limits and the mileage rate are illustrative, not company policy."


def mileage_amount(miles_centi: int, rate_minor: int) -> int:
    """HALF_UP(miles_centi x rate_minor / 100): the amount in minor units of miles in hundredths."""
    return (miles_centi * rate_minor + 50) // 100


# --- lookups ---------------------------------------------------------------------------------


def _employee(session: Session, data: Mapping) -> Employee:
    if data.get("employee_id") is not None:
        found = session.get(Employee, data["employee_id"])
    else:
        found = session.scalars(
            select(Employee).where(Employee.employee_number == data.get("employee_number"))
        ).first()
    if found is None:
        raise err("not_found", "Employee not found.", 404)
    if found.status != "active":
        raise err("employee_not_active", f"{found.employee_number} is not an active employee.", 409)
    return found


def _category(session: Session, company_id: int, line: Mapping, label: str) -> ExpenseCategory:
    if line.get("category_id") is not None:
        found = session.get(ExpenseCategory, line["category_id"])
    else:
        found = session.scalars(
            select(ExpenseCategory).where(
                ExpenseCategory.company_id == company_id,
                ExpenseCategory.code == line.get("category_code"),
            )
        ).first()
    if found is None or found.company_id != company_id:
        raise err("unknown_category", f"{label}: the expense category does not exist here.")
    if not found.is_active:
        raise err("category_inactive", f"{label}: category {found.code} is inactive.")
    return found


def _next_number(session: Session, company: Company, on: date) -> str:
    head = f"EXP-{ENTITY_PREFIXES[company.code]}-{on.year}-"
    highest = 0
    for number in session.scalars(
        select(ExpenseReport.claim_number).where(ExpenseReport.claim_number.like(f"{head}%"))
    ):
        tail = number[len(head) :]
        if tail.isdigit():
            highest = max(highest, int(tail))
    return f"{head}{highest + 1:04d}"


# --- lines and policy ------------------------------------------------------------------------


def _line_spec(
    session: Session, claim_company: int, employee: Employee, raw: Mapping, number: int
) -> dict[str, Any]:
    """One validated line as a dict of ExpenseLine columns (plus `_category`)."""
    label = f"Line {number}"
    category = _category(session, claim_company, raw, label)
    expense_date = as_date(raw.get("expense_date"), f"{label} date")
    miles = raw.get("miles_centi")
    if category.per == "mile":
        if miles is None:
            raise err("miles_required", f"{label}: a mileage line needs miles_centi.")
        miles = as_int(miles, f"{label} miles", maximum=10**7)
        amount = mileage_amount(miles, category.mileage_rate_minor)
        if amount < 1:
            raise err("invalid_amount", f"{label}: the mileage amount rounds to zero.")
        given = raw.get("amount_minor")
        if given is not None and given != amount:
            raise err(
                "mileage_amount_mismatch",
                f"{label}: mileage is miles x the rate ({amount}); do not give another amount.",
            )
    else:
        if miles is not None:
            raise err("miles_not_allowed", f"{label}: miles belong on a mileage category line.")
        amount = as_int(raw.get("amount_minor"), f"{label} amount", maximum=MAX_AMOUNT_MINOR)
    project_id = None
    if raw.get("project_id") is not None or raw.get("project_code"):
        project = (
            session.get(Project, raw["project_id"])
            if raw.get("project_id") is not None
            else session.scalars(select(Project).where(Project.code == raw["project_code"])).first()
        )
        if project is None:
            raise err("unknown_project", f"{label}: the project does not exist.")
        if project.company_id != claim_company:
            raise err("project_wrong_company", f"{label}: {project.code} is another company's.")
        project_id = project.id
    cost_centre_id = employee.cost_centre_id
    if raw.get("cost_centre_id") is not None or raw.get("cost_centre_code"):
        centre = (
            session.get(CostCentre, raw["cost_centre_id"])
            if raw.get("cost_centre_id") is not None
            else session.scalars(
                select(CostCentre).where(CostCentre.code == raw["cost_centre_code"])
            ).first()
        )
        if centre is None or centre.company_id != claim_company:
            raise err("unknown_cost_centre", f"{label}: the cost centre is not in this company.")
        cost_centre_id = centre.id
    return {
        "expense_date": expense_date,
        "category_id": category.id,
        "description": clean_text(raw.get("description"), f"{label} description", 200),
        "amount_minor": amount,
        "miles_centi": miles,
        "project_id": project_id,
        "cost_centre_id": cost_centre_id,
        "receipt_reference": clean_text(
            raw.get("receipt_reference"), f"{label} receipt reference", 100, required=False
        ),
        "justification": clean_text(
            raw.get("justification"), f"{label} justification", 500, required=False
        ),
        "_category": category,
    }


def evaluate_policy(specs: list[dict[str, Any]]) -> list[bool]:
    """Over-policy flag per line (same order as `specs`), against the ILLUSTRATIVE limits.

    `per='item'` and `per='mile'`: the line amount exceeds the category limit. `per='day'`: the
    running total of the claim's lines of that category on that date, in line order, exceeds the
    limit; the line that takes it over (and any later one) is flagged, earlier lines are not.
    """
    flags = [False] * len(specs)
    running: dict[tuple[int, date], int] = {}
    for index, spec in enumerate(specs):
        category: ExpenseCategory = spec["_category"]
        limit = category.policy_limit_minor
        if limit is None:
            continue
        if category.per == "day":
            key = (category.id, spec["expense_date"])
            running[key] = running.get(key, 0) + spec["amount_minor"]
            flags[index] = running[key] > limit
        else:
            flags[index] = spec["amount_minor"] > limit
    return flags


def _check_justified(specs: list[dict[str, Any]]) -> list[bool]:
    flags = evaluate_policy(specs)
    missing = [
        number
        for number, (flag, spec) in enumerate(zip(flags, specs, strict=True), start=1)
        if flag and not spec["justification"]
    ]
    if missing:
        raise err(
            "justification_required",
            "Lines "
            + ", ".join(str(n) for n in missing)
            + " are over the illustrative policy limit and need a justification.",
            422,
            lines=missing,
        )
    return flags


def _existing_specs(session: Session, claim: ExpenseReport) -> list[dict[str, Any]]:
    categories = {c.id: c for c in session.scalars(select(ExpenseCategory))}
    return [
        {
            "expense_date": line.expense_date,
            "category_id": line.category_id,
            "description": line.description,
            "amount_minor": line.amount_minor,
            "miles_centi": line.miles_centi,
            "project_id": line.project_id,
            "cost_centre_id": line.cost_centre_id,
            "receipt_reference": line.receipt_reference,
            "justification": line.justification,
            "_category": categories[line.category_id],
        }
        for line in session.scalars(
            select(ExpenseLine)
            .where(ExpenseLine.report_id == claim.id)
            .order_by(ExpenseLine.line_number)
        )
    ]


def _write_lines(session: Session, claim: ExpenseReport, specs: list[dict[str, Any]]) -> None:
    flags = _check_justified(specs)
    session.execute(delete(ExpenseLine).where(ExpenseLine.report_id == claim.id))
    session.flush()
    for number, (spec, flag) in enumerate(zip(specs, flags, strict=True), start=1):
        columns = {k: v for k, v in spec.items() if not k.startswith("_")}
        session.add(
            ExpenseLine(report_id=claim.id, line_number=number, over_policy=flag, **columns)
        )
    claim.total_minor = sum(spec["amount_minor"] for spec in specs)
    session.flush()


def _built_specs(session: Session, claim: ExpenseReport, lines: Any) -> list[dict[str, Any]]:
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise err("invalid_lines", f"A claim takes up to {MAX_LINES} lines.")
    employee = session.get(Employee, claim.employee_id)
    return [
        _line_spec(session, claim.company_id, employee, raw, number)
        for number, raw in enumerate(lines, start=1)
    ]


def _may_edit(claim: ExpenseReport, user_id: int) -> None:
    if user_id not in (claim.claimant_user_id, claim.created_by_user_id):
        raise err("forbidden", "Only the claimant or whoever created the claim can change it.", 403)


# --- draft -----------------------------------------------------------------------------------


def create_claim(session: Session, user_id: int, data: Mapping) -> ExpenseReport:
    """A draft claim. data: employee_id or employee_number, purpose, claim_date? (decides the
    number's year; default today), lines? [expense_date, category_id|category_code, description,
    amount_minor (or miles_centi on a mileage category), project_code?, cost_centre_code? (default
    the employee's), receipt_reference?, justification?]. The caller is the claimant (the
    employee's linked user) or HR creating on the employee's behalf (the API checks that right)."""
    require_user(session, user_id)
    employee = _employee(session, data)
    company = get_company(session, employee.company_id)
    on = as_date(data["claim_date"], "Claim date") if data.get("claim_date") else date.today()
    purpose = clean_text(data.get("purpose"), "Purpose", 300)
    claim = ExpenseReport(
        company_id=company.id,
        claim_number=_next_number(session, company, on),
        employee_id=employee.id,
        claimant_user_id=employee.user_id,
        purpose=purpose,
        status="draft",
        created_by_user_id=user_id,
    )
    specs = _built_specs(session, claim, data.get("lines", [])) if data.get("lines") else []
    _check_justified(specs)
    session.add(claim)
    session.flush()
    if specs:
        _write_lines(session, claim, specs)
    audit(
        session,
        user_id,
        company.id,
        ENTITY,
        claim.id,
        "created",
        claim_number=claim.claim_number,
        employee=employee.employee_number,
        total_minor=claim.total_minor,
    )
    return claim


def update_claim(session: Session, user_id: int, claim_id: int, data: Mapping) -> ExpenseReport:
    """Change a draft claim's purpose and/or replace its lines (same line shape as create)."""
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "draft")
    _may_edit(claim, user_id)
    specs = _built_specs(session, claim, data["lines"]) if "lines" in data else None
    purpose = clean_text(data["purpose"], "Purpose", 300) if "purpose" in data else claim.purpose
    if specs is not None:
        _check_justified(specs)
    claim.purpose = purpose
    if specs is not None:
        _write_lines(session, claim, specs)
    session.flush()
    audit(session, user_id, claim.company_id, ENTITY, claim.id, "updated")
    return claim


def add_line(session: Session, user_id: int, claim_id: int, line: Mapping) -> ExpenseReport:
    """Append one line to a draft claim (policy re-evaluated over all the claim's lines)."""
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "draft")
    _may_edit(claim, user_id)
    employee = session.get(Employee, claim.employee_id)
    specs = _existing_specs(session, claim)
    if len(specs) >= MAX_LINES:
        raise err("invalid_lines", f"A claim takes up to {MAX_LINES} lines.")
    specs.append(_line_spec(session, claim.company_id, employee, line, len(specs) + 1))
    _write_lines(session, claim, specs)
    audit(session, user_id, claim.company_id, ENTITY, claim.id, "line_added")
    return claim


def policy_check(session: Session, claim_id: int) -> list[dict[str, Any]]:
    """Per line: number, amount, the category's illustrative limit and `over_policy`. Read-only."""
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    specs = _existing_specs(session, claim)
    return [
        {
            "line_number": number,
            "amount_minor": spec["amount_minor"],
            "category_code": spec["_category"].code,
            "policy_limit_minor": spec["_category"].policy_limit_minor,
            "per": spec["_category"].per,
            "over_policy": flag,
            "justification": spec["justification"],
            "label": POLICY_LABEL,
        }
        for number, (spec, flag) in enumerate(zip(specs, evaluate_policy(specs), strict=True), 1)
    ]


# --- workflow --------------------------------------------------------------------------------


def _manager_user(session: Session, employee: Employee) -> int | None:
    if employee.line_manager_employee_id is None:
        return None
    manager = session.get(Employee, employee.line_manager_employee_id)
    return manager.user_id if manager is not None else None


def submit_claim(session: Session, user_id: int, claim_id: int) -> ExpenseReport:
    """draft -> submitted. Needs at least one line, every over-policy line justified, and a line
    manager with a linked user (the manager approves; 422 `no_manager_approver` otherwise)."""
    require_user(session, user_id)
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "draft")
    _may_edit(claim, user_id)
    employee = session.get(Employee, claim.employee_id)
    specs = _existing_specs(session, claim)
    if not specs:
        raise err("empty_document", "A claim needs at least one line to be submitted.")
    _check_justified(specs)
    if _manager_user(session, employee) is None:
        raise err(
            "no_manager_approver",
            f"{employee.employee_number} has no line manager with a user account to approve.",
        )
    claim.total_minor = sum(spec["amount_minor"] for spec in specs)
    claim.status = "submitted"
    claim.submitted_by_user_id = user_id
    claim.submitted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        claim.company_id,
        ENTITY,
        claim.id,
        "submitted",
        claim_number=claim.claim_number,
        total_minor=claim.total_minor,
    )
    return claim


def reopen_claim(session: Session, user_id: int, claim_id: int) -> ExpenseReport:
    """rejected -> draft, so the claimant can correct and resubmit."""
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "rejected")
    _may_edit(claim, user_id)
    claim.status = "draft"
    for column in (
        "manager_approved_by_user_id",
        "manager_approved_at",
        "rejected_by_user_id",
        "rejected_at",
        "rejection_reason",
        "submitted_by_user_id",
        "submitted_at",
    ):
        setattr(claim, column, None)
    session.flush()
    audit(session, user_id, claim.company_id, ENTITY, claim.id, "reopened")
    return claim


def _not_claimant(claim: ExpenseReport, user_id: int) -> None:
    if user_id == claim.claimant_user_id:
        raise err(
            "segregation_of_duties", "The claimant cannot approve or reject their own claim.", 403
        )


def _manager_stage(session: Session, claim: ExpenseReport, user_id: int) -> None:
    _not_claimant(claim, user_id)
    employee = session.get(Employee, claim.employee_id)
    if user_id != _manager_user(session, employee):
        raise err(
            "forbidden",
            "Only the claimant's line manager can approve or reject at this stage.",
            403,
        )


def _finance_stage(claim: ExpenseReport, user_id: int) -> None:
    _not_claimant(claim, user_id)
    if user_id == claim.manager_approved_by_user_id:
        raise err(
            "segregation_of_duties",
            "The finance approver must be a different user from the manager approver.",
            403,
        )


def manager_approve(session: Session, user_id: int, claim_id: int) -> ExpenseReport:
    """submitted -> manager_approved by the claimant's line manager's user (never the claimant)."""
    require_user(session, user_id)
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "submitted")
    _manager_stage(session, claim, user_id)
    session.add(
        ExpenseApproval(
            report_id=claim.id, stage="manager", decision="approved", decided_by_user_id=user_id
        )
    )
    claim.status = "manager_approved"
    claim.manager_approved_by_user_id = user_id
    claim.manager_approved_at = utc_now()
    session.flush()
    audit(session, user_id, claim.company_id, ENTITY, claim.id, "manager_approved")
    return claim


def reject_claim(
    session: Session, user_id: int, claim_id: int, stage: str, reason: str
) -> ExpenseReport:
    """Reject at `stage` ('manager': a submitted claim; 'finance': a manager-approved one) with a
    reason. The same people may act as for approval at that stage. Nothing is posted."""
    require_user(session, user_id)
    if stage not in ("manager", "finance"):
        raise err("invalid_stage", "stage must be 'manager' or 'finance'.")
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(
        claim, "expense claim", "submitted" if stage == "manager" else "manager_approved"
    )
    if stage == "manager":
        _manager_stage(session, claim, user_id)
    else:
        _finance_stage(claim, user_id)
    reason = reason_text(reason)
    session.add(
        ExpenseApproval(
            report_id=claim.id,
            stage=stage,
            decision="rejected",
            decided_by_user_id=user_id,
            reason=reason,
        )
    )
    claim.status = "rejected"
    claim.rejected_by_user_id = user_id
    claim.rejected_at = utc_now()
    claim.rejection_reason = reason
    session.flush()
    audit(
        session, user_id, claim.company_id, ENTITY, claim.id, "rejected", stage=stage, reason=reason
    )
    return claim


def finance_approve(
    session: Session, user_id: int, claim_id: int, gl_date: date | str | None = None
) -> ExpenseReport:
    """manager_approved -> approved, POSTING the claim journal (see the module docstring).

    `gl_date` defaults to the claim's latest line date; it must fall in an open period (409
    `period_not_open` otherwise, nothing saved). The claimant and the manager approver cannot
    approve (403 `segregation_of_duties`)."""
    require_user(session, user_id)
    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    require_status(claim, "expense claim", "manager_approved")
    _finance_stage(claim, user_id)
    require_approval(  # Day 9 approval matrix
        session,
        document_type="expense_claim_finance",
        company_id=claim.company_id,
        amount_minor=claim.total_minor,
        approver_user_id=user_id,
        preparer_user_id=claim.claimant_user_id,
    )
    company = get_company(session, claim.company_id)
    employee = session.get(Employee, claim.employee_id)
    lines = list(
        session.scalars(
            select(ExpenseLine)
            .where(ExpenseLine.report_id == claim.id)
            .order_by(ExpenseLine.line_number)
        )
    )
    posting = as_date(gl_date, "GL date") if gl_date else max(line.expense_date for line in lines)
    accounts = {a.id: a.code for a in session.scalars(select(ChartOfAccount))}
    categories = {c.id: c for c in session.scalars(select(ExpenseCategory))}
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    centres = dict(session.execute(select(CostCentre.id, CostCentre.code)).all())
    currency = company.functional_currency_code
    journal_lines = [
        SubledgerLine(
            account_code=accounts[categories[line.category_id].account_id],
            side="Dr",
            currency_code=currency,
            transaction_amount_minor=line.amount_minor,
            exchange_rate="1.0000",
            description=line.description[:200],
            project_code=projects.get(line.project_id),
            cost_centre_code=centres.get(line.cost_centre_id),
            reference=claim.claim_number,
        )
        for line in lines
    ]
    journal_lines.append(
        SubledgerLine(
            account_code=EMPLOYEE_PAYABLE_ACCOUNT,
            side="Cr",
            currency_code=currency,
            transaction_amount_minor=sum(line.amount_minor for line in lines),
            exchange_rate="1.0000",
            description=f"Expenses payable to {employee.employee_number}",
            counterparty_type="employee",
            counterparty_code=employee.employee_number,
            reference=claim.claim_number,
        )
    )
    journal = post_journal(
        session,
        company_id=company.id,
        source="expense_claim",
        source_reference=claim.claim_number,
        gl_date=posting,
        description=f"Expense claim {claim.claim_number}: {claim.purpose}"[:500],
        lines=journal_lines,
        prepared_by_user_id=claim.manager_approved_by_user_id,
        approved_by_user_id=user_id,
        posted_by_user_id=user_id,
    )
    session.add(
        ExpenseApproval(
            report_id=claim.id, stage="finance", decision="approved", decided_by_user_id=user_id
        )
    )
    claim.journal_id = journal.id
    claim.approved_by_user_id = user_id
    claim.approved_at = utc_now()
    claim.status = "approved"
    session.flush()
    audit(
        session,
        user_id,
        claim.company_id,
        ENTITY,
        claim.id,
        "finance_approved",
        claim_number=claim.claim_number,
        journal_number=journal.journal_number,
        total_minor=claim.total_minor,
    )
    return claim


# --- traceability (AC11) ---------------------------------------------------------------------


@dataclass(frozen=True)
class ClaimTrace:
    claim_id: int
    claim_number: str
    status: str
    journal_id: int | None
    journal_number: str | None
    journal_lines: list[dict[str, Any]]
    project_actual_lines: list[dict[str, Any]]


def claim_for_journal(session: Session, journal_id: int) -> ExpenseReport | None:
    """The claim a posted `expense_claim` journal belongs to (the link back), else None."""
    return session.scalars(
        select(ExpenseReport).where(ExpenseReport.journal_id == journal_id)
    ).first()


def claim_trace(session: Session, claim_id: int, as_at: date | None = None) -> ClaimTrace:
    """Claim -> its journal (lines) -> the Day 6 project actual-cost lines that journal produced.

    Read-only. `as_at` defaults to the journal's GL date. A claim not yet approved has no journal
    and no actual lines."""
    from app.engines.projects.actuals import calculate_project_actuals

    claim = load(session, ExpenseReport, claim_id, "Expense claim")
    if claim.journal_id is None:
        return ClaimTrace(claim.id, claim.claim_number, claim.status, None, None, [], [])
    journal = session.get(JournalHeader, claim.journal_id)
    accounts = {a.id: a.code for a in session.scalars(select(ChartOfAccount))}
    rows = list(
        session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal.id)
            .order_by(JournalLine.line_number)
        )
    )
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    journal_lines = [
        {
            "line_number": row.line_number,
            "account_code": accounts[row.account_id],
            "side": row.side,
            "amount_minor": row.functional_amount_minor,
            "project_code": projects.get(row.project_id),
            "counterparty_type": row.counterparty_type,
            "counterparty_code": row.counterparty_code,
        }
        for row in rows
    ]
    actual: list[dict[str, Any]] = []
    for project_id in sorted({row.project_id for row in rows if row.project_id}):
        result = calculate_project_actuals(session, project_id, as_at or journal.gl_date)
        for item in result["lines"]:
            if item["journal_id"] == journal.id:
                actual.append({**item, "project_code": projects[project_id]})
    return ClaimTrace(
        claim.id,
        claim.claim_number,
        claim.status,
        journal.id,
        journal.journal_number,
        journal_lines,
        actual,
    )
