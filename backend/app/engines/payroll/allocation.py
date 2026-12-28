"""Memo cost allocation of a payroll run (lead decision D3): NEVER posted, never in project actuals.

Each employee carries allocation shares (cost centre, optional project, 2 dp percentage, one set
in force per effective date, Σ = 100.00). The run's allocation of an employee's employer cost is
`HALF_UP(employer cost x share / 100)` per line with the rounding residue added to the line with
the largest share (the first of equal shares), so every employee ties to the minor unit and the
run ties to its total employer cost. An employee with no shares in force is allocated 100.00 % to
their own cost centre (shown as the default). Costs reach project actuals only through the ledger
(contractor self-bills, expense claims), never through this memo.
"""

from datetime import date
from decimal import Decimal, localcontext

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.payroll.calculator import round_half_up
from app.models import (
    CostCentre,
    Employee,
    EmployeeCostAllocation,
    PayrollCostAllocation,
    PayrollRun,
    Project,
)

LABEL = "Memo allocation — not posted to the ledger; not in project actual cost"
TOTAL_SHARE = Decimal("100.00")


def shares_in_force(session: Session, employee: Employee, on: date) -> list[dict]:
    """The employee's allocation shares in force on `on` (the latest effective date <= `on`)."""
    latest = session.scalars(
        select(EmployeeCostAllocation.effective_from)
        .where(
            EmployeeCostAllocation.employee_id == employee.id,
            EmployeeCostAllocation.effective_from <= on,
        )
        .order_by(EmployeeCostAllocation.effective_from.desc())
    ).first()
    if latest is None:
        return [
            {
                "cost_centre_id": employee.cost_centre_id,
                "project_id": None,
                "share": "100.00",
                "default": True,
            }
        ]
    rows = session.scalars(
        select(EmployeeCostAllocation)
        .where(
            EmployeeCostAllocation.employee_id == employee.id,
            EmployeeCostAllocation.effective_from == latest,
        )
        .order_by(EmployeeCostAllocation.id)
    )
    shares = [
        {
            "cost_centre_id": row.cost_centre_id,
            "project_id": row.project_id,
            "share": row.share,
            "default": False,
        }
        for row in rows
    ]
    if sum((Decimal(item["share"]) for item in shares), Decimal(0)) != TOTAL_SHARE:
        raise DocumentError(
            "allocation_shares_invalid",
            f"The allocation shares of {employee.employee_number} do not add up to 100.00.",
            422,
            {"employee_number": employee.employee_number},
        )
    return shares


def allocate_amount(amount_minor: int, shares: list[str]) -> list[int]:
    """Split `amount_minor` over `shares` (2 dp strings summing to 100.00): HALF_UP per share,
    residue to the largest share (the first of equals). The parts always add up to the amount."""
    with localcontext() as context:
        context.prec = 60
        parts = [round_half_up(Decimal(amount_minor) * Decimal(s) / Decimal(100)) for s in shares]
    residue = amount_minor - sum(parts)
    if residue:
        largest = max(range(len(shares)), key=lambda index: (Decimal(shares[index]), -index))
        parts[largest] += residue
    return parts


def plan_allocation(
    session: Session, run: PayrollRun, employer_costs: dict[int, int]
) -> list[dict]:
    """The memo allocation lines of every employee (`employer_costs`: employee id -> employer
    cost), validated and computed before anything is written: an employee whose shares in force do
    not add up to exactly 100.00 refuses the whole run (422, naming the employee)."""
    plan = []
    for employee_id in sorted(employer_costs):
        employee = session.get(Employee, employee_id)
        shares = shares_in_force(session, employee, run.pay_period_end)
        parts = allocate_amount(employer_costs[employee_id], [item["share"] for item in shares])
        for item, amount in zip(shares, parts, strict=True):
            plan.append({"employee_id": employee_id, "amount_minor": amount, **item})
    return plan


def write_allocation(session: Session, run: PayrollRun, plan: list[dict]) -> None:
    """Replace the run's memo allocation lines with `plan`."""
    session.execute(delete(PayrollCostAllocation).where(PayrollCostAllocation.run_id == run.id))
    session.flush()
    for item in plan:
        session.add(
            PayrollCostAllocation(
                run_id=run.id,
                employee_id=item["employee_id"],
                cost_centre_id=item["cost_centre_id"],
                project_id=item["project_id"],
                share=item["share"],
                amount_minor=item["amount_minor"],
            )
        )
    session.flush()


def run_allocation(session: Session, run_id: int) -> dict:
    """The memo allocation of a run: lines, totals by cost centre and by project, tie-out."""
    run = session.get(PayrollRun, run_id)
    if run is None:
        raise DocumentError("not_found", "Payroll run not found.", 404)
    rows = session.execute(
        select(PayrollCostAllocation, Employee.employee_number, CostCentre, Project.code)
        .join(Employee, Employee.id == PayrollCostAllocation.employee_id)
        .join(CostCentre, CostCentre.id == PayrollCostAllocation.cost_centre_id)
        .outerjoin(Project, Project.id == PayrollCostAllocation.project_id)
        .where(PayrollCostAllocation.run_id == run_id)
        .order_by(Employee.employee_number, PayrollCostAllocation.id)
    ).all()
    lines = []
    by_cost_centre: dict[int, dict] = {}
    by_project: dict[int, dict] = {}
    for row, number, cost_centre, project_code in rows:
        lines.append(
            {
                "employee_id": row.employee_id,
                "employee_number": number,
                "cost_centre_id": cost_centre.id,
                "cost_centre_code": cost_centre.code,
                "cost_centre_name": cost_centre.name,
                "project_id": row.project_id,
                "project_code": project_code,
                "share": row.share,
                "amount_minor": row.amount_minor,
            }
        )
        group = by_cost_centre.setdefault(
            cost_centre.id,
            {"cost_centre_id": cost_centre.id, "code": cost_centre.code, "amount_minor": 0},
        )
        group["amount_minor"] += row.amount_minor
        if row.project_id is not None:
            project = by_project.setdefault(
                row.project_id,
                {"project_id": row.project_id, "code": project_code, "amount_minor": 0},
            )
            project["amount_minor"] += row.amount_minor
    total = sum(line["amount_minor"] for line in lines)
    return {
        "run_id": run.id,
        "run_number": run.run_number,
        "label": LABEL,
        "posted": False,
        "lines": lines,
        "by_cost_centre": list(by_cost_centre.values()),
        "by_project": list(by_project.values()),
        "total_minor": total,
        "employer_cost_minor": run.total_employer_cost_minor,
        "difference_minor": total - run.total_employer_cost_minor,
        "ties_to_employer_cost": total == run.total_employer_cost_minor,
    }
