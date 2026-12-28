"""Payroll calculator (PART 6): pure functions of (employee inputs, rule set).

Inputs: integer minor units (GBP pence), hours in centi-hours, a `RuleSet` (the stored rule set).
Outputs: integer minor units. Financial assumptions (CONVENTIONS section 3, scenario G): every
component is computed per employee and rounded ONCE with HALF_UP to the minor unit; a component
that feeds another is used at its rounded value (income tax uses the rounded employee pension; net
pay uses the rounded components); thresholds floor at zero (`max(0, ...)`). No float anywhere:
division happens once, last, in a 60-digit `Decimal` context so an exact half is detected exactly.
Validation: amounts and hours are integers (not bool) >= 0; net pay below zero is refused naming
the employee (422 `negative_net_pay`). The keys of a payslip are the scenario G per-employee keys.
"""

from decimal import ROUND_HALF_UP, Decimal, localcontext

from app.engines.errors import DocumentError
from app.engines.payroll.rules import RuleSet

PAYSLIP_KEYS = (
    "salary_minor",
    "overtime_minor",
    "allowances_minor",
    "gross_pay_minor",
    "employee_pension_minor",
    "income_tax_minor",
    "employee_nic_minor",
    "other_deductions_minor",
    "net_pay_minor",
    "employer_nic_minor",
    "employer_pension_minor",
    "employer_cost_minor",
)
MAX_MINOR = 10**13
MAX_OVERTIME_CENTI = 74_400  # 744 hours: more than a month has


def _count(value: object, name: str, maximum: int = MAX_MINOR) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise DocumentError(
            "invalid_amount", f"{name} must be a whole number between 0 and {maximum}.", 422
        )
    return value


def round_half_up(value: Decimal) -> int:
    """HALF_UP to a whole minor unit (the single rounding of a component)."""
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _pct_of(amount_minor: int, pct: Decimal) -> int:
    with localcontext() as context:
        context.prec = 60
        return round_half_up(Decimal(amount_minor) * pct / Decimal(100))


def calculate_overtime(annual_salary_minor: int, overtime_hours_centi: int, rules: RuleSet) -> int:
    """overtime hours x multiplier x (annual salary / divisor), the hourly rate NOT rounded, the
    product rounded once."""
    annual = _count(annual_salary_minor, "annual_salary_minor")
    centi = _count(overtime_hours_centi, "overtime_hours_centi", MAX_OVERTIME_CENTI)
    with localcontext() as context:
        context.prec = 60
        value = (
            Decimal(annual)
            * Decimal(centi)
            * rules.overtime_multiplier
            / (Decimal(rules.hours_divisor) * Decimal(100))
        )
        return round_half_up(value)


def calculate_gross_pay(
    annual_salary_minor: int, overtime_minor: int, allowances_minor: int, rules: RuleSet
) -> dict:
    """Monthly salary (annual / 12, rounded once) + overtime + allowances."""
    annual = _count(annual_salary_minor, "annual_salary_minor")
    overtime = _count(overtime_minor, "overtime_minor")
    allowances = _count(allowances_minor, "allowances_minor")
    with localcontext() as context:
        context.prec = 60
        salary = round_half_up(Decimal(annual) / Decimal(12))
    return {
        "salary_minor": salary,
        "overtime_minor": overtime,
        "allowances_minor": allowances,
        "gross_pay_minor": salary + overtime + allowances,
    }


def calculate_deductions(
    gross_pay_minor: int,
    other_deductions_minor: int,
    rules: RuleSet,
    employee_number: str | None = None,
) -> dict:
    """Employee pension (on gross), income tax (on gross less the ROUNDED pension, above the
    threshold), employee NIC (above its threshold), the post-tax deduction, and net pay."""
    gross = _count(gross_pay_minor, "gross_pay_minor")
    other = _count(other_deductions_minor, "other_deductions_minor")
    pension = _pct_of(gross, rules.employee_pension_pct)
    tax = _pct_of(max(0, gross - pension - rules.income_tax_threshold_minor), rules.income_tax_pct)
    nic = _pct_of(max(0, gross - rules.employee_nic_threshold_minor), rules.employee_nic_pct)
    net = gross - pension - tax - nic - other
    if net < 0:
        who = f" for employee {employee_number}" if employee_number else ""
        raise DocumentError(
            "negative_net_pay",
            f"Net pay{who} would be negative ({net} minor units); the run cannot be calculated.",
            422,
            {"employee_number": employee_number, "net_pay_minor": net},
        )
    return {
        "employee_pension_minor": pension,
        "income_tax_minor": tax,
        "employee_nic_minor": nic,
        "other_deductions_minor": other,
        "total_employee_deductions_minor": pension + tax + nic + other,
        "net_pay_minor": net,
    }


def calculate_employer_costs(gross_pay_minor: int, rules: RuleSet) -> dict:
    """Employer NIC (above its threshold), employer pension (on gross) and the total employer
    cost (gross + both)."""
    gross = _count(gross_pay_minor, "gross_pay_minor")
    nic = _pct_of(max(0, gross - rules.employer_nic_threshold_minor), rules.employer_nic_pct)
    pension = _pct_of(gross, rules.employer_pension_pct)
    return {
        "employer_nic_minor": nic,
        "employer_pension_minor": pension,
        "employer_cost_minor": gross + nic + pension,
    }


def calculate_payslip(
    *,
    annual_salary_minor: int,
    overtime_hours_centi: int,
    allowances_minor: int,
    other_deductions_minor: int,
    rules: RuleSet,
    employee_number: str | None = None,
) -> dict[str, int]:
    """One employee's payslip: the twelve scenario G components, in YAML key order."""
    overtime = calculate_overtime(annual_salary_minor, overtime_hours_centi, rules)
    gross = calculate_gross_pay(annual_salary_minor, overtime, allowances_minor, rules)
    deductions = calculate_deductions(
        gross["gross_pay_minor"], other_deductions_minor, rules, employee_number
    )
    employer = calculate_employer_costs(gross["gross_pay_minor"], rules)
    merged = {**gross, **deductions, **employer}
    return {key: merged[key] for key in PAYSLIP_KEYS}
