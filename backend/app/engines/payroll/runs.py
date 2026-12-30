"""Payroll run workflow (Day 7 AC4): create, inputs, calculate, submit, approve, reject, pay, adopt.

    draft -> calculated -> pending_approval -> approved -> paid        (reject: pending -> draft)

- create: company, pay group, pay period, pay date, GL date (an OPEN period), pay-from bank account;
  every eligible employee of the pay group joins with 0 overtime hours. One live run per company +
  pay group + period (409 `run_exists`).
- inputs: overtime hours per employee in centi-hours (integer >= 0). Changing the inputs of a
  calculated run returns it to draft (recalculate before submitting).
- calculate: stores the twelve payslip components per employee (scenario G key names), the run
  totals and the memo allocation; recalculation is allowed until the run is submitted; the whole
  run is refused naming the employee when net pay would be negative.
- submit: calculated -> pending_approval. approve: another user than the preparer (403
  `segregation_of_duties`); posts the run journal (source `payroll`, series PY) through
  `post_subledger_journal` and the run becomes approved.
- reject: another user than the preparer, with a reason; the run ends back in DRAFT and keeps who,
  when and why (`rejected_*` columns, audit row) for the next preparer.
- net pay: `pay_run` posts the net pay journal itself ONLY if no stand-in exists. A posted manual
  journal with this run's number as its reference that is not linked to a run (a stand-in, e.g.
  Day 4's L5) blocks posting (409 `net_pay_journal_exists`), so a second net pay can never be
  posted; `adopt_net_pay_journal` links an EXACT stand-in (no posting, audit row; any difference
  -> 409 `net_pay_journal_mismatch` naming the field). Either way the run becomes paid.

The caller owns the transaction (nothing here commits). Engines do not check permissions (the API
does) but they enforce segregation of duties. Every workflow call writes an audit row. Posting only
through `engines/ledger/subledger.post_subledger_journal`.
"""

from collections.abc import Mapping
from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.access.approval_matrix import require_approval
from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError, _find_period
from app.engines.ledger.subledger import post_subledger_journal
from app.engines.payroll import allocation, loans
from app.engines.payroll import inputs as payroll_inputs
from app.engines.payroll import journal as payroll_journal
from app.engines.payroll.calculator import MAX_OVERTIME_CENTI, PAYSLIP_KEYS, calculate_payslip
from app.engines.payroll.rules import find_rule_set, load_rule_set
from app.engines.treasury._common import (
    as_date,
    as_int,
    as_text,
    audit,
    clean_reason,
    company_prefix,
    err,
    get_company,
    require_open_period,
    require_user,
)
from app.models import (
    BankAccount,
    Employee,
    JournalHeader,
    JournalLine,
    PayrollComponent,
    PayrollCostAllocation,
    PayrollEmployee,
    PayrollRun,
)
from app.models.ledger import ChartOfAccount

ENTITY = "payroll_run"
LIVE_STATUSES = ("draft", "calculated", "pending_approval", "approved", "paid")
# Differences that mean a candidate can never be the run's net pay, nor block a second posting.
NON_BLOCKING_FIELDS = frozenset({"reversed", "already_adopted", "journal_type"})


# --- helpers ------------------------------------------------------------------------------


def _load_run(session: Session, run_id: object) -> PayrollRun:
    run = None
    if isinstance(run_id, int) and not isinstance(run_id, bool):
        run = session.get(PayrollRun, run_id)
    if run is None:
        raise err("not_found", "Payroll run not found.", 404)
    return run


def _require_status(run: PayrollRun, *allowed: str) -> None:
    if run.status not in allowed:
        raise err(
            "invalid_status",
            f"Payroll run {run.run_number} is {run.status}; this action needs "
            f"{' or '.join(allowed)}.",
            409,
            status=run.status,
        )


def _require_other_than_preparer(run: PayrollRun, user_id: int, what: str) -> None:
    if run.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            f"Payroll run {run.run_number} must be {what} by a different user from the preparer.",
            403,
        )


def _journal_error(error: JournalError) -> DocumentError:
    return DocumentError(error.code, error.message, error.http_status, error.extra)


