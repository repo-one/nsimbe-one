"""Payroll rule sets: the STORED rule set a run reads (never constants).

A rule set is illustrative, not statutory (CONVENTIONS section 7). `load_rule_set` returns an
immutable `RuleSet` with the percentages as `Decimal` (text in the table, so no float is ever
involved) and the thresholds as integer minor units.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.models import PayrollRuleSet


@dataclass(frozen=True)
class RuleSet:
    id: int
    company_id: int
    code: str
    label: str
    effective_from: date
    hours_divisor: int
    overtime_multiplier: Decimal
    employee_pension_pct: Decimal
    employer_pension_pct: Decimal
    income_tax_pct: Decimal
    income_tax_threshold_minor: int
    employee_nic_pct: Decimal
    employee_nic_threshold_minor: int
    employer_nic_pct: Decimal
    employer_nic_threshold_minor: int
    scope_warning: str

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "company_id": self.company_id,
            "code": self.code,
            "label": self.label,
            "effective_from": self.effective_from.isoformat(),
            "hours_divisor": self.hours_divisor,
            "overtime_multiplier": format(self.overtime_multiplier, "f"),
            "employee_pension_pct": format(self.employee_pension_pct, "f"),
            "employer_pension_pct": format(self.employer_pension_pct, "f"),
            "income_tax_pct": format(self.income_tax_pct, "f"),
            "income_tax_threshold_minor": self.income_tax_threshold_minor,
            "employee_nic_pct": format(self.employee_nic_pct, "f"),
            "employee_nic_threshold_minor": self.employee_nic_threshold_minor,
            "employer_nic_pct": format(self.employer_nic_pct, "f"),
            "employer_nic_threshold_minor": self.employer_nic_threshold_minor,
            "is_illustrative": True,
            "scope_warning": self.scope_warning,
        }


def from_row(row: PayrollRuleSet) -> RuleSet:
    return RuleSet(
        id=row.id,
        company_id=row.company_id,
        code=row.code,
        label=row.label,
        effective_from=row.effective_from,
        hours_divisor=row.hours_divisor,
        overtime_multiplier=Decimal(row.overtime_multiplier),
        employee_pension_pct=Decimal(row.employee_pension_pct),
        employer_pension_pct=Decimal(row.employer_pension_pct),
        income_tax_pct=Decimal(row.income_tax_pct),
        income_tax_threshold_minor=row.income_tax_threshold_minor,
        employee_nic_pct=Decimal(row.employee_nic_pct),
        employee_nic_threshold_minor=row.employee_nic_threshold_minor,
        employer_nic_pct=Decimal(row.employer_nic_pct),
        employer_nic_threshold_minor=row.employer_nic_threshold_minor,
        scope_warning=row.scope_warning,
    )


def load_rule_set(session: Session, rule_set_id: int) -> RuleSet:
    row = None
    if isinstance(rule_set_id, int) and not isinstance(rule_set_id, bool):
        row = session.get(PayrollRuleSet, rule_set_id)
    if row is None:
        raise DocumentError("not_found", "Payroll rule set not found.", 404)
    return from_row(row)


def find_rule_set(session: Session, company_id: int, on: date, code: str | None = None) -> RuleSet:
    """The rule set of a company in force on `on` (the latest `effective_from` <= `on`), or the
    named one. 422 `no_rule_set` when there is none."""
    query = select(PayrollRuleSet).where(
        PayrollRuleSet.company_id == company_id, PayrollRuleSet.effective_from <= on
    )
    if code is not None:
        query = query.where(PayrollRuleSet.code == code)
    row = session.scalars(query.order_by(PayrollRuleSet.effective_from.desc())).first()
    if row is None:
        raise DocumentError(
            "no_rule_set", f"No payroll rule set is in force for the company on {on}.", 422
        )
    return from_row(row)


def list_rule_sets(session: Session, company_id: int) -> list[dict]:
    rows = session.scalars(
        select(PayrollRuleSet)
        .where(PayrollRuleSet.company_id == company_id)
        .order_by(PayrollRuleSet.effective_from, PayrollRuleSet.id)
    )
    return [from_row(row).as_dict() for row in rows]
