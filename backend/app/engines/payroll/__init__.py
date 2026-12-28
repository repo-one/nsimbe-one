"""Day 7 payroll engine (PART 6, scenario G): calculator, journals, run workflow, loans,
memo cost allocation and liabilities. UI-agnostic; the caller owns the transaction."""

from app.engines.payroll.allocation import LABEL as ALLOCATION_LABEL
from app.engines.payroll.allocation import allocate_amount, run_allocation
from app.engines.payroll.calculator import (
    PAYSLIP_KEYS,
    calculate_deductions,
    calculate_employer_costs,
    calculate_gross_pay,
    calculate_overtime,
    calculate_payslip,
)
from app.engines.payroll.journal import (
    prepare_net_pay_journal,
    prepare_payroll_journal,
)
from app.engines.payroll.liabilities import payroll_liabilities
from app.engines.payroll.loans import loan_register
from app.engines.payroll.rules import RuleSet, find_rule_set, list_rule_sets, load_rule_set
from app.engines.payroll.runs import (
    adopt_net_pay_journal,
    approve_run,
    calculate_run,
    create_payroll_run,
    list_runs,
    net_pay_candidates,
    pay_run,
    payslip,
    payslips,
    reject_run,
    run_figures,
    run_totals,
    run_view,
    set_run_inputs,
    submit_run,
)

__all__ = [
    "ALLOCATION_LABEL",
    "PAYSLIP_KEYS",
    "RuleSet",
    "adopt_net_pay_journal",
    "allocate_amount",
    "approve_run",
    "calculate_deductions",
    "calculate_employer_costs",
    "calculate_gross_pay",
    "calculate_overtime",
    "calculate_payslip",
    "calculate_run",
    "create_payroll_run",
    "find_rule_set",
    "list_rule_sets",
    "list_runs",
    "loan_register",
    "load_rule_set",
    "net_pay_candidates",
    "pay_run",
    "payroll_liabilities",
    "payslip",
    "payslips",
    "prepare_net_pay_journal",
    "prepare_payroll_journal",
    "reject_run",
    "run_allocation",
    "run_figures",
    "run_totals",
    "run_view",
    "set_run_inputs",
    "submit_run",
]