def _members(session: Session, run_id: int) -> list[PayrollEmployee]:
    return list(
        session.scalars(
            select(PayrollEmployee)
            .join(Employee, Employee.id == PayrollEmployee.employee_id)
            .where(PayrollEmployee.run_id == run_id)
            .order_by(Employee.employee_number)
        )
    )


def _clear_calculation(session: Session, run_id: int) -> None:
    session.execute(delete(PayrollComponent).where(PayrollComponent.run_id == run_id))
    session.execute(delete(PayrollCostAllocation).where(PayrollCostAllocation.run_id == run_id))
    session.flush()


def _default_number(session: Session, company_id: int, period_start: date) -> str:
    base = f"PAYROLL-{company_prefix(get_company(session, {'company_id': company_id}))}"
    base = f"{base}-{period_start.year}-{period_start.month:02d}"
    taken = set(
        session.scalars(select(PayrollRun.run_number).where(PayrollRun.run_number.like(f"{base}%")))
    )
    if base not in taken:
        return base
    suffix = 2
    while f"{base}-{suffix}" in taken:
        suffix += 1
    return f"{base}-{suffix}"


def _recheck_placement(session: Session, run: PayrollRun, *, net_pay: bool = False) -> None:
    """The database checks the bank account company and the GL date's period on INSERT only, so the
    engine re-checks them before posting: the bank account belongs to the run's company and is in
    its currency, the GL date (pay date for net pay) lies in an OPEN period, and the run's period is
    the one containing the GL date."""
    bank = session.get(BankAccount, run.bank_account_id)
    company = get_company(session, {"company_id": run.company_id})
    if (
        bank is None
        or bank.company_id != run.company_id
        or bank.currency_code != company.functional_currency_code
    ):
        raise err(
            "invalid_bank_account",
            f"The pay-from bank account of run {run.run_number} does not belong to the run's "
            "company (or is not in its currency).",
            409,
        )
    on = run.pay_date if net_pay else run.gl_date
    require_open_period(session, run.company_id, on)
    if not net_pay:
        # B7-P2-1: G-J1 posts on the GL date but `pay_run` posts on the pay date, so a closed pay
        # period would leave the run approved and unpayable.
        require_open_period(session, run.company_id, run.pay_date)
        period = _find_period(session, run.company_id, run.gl_date)
        if period is None or period.id != run.period_id:
            raise err(
                "period_mismatch",
                f"The GL date of run {run.run_number} is not in the run's period.",
                409,
            )


# --- create and inputs --------------------------------------------------------------------


