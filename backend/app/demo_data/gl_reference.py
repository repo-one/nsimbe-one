"""Day 2 reference data: the group-wide chart of accounts (CONVENTIONS s.8) and the 12 projects.

All data is fictional. The chart holds the 33 bar accounts (`BAR_CHART_OF_ACCOUNTS`; names are the
text before any parenthetical in the bar table and the parenthetical, where useful, is the
description) plus the 7 bank GL accounts Day 4 adds (`DAY4_BANK_ACCOUNTS`; CONVENTIONS s.8 allows
new accounts but never a change to a bar code) and the 2 intercompany accounts Day 5 adds
(`DAY5_INTERCOMPANY_ACCOUNTS`) and the 4 workforce accounts Day 7 adds (`DAY7_ACCOUNTS`): 46 in
all (`CHART_OF_ACCOUNTS`, sorted by code).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChartOfAccount, Company, Project


def _account(
    code, name, account_type, normal_side, *, contra=False, control=None, description=None
):
    return {
        "code": code,
        "name": name,
        "account_type": account_type,
        "normal_side": normal_side,
        "is_contra": contra,
        "control_type": control,
        "description": description,
    }


BAR_CHART_OF_ACCOUNTS = (
    _account("1010", "Bank – GBP operating account", "asset", "Dr"),
    _account("1020", "Bank – EUR account", "asset", "Dr", description="EUR-denominated"),
    _account("1100", "Trade debtors", "asset", "Dr", control="customer", description="AR control"),
    _account(
        "1110",
        "Contract asset – retentions",
        "asset",
        "Dr",
        description="retention held by customers, conditional on certificates; IFRS 15.107",
    ),
    _account("1150", "Contract asset – unbilled work", "asset", "Dr", description="WIP"),
    _account("1190", "Employee loans", "asset", "Dr"),
    _account("1200", "Prepayments", "asset", "Dr"),
    _account("1210", "Deposits and other receivables", "asset", "Dr"),
    _account("1500", "Plant and equipment – cost", "asset", "Dr"),
    _account("1510", "Plant and equipment – accumulated depreciation", "asset", "Cr", contra=True),
    _account(
        "2100", "Trade creditors", "liability", "Cr", control="supplier", description="AP control"
    ),
    _account("2150", "Accruals", "liability", "Cr"),
    _account("2160", "Goods received not invoiced", "liability", "Cr"),
    _account("2210", "PAYE and NIC payable", "liability", "Cr"),
    _account("2220", "Pension contributions payable", "liability", "Cr"),
    _account("2230", "Net wages payable", "liability", "Cr"),
    _account("2900", "Suspense", "liability", "Cr"),
    _account("3000", "Share capital", "equity", "Cr"),
    _account("3100", "Retained earnings", "equity", "Cr"),
    _account("4000", "Contract revenue", "income", "Cr"),
    _account("5100", "Direct materials", "cost_of_sales", "Dr"),
    _account("5200", "Subcontractor costs", "cost_of_sales", "Dr"),
    _account("6000", "Salaries", "expense", "Dr"),
    _account("6010", "Overtime", "expense", "Dr"),
    _account("6020", "Allowances", "expense", "Dr"),
    _account("6100", "Employer NIC", "expense", "Dr"),
    _account("6110", "Employer pension contributions", "expense", "Dr"),
    _account("6300", "Utilities", "expense", "Dr"),
    _account("6500", "Bank charges", "expense", "Dr"),
    _account("6700", "Insurance", "expense", "Dr"),
    _account("6800", "Depreciation", "expense", "Dr"),
    _account("7100", "Realised FX gains and losses", "finance", "either"),
    _account("7200", "Unrealised FX gains and losses", "finance", "either"),
)

# Day 4 (docs/architecture/day-04-plan.md, "Bank accounts and GL accounts"): asset, Dr.
DAY4_BANK_ACCOUNTS = (
    _account("1011", "Bank – GBP payroll account", "asset", "Dr"),
    _account("1012", "Bank – GBP deposit account", "asset", "Dr"),
    _account("1021", "Bank – EUR payroll account", "asset", "Dr"),
    _account("1022", "Bank – EUR deposit account", "asset", "Dr"),
    _account("1030", "Bank – AED operating account", "asset", "Dr"),
    _account("1031", "Bank – AED payroll account", "asset", "Dr"),
    _account("1040", "Bank – USD account", "asset", "Dr"),
)

# Day 5 (docs/architecture/day-05-plan.md, "Chart (P5)"): intercompany funding balances. They are
# not control accounts on Day 5.
DAY5_INTERCOMPANY_ACCOUNTS = (
    _account("1300", "Intercompany receivable", "asset", "Dr"),
    _account("2300", "Intercompany payable", "liability", "Cr"),
)

# Day 7 (docs/architecture/day-07-plan.md, "Fixed decisions" and "Phase B adjustments"): 2240 is the
# employee control account for expense claims. `chart_of_accounts.control_type` allows only
# 'customer' and 'supplier' (CHECK), so 2240 keeps control_type NULL; migration 0007 instead has a
# trigger that requires every 2240 journal line to carry counterparty type 'employee'.
DAY7_ACCOUNTS = (
    _account(
        "2240",
        "Employee expenses payable",
        "liability",
        "Cr",
        description="approved expense claims not yet reimbursed; every line carries an employee",
    ),
    _account("6200", "Travel and subsistence", "expense", "Dr"),
    _account("6210", "Mileage", "expense", "Dr"),
    _account("6220", "Tools, PPE and site sundries", "expense", "Dr"),
)

CHART_OF_ACCOUNTS = tuple(
    sorted(
        (
            *BAR_CHART_OF_ACCOUNTS,
            *DAY4_BANK_ACCOUNTS,
            *DAY5_INTERCOMPANY_ACCOUNTS,
            *DAY7_ACCOUNTS,
        ),
        key=lambda row: row["code"],
    )
)

# (code, name, company code, location, project type, currency code or None for multi-currency)
PROJECTS = (
    ("LCT", "London Commercial Tower", "MCUK", "London", "Commercial", "GBP"),
    ("TIU", "Thames Infrastructure Upgrade", "MCUK", "London", "Infrastructure", "GBP"),
    ("BTH", "Birmingham Transport Hub", "MCUK", "Birmingham", "Infrastructure", "GBP"),
    ("MRD", "Manchester Residential Development", "MCUK", "Manchester", "Residential", "GBP"),
    ("CBE", "Cross-Border Energy Project", "MCUK", "International", "Energy", None),
    ("FLC", "Frankfurt Logistics Centre", "MIEG", "Frankfurt", "Industrial", "EUR"),
    ("BEF", "Berlin Energy Facility", "MIEG", "Berlin", "Energy", "EUR"),
    ("MRE", "Munich Rail Expansion", "MIEG", "Munich", "Infrastructure", "EUR"),
    ("RPD", "Rotterdam Port Development", "MIEG", "Rotterdam", "Infrastructure", "EUR"),
    ("DWD", "Dubai Waterfront Development", "MPME", "Dubai", "Commercial", "AED"),
    ("ADA", "Abu Dhabi Airport Extension", "MPME", "Abu Dhabi", "Infrastructure", "AED"),
    ("RIC", "Riyadh Industrial Complex", "MPME", "Riyadh", "Industrial", "USD"),
)


def insert_chart_of_accounts(session: Session) -> None:
    session.add_all(ChartOfAccount(is_active=True, **row) for row in CHART_OF_ACCOUNTS)
    session.flush()


def insert_projects(session: Session) -> None:
    """Insert the projects; companies must already exist (looked up by code)."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    session.add_all(
        Project(
            code=code,
            name=name,
            company_id=company_ids[company_code],
            location=location,
            project_type=project_type,
            currency_code=currency_code,
            status="active",
        )
        for code, name, company_code, location, project_type, currency_code in PROJECTS
    )
    session.flush()