def create_payroll_run(session: Session, user_id: int, data: Mapping) -> PayrollRun:
    """A new draft run for a company, pay group and pay period (see the module docstring)."""
    require_user(session, user_id)
    company = get_company(session, data)
    pay_group = as_text(data.get("pay_group"), "pay_group", maximum=30)
    start = as_date(data.get("pay_period_start"), "pay_period_start")
    end = as_date(data.get("pay_period_end"), "pay_period_end")
    pay_date = as_date(data.get("pay_date"), "pay_date")
    gl_date = as_date(data.get("gl_date"), "gl_date")
    if end < start:
        raise err("invalid_period", "The pay period must not end before it starts.")
    require_open_period(session, company.id, gl_date)
    require_open_period(session, company.id, pay_date)  # B7-P2-1: net pay posts on the pay date
    period = _find_period(session, company.id, gl_date)
    bank_id = as_int(data.get("bank_account_id"), "bank_account_id", 1, 10**9)
    bank = session.get(BankAccount, bank_id)
    if bank is None or bank.company_id != company.id:
        raise err("invalid_bank_account", "The pay-from bank account must belong to the company.")
    if bank.currency_code != company.functional_currency_code:
        raise err(
            "invalid_bank_account",
            f"The pay-from bank account must be in {company.functional_currency_code}.",
        )
    if data.get("rule_set_id") is not None:
        rules = load_rule_set(session, data["rule_set_id"])
        if rules.company_id != company.id:
            raise err("not_found", "Payroll rule set not found.", 404)
    else:
        rules = find_rule_set(session, company.id, end, data.get("rule_set_code"))
    live = session.scalars(
        select(PayrollRun).where(
            PayrollRun.company_id == company.id,
            PayrollRun.pay_group == pay_group,
            PayrollRun.period_id == period.id,
            PayrollRun.status != "rejected",
        )
    ).first()
    if live is not None:
        raise err(
            "run_exists",
            f"Payroll run {live.run_number} already covers pay group {pay_group} "
            f"for {period.name}.",
            409,
            run_id=live.id,
            run_number=live.run_number,
        )
    number = data.get("run_number")
    if number is None:
        number = _default_number(session, company.id, start)
    else:
        number = as_text(number, "run_number", maximum=30)
        if session.scalars(select(PayrollRun.id).where(PayrollRun.run_number == number)).first():
            raise err("run_number_exists", f"Payroll run number {number} is already used.", 409)
    employees = payroll_inputs.eligible_employees(session, company.id, pay_group, start, end)
    if not employees:
        raise err(
            "no_employees",
            f"Pay group {pay_group} has no active employees for {start} to {end}.",
        )
    run = PayrollRun(
        company_id=company.id,
        run_number=number,
        pay_group=pay_group,
        period_id=period.id,
        pay_period_start=start,
        pay_period_end=end,
        pay_date=pay_date,
        gl_date=gl_date,
        bank_account_id=bank.id,
        rule_set_id=rules.id,
        prepared_by_user_id=user_id,
    )
    session.add(run)
    session.flush()
    for employee in employees:
        session.add(PayrollEmployee(run_id=run.id, employee_id=employee.id, overtime_hours_centi=0))
    session.flush()
    run.employee_count = len(employees)
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        ENTITY,
        run.id,
        "created",
        run_number=run.run_number,
        pay_group=pay_group,
        employees=len(employees),
        rule_set=rules.code,
    )
    return run


def set_run_inputs(
    session: Session, user_id: int, run_id: int, overtime: list[Mapping] | Mapping
) -> PayrollRun:
    """Overtime hours (centi-hours) per employee: a list of `{employee_id | employee_number,
    overtime_hours_centi}` or a mapping `{employee_number: centi-hours}`."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "draft", "calculated")
    if isinstance(overtime, Mapping):
        items = [
            {"employee_number": key, "overtime_hours_centi": value}
            for key, value in overtime.items()
        ]
    elif isinstance(overtime, list | tuple):
        items = list(overtime)
    else:
        raise err("invalid_inputs", "Inputs must be a list of employee overtime hours.")
    if not items:
        raise err("invalid_inputs", "At least one employee input is required.")
    members = {
        member.employee_id: member
        for member in session.scalars(
            select(PayrollEmployee).where(PayrollEmployee.run_id == run.id)
        )
    }
    numbers = {
        employee.employee_number: employee.id
        for employee in session.scalars(select(Employee).where(Employee.id.in_(list(members))))
    }
    changes: dict[int, int] = {}
    for item in items:
        if not isinstance(item, Mapping):
            raise err("invalid_inputs", "Each input must be an object.")
        employee_id = item.get("employee_id")
        if employee_id is None:
            employee_id = numbers.get(item.get("employee_number"))
        if isinstance(employee_id, bool) or employee_id not in members:
            raise err(
                "not_in_run",
                f"Employee {item.get('employee_number') or item.get('employee_id')!r} is not in "
                f"run {run.run_number}.",
                422,
            )
        if employee_id in changes:
            raise err("duplicate_input", "An employee appears twice in the inputs.")
        changes[employee_id] = as_int(
            item.get("overtime_hours_centi"), "overtime_hours_centi", 0, MAX_OVERTIME_CENTI
        )
    if run.status == "calculated":
        _clear_calculation(session, run.id)
        run.status = "draft"
        session.flush()
    for employee_id, centi in changes.items():
        members[employee_id].overtime_hours_centi = centi
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "inputs_set",
        run_number=run.run_number,
        overtime_hours_centi={str(key): value for key, value in sorted(changes.items())},
    )
    return run


# --- calculate ----------------------------------------------------------------------------


def calculate_run(session: Session, user_id: int, run_id: int) -> PayrollRun:
    """Calculate every payslip of the run from the stored rule set and the employee records."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "draft", "calculated")
    rules = load_rule_set(session, run.rule_set_id)
    members = _members(session, run.id)
    if not members:
        raise err("no_employees", f"Payroll run {run.run_number} has no employees.")
    slips: dict[int, dict[str, int]] = {}
    for member in members:
        employee = session.get(Employee, member.employee_id)
        annual = payroll_inputs.salary_on(session, employee, run.pay_period_end)
        elements = payroll_inputs.pay_elements(
            session, employee, run.pay_period_start, run.pay_period_end
        )
        slips[employee.id] = calculate_payslip(
            annual_salary_minor=annual,
            overtime_hours_centi=member.overtime_hours_centi,
            allowances_minor=payroll_inputs.allowances_total(elements),
            other_deductions_minor=payroll_inputs.deductions_total(elements),
            rules=rules,
            employee_number=employee.employee_number,
        )
    loans.check_repayments_within_balance(session, run)
    plan = allocation.plan_allocation(
        session,
        run,
        {employee_id: slip["employer_cost_minor"] for employee_id, slip in slips.items()},
    )
    _clear_calculation(session, run.id)
    for employee_id, slip in slips.items():
        for key in PAYSLIP_KEYS:
            session.add(
                PayrollComponent(
                    run_id=run.id, employee_id=employee_id, component=key, amount_minor=slip[key]
                )
            )
    session.flush()
    allocation.write_allocation(session, run, plan)
    totals = {key: sum(slip[key] for slip in slips.values()) for key in PAYSLIP_KEYS}
    run.employee_count = len(slips)
    run.total_gross_minor = totals["gross_pay_minor"]
    run.total_overtime_minor = totals["overtime_minor"]
    run.total_allowances_minor = totals["allowances_minor"]
    run.total_employee_deductions_minor = (
        totals["employee_pension_minor"]
        + totals["income_tax_minor"]
        + totals["employee_nic_minor"]
        + totals["other_deductions_minor"]
    )
    run.total_net_pay_minor = totals["net_pay_minor"]
    run.total_employer_nic_minor = totals["employer_nic_minor"]
    run.total_employer_pension_minor = totals["employer_pension_minor"]
    run.total_employer_cost_minor = totals["employer_cost_minor"]
    run.calculated_at = utc_now()
    if run.status == "draft":
        run.status = "calculated"
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "calculated",
        run_number=run.run_number,
        employees=len(slips),
        net_pay_minor=totals["net_pay_minor"],
        employer_cost_minor=totals["employer_cost_minor"],
        rule_set=rules.code,
    )
    return run


# --- submit, approve, reject --------------------------------------------------------------


def submit_run(session: Session, user_id: int, run_id: int) -> PayrollRun:
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "calculated")
    run.status = "pending_approval"
    run.submitted_by_user_id = user_id
    run.submitted_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "submitted",
        run_number=run.run_number,
        net_pay_minor=run.total_net_pay_minor,
    )
    return run


def approve_run(session: Session, user_id: int, run_id: int) -> PayrollRun:
    """Approve (another user than the preparer) and post the run journal (G-J1 shape)."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "pending_approval")
    _require_other_than_preparer(run, user_id, "approved")
    _recheck_placement(session, run)
    prepared = payroll_journal.prepare_payroll_journal(session, run)
    require_approval(  # Day 9 approval matrix
        session,
        document_type="payroll_run",
        company_id=run.company_id,
        amount_minor=prepared["totals"]["dr_functional_minor"],
        approver_user_id=user_id,
        preparer_user_id=run.prepared_by_user_id,
    )
    try:
        posted = post_subledger_journal(
            session,
            company_id=run.company_id,
            source="payroll",
            source_reference=run.run_number,
            gl_date=run.gl_date,
            description=prepared["description"],
            lines=payroll_journal.to_subledger_lines(prepared),
            prepared_by_user_id=run.prepared_by_user_id,
            approved_by_user_id=user_id,
            posted_by_user_id=user_id,
        )
    except JournalError as error:
        raise _journal_error(error) from error
    run.status = "approved"
    run.journal_id = posted.id
    run.approved_by_user_id = user_id
    run.approved_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "approved",
        run_number=run.run_number,
        journal_id=posted.id,
        journal_number=posted.journal_number,
        employer_cost_minor=run.total_employer_cost_minor,
    )
    return run


def reject_run(session: Session, user_id: int, run_id: int, reason: object) -> PayrollRun:
    """Reject (another user than the preparer, reason 5-500 characters): the run ends in DRAFT and
    keeps who, when and why."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "pending_approval")
    _require_other_than_preparer(run, user_id, "rejected")
    text = clean_reason(reason)
    run.status = "rejected"
    run.rejected_by_user_id = user_id
    run.rejected_at = utc_now()
    run.rejection_reason = text
    session.flush()
    run.status = "draft"
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "rejected",
        run_number=run.run_number,
        reason=text,
        returned_to="draft",
    )
    return run


# --- net pay: post or adopt ---------------------------------------------------------------


def _journal_dimensions(line: JournalLine) -> dict:
    return {
        key: value
        for key, value in (
            ("project_id", line.project_id),
            ("cost_centre_id", line.cost_centre_id),
            ("counterparty_type", line.counterparty_type),
            ("counterparty_code", line.counterparty_code),
        )
        if value is not None
    }


def _net_pay_differences(session: Session, run: PayrollRun, journal: JournalHeader) -> list[dict]:
    """How `journal` differs from the run's net pay journal (empty list = an exact stand-in)."""
    found: list[dict] = []

    def diff(field: str, expected: object, actual: object) -> None:
        found.append({"field": field, "expected": expected, "actual": actual})

    if journal.company_id != run.company_id:
        diff("company_id", run.company_id, journal.company_id)
    if journal.status != "posted":
        diff("status", "posted", journal.status)
    if journal.source != "manual":
        diff("source", "manual", journal.source)
    if journal.journal_type == "reversal":
        diff("journal_type", "not a reversal", journal.journal_type)
    if journal.reference != run.run_number:
        diff("reference", run.run_number, journal.reference)
    if journal.gl_date != run.pay_date:
        diff("gl_date", run.pay_date.isoformat(), journal.gl_date.isoformat())
    owner = session.scalars(
        select(PayrollRun).where(
            (PayrollRun.net_pay_journal_id == journal.id) | (PayrollRun.journal_id == journal.id)
        )
    ).first()
    if owner is not None:
        diff("already_adopted", None, owner.run_number)
    if session.scalars(
        select(JournalHeader.id).where(
            JournalHeader.reverses_journal_id == journal.id, JournalHeader.status != "rejected"
        )
    ).first():
        diff("reversed", False, True)
    lines = list(
        session.execute(
            select(JournalLine, ChartOfAccount.code)
            .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
            .where(JournalLine.journal_id == journal.id)
            .order_by(JournalLine.line_number)
        )
    )
    net = run.total_net_pay_minor
    if len(lines) != 2:
        diff("lines", 2, len(lines))
        return found
    expected = {
        "Dr": payroll_journal.NET_WAGES_ACCOUNT,
        "Cr": payroll_journal.bank_gl_code(session, run),
    }
    currency = journal.currency_code
    for side in ("Dr", "Cr"):
        match = [(line, code) for line, code in lines if line.side == side]
        if len(match) != 1:
            diff(f"{side.lower()}_line", 1, len(match))
            continue
        line, code = match[0]
        tag = side.lower()
        if code != expected[side]:
            diff(f"{tag}_account", expected[side], code)
        if line.transaction_amount_minor != net:
            diff(f"{tag}_amount", net, line.transaction_amount_minor)
        if line.functional_amount_minor != net:
            diff(f"{tag}_functional_amount", net, line.functional_amount_minor)
        if line.currency_code != currency or line.exchange_rate != payroll_journal.RATE:
            diff(
                f"{tag}_currency_rate",
                f"{currency} {payroll_journal.RATE}",
                f"{line.currency_code} {line.exchange_rate}",
            )
        dimensions = _journal_dimensions(line)
        if dimensions:
            diff(f"{tag}_dimensions", {}, dimensions)
    return found


def _candidate_row(session: Session, run: PayrollRun, journal: JournalHeader) -> dict:
    differences = _net_pay_differences(session, run, journal)
    lines = []
    for line, code in session.execute(
        select(JournalLine, ChartOfAccount.code)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(JournalLine.journal_id == journal.id)
        .order_by(JournalLine.line_number)
    ):
        lines.append(
            {
                "line": line.line_number,
                "account": code,
                "side": line.side,
                "txn_currency": line.currency_code,
                "txn_amount_minor": line.transaction_amount_minor,
                "rate": line.exchange_rate,
                "functional_amount_minor": line.functional_amount_minor,
                "dimensions": _journal_dimensions(line),
            }
        )
    return {
        "journal_id": journal.id,
        "journal_number": journal.journal_number,
        "gl_date": journal.gl_date.isoformat(),
        "reference": journal.reference,
        "description": journal.description,
        "lines": lines,
        "adoptable": not differences,
        "differences": differences,
        "blocks_posting": not any(item["field"] in NON_BLOCKING_FIELDS for item in differences),
    }


def net_pay_candidates(session: Session, run_id: int) -> list[dict]:
    """Posted manual journals of the run's company whose reference is the run number (stand-ins
    for its net pay), each with its lines and `differences` from the run's net pay (empty =
    adoptable)."""
    run = _load_run(session, run_id)
    journals = session.scalars(
        select(JournalHeader)
        .where(
            JournalHeader.company_id == run.company_id,
            JournalHeader.status == "posted",
            JournalHeader.source == "manual",
            JournalHeader.reference == run.run_number,
        )
        .order_by(JournalHeader.id)
    )
    return [_candidate_row(session, run, journal) for journal in journals]


def pay_run(session: Session, user_id: int, run_id: int) -> PayrollRun:
    """Post net pay (G-J2 shape) through the run, unless a stand-in exists (then 409
    `net_pay_journal_exists`: adopt it instead). The user must differ from the preparer."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "approved")
    if run.net_pay_journal_id is not None:
        raise err("invalid_status", f"Run {run.run_number} already has its net pay journal.", 409)
    _require_other_than_preparer(run, user_id, "paid")
    blocking = [row for row in net_pay_candidates(session, run.id) if row["blocks_posting"]]
    if blocking:
        raise err(
            "net_pay_journal_exists",
            f"A posted journal ({', '.join(str(row['journal_number']) for row in blocking)}) "
            f"already references run {run.run_number}; the engine will not post a second net pay "
            "journal. Adopt it (it must match exactly) or reverse it first.",
            409,
            candidates=[
                {
                    "journal_id": row["journal_id"],
                    "journal_number": row["journal_number"],
                    "adoptable": row["adoptable"],
                    "differences": row["differences"],
                }
                for row in blocking
            ],
        )
    _recheck_placement(session, run, net_pay=True)
    prepared = payroll_journal.prepare_net_pay_journal(session, run)
    try:
        posted = post_subledger_journal(
            session,
            company_id=run.company_id,
            source="payroll",
            source_reference=f"{run.run_number}/NET",
            gl_date=run.pay_date,
            description=prepared["description"],
            lines=payroll_journal.to_subledger_lines(prepared),
            prepared_by_user_id=run.prepared_by_user_id,
            approved_by_user_id=user_id,
            posted_by_user_id=user_id,
        )
    except JournalError as error:
        raise _journal_error(error) from error
    run.net_pay_journal_id = posted.id
    run.net_pay_mode = "posted"
    run.status = "paid"
    run.paid_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "net_pay_posted",
        run_number=run.run_number,
        journal_id=posted.id,
        journal_number=posted.journal_number,
        net_pay_minor=run.total_net_pay_minor,
    )
    return run


def adopt_net_pay_journal(
    session: Session, user_id: int, run_id: int, journal_id: int
) -> PayrollRun:
    """Link an existing stand-in journal as the run's net pay journal (no posting). Any difference
    from the run's net pay -> 409 `net_pay_journal_mismatch` naming the field."""
    require_user(session, user_id)
    run = _load_run(session, run_id)
    _require_status(run, "approved")
    if run.net_pay_journal_id is not None:
        raise err("invalid_status", f"Run {run.run_number} already has its net pay journal.", 409)
    _require_other_than_preparer(run, user_id, "adopted")
    journal = None
    if isinstance(journal_id, int) and not isinstance(journal_id, bool):
        journal = session.get(JournalHeader, journal_id)
    if journal is None:
        raise err("not_found", "Journal not found.", 404)
    differences = _net_pay_differences(session, run, journal)
    if differences:
        first = differences[0]
        raise err(
            "net_pay_journal_mismatch",
            f"Journal {journal.journal_number or journal.id} cannot be adopted as the net pay of "
            f"run {run.run_number}: {first['field']} is {first['actual']!r}, expected "
            f"{first['expected']!r}.",
            409,
            field=first["field"],
            differences=differences,
        )
    run.net_pay_journal_id = journal.id
    run.net_pay_mode = "adopted"
    run.adopted_by_user_id = user_id
    run.adopted_at = utc_now()
    run.status = "paid"
    run.paid_at = utc_now()
    session.flush()
    audit(
        session,
        user_id,
        [run.company_id],
        ENTITY,
        run.id,
        "net_pay_adopted",
        run_number=run.run_number,
        journal_id=journal.id,
        journal_number=journal.journal_number,
        net_pay_minor=run.total_net_pay_minor,
    )
    return run


# --- views --------------------------------------------------------------------------------


def run_totals(session: Session, run_id: int) -> dict[str, int]:
    """Σ of every payslip component (the twelve scenario G total keys)."""
    totals = payroll_journal.component_totals(session, run_id)
    return {key: totals.get(key, 0) for key in PAYSLIP_KEYS}


def payslips(session: Session, run_id: int) -> list[dict]:
    run = _load_run(session, run_id)
    amounts: dict[int, dict[str, int]] = {}
    for row in session.scalars(select(PayrollComponent).where(PayrollComponent.run_id == run.id)):
        amounts.setdefault(row.employee_id, {})[row.component] = row.amount_minor
    scope = load_rule_set(session, run.rule_set_id).scope_warning
    slips = []
    for member in _members(session, run.id):
        employee = session.get(Employee, member.employee_id)
        components = amounts.get(employee.id, {})
        slips.append(
            {
                "run_id": run.id,
                "run_number": run.run_number,
                "employee_id": employee.id,
                "employee_number": employee.employee_number,
                "employee_name": f"{employee.first_name} {employee.last_name}",
                "job_title": employee.job_title,
                "cost_centre_id": employee.cost_centre_id,
                "overtime_hours_centi": member.overtime_hours_centi,
                "components": {key: components[key] for key in PAYSLIP_KEYS if key in components},
                "scope_warning": scope,
            }
        )
    return slips


def payslip(session: Session, run_id: int, employee_id: int) -> dict:
    for slip in payslips(session, run_id):
        if slip["employee_id"] == employee_id:
            return slip
    raise err("not_found", "Payslip not found.", 404)


def run_figures(session: Session, run_id: int, as_at: date | None = None) -> dict[str, int]:
    """The run's headline figures: its own totals plus the 2210 / 2220 / 2230 ledger balances at
    `as_at` (default the pay period end)."""
    run = _load_run(session, run_id)
    as_at = as_at or run.pay_period_end
    return {
        "gross_pay_minor": run.total_gross_minor,
        "overtime_minor": run.total_overtime_minor,
        "allowances_minor": run.total_allowances_minor,
        "total_employee_deductions_minor": run.total_employee_deductions_minor,
        "net_pay_minor": run.total_net_pay_minor,
        "employer_nic_minor": run.total_employer_nic_minor,
        "employer_pension_minor": run.total_employer_pension_minor,
        "total_employer_cost_minor": run.total_employer_cost_minor,
        "paye_and_nic_payable_minor": -loans.ledger_balance(session, run.company_id, "2210", as_at),
        "pension_payable_minor": -loans.ledger_balance(session, run.company_id, "2220", as_at),
        "net_wages_payable_after_payment_minor": -loans.ledger_balance(
            session, run.company_id, "2230", as_at
        ),
    }


def allowed_actions(session: Session, run: PayrollRun) -> list[str]:
    if run.status == "draft":
        return ["set_inputs", "calculate"]
    if run.status == "calculated":
        return ["set_inputs", "calculate", "submit"]
    if run.status == "pending_approval":
        return ["approve", "reject"]
    if run.status == "approved":
        blocking = [row for row in net_pay_candidates(session, run.id) if row["blocks_posting"]]
        if not blocking:
            return ["pay"]
        return ["adopt_net_pay"] if any(row["adoptable"] for row in blocking) else []
    return []


def run_view(session: Session, run_id: int) -> dict:
    """The run with totals, payslips, journal preview or posted journals, `scope_warning` and the
    memo allocation (every screen that shows a figure carries the scope warning)."""
    run = _load_run(session, run_id)
    rules = load_rule_set(session, run.rule_set_id)
    calculated = run.status != "draft" or run.calculated_at is not None
    view = {
        "id": run.id,
        "run_number": run.run_number,
        "company_id": run.company_id,
        "pay_group": run.pay_group,
        "period_id": run.period_id,
        "pay_period_start": run.pay_period_start.isoformat(),
        "pay_period_end": run.pay_period_end.isoformat(),
        "pay_date": run.pay_date.isoformat(),
        "gl_date": run.gl_date.isoformat(),
        "bank_account_id": run.bank_account_id,
        "status": run.status,
        "employee_count": run.employee_count,
        "rule_set": rules.as_dict(),
        "scope_warning": rules.scope_warning,
        "totals": run_totals(session, run.id),
        "payslips": payslips(session, run.id),
        "journal_id": run.journal_id,
        "net_pay_journal_id": run.net_pay_journal_id,
        "net_pay_mode": run.net_pay_mode,
        "prepared_by_user_id": run.prepared_by_user_id,
        "submitted_by_user_id": run.submitted_by_user_id,
        "approved_by_user_id": run.approved_by_user_id,
        "adopted_by_user_id": run.adopted_by_user_id,
        "last_rejection": (
            {
                "by_user_id": run.rejected_by_user_id,
                "at": run.rejected_at.isoformat(),
                "reason": run.rejection_reason,
            }
            if run.rejected_at is not None
            else None
        ),
        "allocation": allocation.run_allocation(session, run.id),
        "journal_preview": None,
        "net_pay_preview": None,
        "net_pay_candidates": [],
        "allowed_actions": allowed_actions(session, run),
    }
    if calculated and run.status in ("calculated", "pending_approval") and run.journal_id is None:
        view["journal_preview"] = payroll_journal.prepare_payroll_journal(session, run)
    if run.status == "approved":
        view["net_pay_preview"] = payroll_journal.prepare_net_pay_journal(session, run)
        view["net_pay_candidates"] = net_pay_candidates(session, run.id)
    return view


def list_runs(session: Session, company_id: int) -> list[dict]:
    return [
        {
            "id": run.id,
            "run_number": run.run_number,
            "pay_group": run.pay_group,
            "pay_period_start": run.pay_period_start.isoformat(),
            "pay_period_end": run.pay_period_end.isoformat(),
            "pay_date": run.pay_date.isoformat(),
            "status": run.status,
            "employee_count": run.employee_count,
            "total_net_pay_minor": run.total_net_pay_minor,
            "total_employer_cost_minor": run.total_employer_cost_minor,
        }
        for run in session.scalars(
            select(PayrollRun)
            .where(PayrollRun.company_id == company_id)
            .order_by(PayrollRun.pay_period_start.desc(), PayrollRun.id.desc())
        )
    ]
