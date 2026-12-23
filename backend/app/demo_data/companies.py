"""Synthetic legal entities, departments and cost centres for Nsimbe One.

All data is fictional. Cost-centre owners (budget holders) are derived, not listed.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.people import USERS
from app.models import Company, CostCentre, Department, User

# 1 October to 30 September for all entities (matches the frozen bar, CONVENTIONS.md s.2).
FISCAL_YEAR_START_MONTH = 10

COMPANIES = (
    {
        "code": "MCUK",
        "legal_name": "Marrenby Construction UK Ltd",
        "short_name": "Marrenby UK",
        "country_code": "GB",
        "country_name": "United Kingdom",
        "functional_currency_code": "GBP",
        "timezone": "Europe/London",
        "fiscal_year_start_month": FISCAL_YEAR_START_MONTH,
        "registration_number": "SYN-UK-08471236",
        "registered_address": "Marrenby House, 41 Fictional Wharf, London E14 9ZZ",
    },
    {
        "code": "MIEG",
        "legal_name": "Marrenby Infrastructure Europe GmbH",
        "short_name": "Marrenby Europe",
        "country_code": "DE",
        "country_name": "Germany",
        "functional_currency_code": "EUR",
        "timezone": "Europe/Berlin",
        "fiscal_year_start_month": FISCAL_YEAR_START_MONTH,
        "registration_number": "SYN-HRB-214587",
        "registered_address": "Marrenby Haus, 12 Fictional Allee, 60311 Frankfurt am Main",
    },
    {
        "code": "MPME",
        "legal_name": "Marrenby Projects Middle East LLC",
        "short_name": "Marrenby Middle East",
        "country_code": "AE",
        "country_name": "United Arab Emirates",
        "functional_currency_code": "AED",
        "timezone": "Asia/Dubai",
        "fiscal_year_start_month": FISCAL_YEAR_START_MONTH,
        "registration_number": "SYN-AE-CN-3318842",
        "registered_address": "Marrenby Tower, 7 Fictional Creek Road, Dubai, UAE",
    },
)

DEPARTMENTS = (
    {
        "code": "EXE",
        "name": "Executive Management",
        "parent_code": None,
        "description": (
            "Sets group strategy, approves major decisions and leads the three operating companies."
        ),
    },
    {
        "code": "FIN",
        "name": "Finance",
        "parent_code": "EXE",
        "description": (
            "Runs financial reporting, planning, budgeting and the finance "
            "function for each entity."
        ),
    },
    {
        "code": "FCT",
        "name": "Financial Control",
        "parent_code": "FIN",
        "description": (
            "Maintains the general ledger, month-end close, reconciliations and financial controls."
        ),
    },
    {
        "code": "AP",
        "name": "Accounts Payable",
        "parent_code": "FCT",
        "description": "Processes supplier invoices, payment runs and supplier master data.",
    },
    {
        "code": "AR",
        "name": "Accounts Receivable",
        "parent_code": "FCT",
        "description": "Issues customer invoices, records receipts and manages credit control.",
    },
    {
        "code": "TRS",
        "name": "Treasury",
        "parent_code": "FIN",
        "description": (
            "Manages group cash, bank relationships, liquidity forecasting and currency exposure."
        ),
    },
    {
        "code": "PRC",
        "name": "Procurement",
        "parent_code": "COM",
        "description": (
            "Sources subcontractors, materials and plant through tenders and purchase orders."
        ),
    },
    {
        "code": "COM",
        "name": "Commercial",
        "parent_code": "EXE",
        "description": (
            "Prepares bids and tenders and manages client contract terms and commercial risk."
        ),
    },
    {
        "code": "PM",
        "name": "Project Management",
        "parent_code": "OPS",
        "description": (
            "Plans and controls construction projects against programme, cost and quality targets."
        ),
    },
    {
        "code": "ENG",
        "name": "Engineering",
        "parent_code": "OPS",
        "description": (
            "Provides design, structural, civil and services engineering support to live projects."
        ),
    },
    {
        "code": "OPS",
        "name": "Operations",
        "parent_code": "EXE",
        "description": (
            "Delivers construction works on site, including labour, plant and site management."
        ),
    },
    {
        "code": "HR",
        "name": "Human Resources",
        "parent_code": "EXE",
        "description": (
            "Recruits, pays and supports staff, and maintains employment policies and records."
        ),
    },
    {
        "code": "LEG",
        "name": "Legal",
        "parent_code": "EXE",
        "description": (
            "Advises on contracts, disputes, company law, compliance and governance matters."
        ),
    },
    {
        "code": "IT",
        "name": "Information Technology",
        "parent_code": "EXE",
        "description": "Runs group systems, user access, networks and technology services.",
    },
    {
        "code": "HSE",
        "name": "Health and Safety",
        "parent_code": "OPS",
        "description": (
            "Sets and audits health, safety and environmental standards on all construction sites."
        ),
    },
)

COST_CENTRES = (
    # Owners are derived by derive_cost_centre_owners(), never listed here.
    # MCUK: one per department, plus two x200 extras
    {
        "code": "MCUK-EXE-100",
        "name": "Executive Management - UK",
        "company_code": "MCUK",
        "department_code": "EXE",
    },
    {
        "code": "MCUK-FIN-100",
        "name": "Finance - UK",
        "company_code": "MCUK",
        "department_code": "FIN",
    },
    {
        "code": "MCUK-FCT-100",
        "name": "Financial Control - UK",
        "company_code": "MCUK",
        "department_code": "FCT",
    },
    {
        "code": "MCUK-AP-100",
        "name": "Accounts Payable - UK",
        "company_code": "MCUK",
        "department_code": "AP",
    },
    {
        "code": "MCUK-AR-100",
        "name": "Accounts Receivable - UK",
        "company_code": "MCUK",
        "department_code": "AR",
    },
    {
        "code": "MCUK-TRS-100",
        "name": "Treasury - UK",
        "company_code": "MCUK",
        "department_code": "TRS",
    },
    {
        "code": "MCUK-PRC-100",
        "name": "Procurement - UK",
        "company_code": "MCUK",
        "department_code": "PRC",
    },
    {
        "code": "MCUK-COM-100",
        "name": "Commercial - UK",
        "company_code": "MCUK",
        "department_code": "COM",
    },
    {
        "code": "MCUK-PM-100",
        "name": "Project Management - UK",
        "company_code": "MCUK",
        "department_code": "PM",
    },
    {
        "code": "MCUK-PM-200",
        "name": "Project Management - Major Projects",
        "company_code": "MCUK",
        "department_code": "PM",
    },
    {
        "code": "MCUK-ENG-100",
        "name": "Engineering - UK",
        "company_code": "MCUK",
        "department_code": "ENG",
    },
    {
        "code": "MCUK-OPS-100",
        "name": "Operations - UK",
        "company_code": "MCUK",
        "department_code": "OPS",
    },
    {
        "code": "MCUK-OPS-200",
        "name": "Operations - Northern Region",
        "company_code": "MCUK",
        "department_code": "OPS",
    },
    {
        "code": "MCUK-HR-100",
        "name": "Human Resources - UK",
        "company_code": "MCUK",
        "department_code": "HR",
    },
    {
        "code": "MCUK-LEG-100",
        "name": "Legal - UK",
        "company_code": "MCUK",
        "department_code": "LEG",
    },
    {
        "code": "MCUK-IT-100",
        "name": "Information Technology - UK",
        "company_code": "MCUK",
        "department_code": "IT",
    },
    {
        "code": "MCUK-HSE-100",
        "name": "Health and Safety - UK",
        "company_code": "MCUK",
        "department_code": "HSE",
    },
    # MIEG: 12 (Treasury, Legal and IT served from the UK)
    {
        "code": "MIEG-EXE-100",
        "name": "Executive Management - Germany",
        "company_code": "MIEG",
        "department_code": "EXE",
    },
    {
        "code": "MIEG-FIN-100",
        "name": "Finance - Germany",
        "company_code": "MIEG",
        "department_code": "FIN",
    },
    {
        "code": "MIEG-FCT-100",
        "name": "Financial Control - Germany",
        "company_code": "MIEG",
        "department_code": "FCT",
    },
    {
        "code": "MIEG-AP-100",
        "name": "Accounts Payable - Germany",
        "company_code": "MIEG",
        "department_code": "AP",
    },
    {
        "code": "MIEG-AR-100",
        "name": "Accounts Receivable - Germany",
        "company_code": "MIEG",
        "department_code": "AR",
    },
    {
        "code": "MIEG-PRC-100",
        "name": "Procurement - Germany",
        "company_code": "MIEG",
        "department_code": "PRC",
    },
    {
        "code": "MIEG-COM-100",
        "name": "Commercial - Germany",
        "company_code": "MIEG",
        "department_code": "COM",
    },
    {
        "code": "MIEG-PM-100",
        "name": "Project Management - Germany",
        "company_code": "MIEG",
        "department_code": "PM",
    },
    {
        "code": "MIEG-ENG-100",
        "name": "Engineering - Germany",
        "company_code": "MIEG",
        "department_code": "ENG",
    },
    {
        "code": "MIEG-OPS-100",
        "name": "Operations - Germany",
        "company_code": "MIEG",
        "department_code": "OPS",
    },
    {
        "code": "MIEG-HR-100",
        "name": "Human Resources - Germany",
        "company_code": "MIEG",
        "department_code": "HR",
    },
    {
        "code": "MIEG-HSE-100",
        "name": "Health and Safety - Germany",
        "company_code": "MIEG",
        "department_code": "HSE",
    },
    # MPME: 10 (Financial Control, Treasury, HR, Legal and IT served from the UK)
    {
        "code": "MPME-EXE-100",
        "name": "Executive Management - UAE",
        "company_code": "MPME",
        "department_code": "EXE",
    },
    {
        "code": "MPME-FIN-100",
        "name": "Finance - UAE",
        "company_code": "MPME",
        "department_code": "FIN",
    },
    {
        "code": "MPME-AP-100",
        "name": "Accounts Payable - UAE",
        "company_code": "MPME",
        "department_code": "AP",
    },
    {
        "code": "MPME-AR-100",
        "name": "Accounts Receivable - UAE",
        "company_code": "MPME",
        "department_code": "AR",
    },
    {
        "code": "MPME-PRC-100",
        "name": "Procurement - UAE",
        "company_code": "MPME",
        "department_code": "PRC",
    },
    {
        "code": "MPME-COM-100",
        "name": "Commercial - UAE",
        "company_code": "MPME",
        "department_code": "COM",
    },
    {
        "code": "MPME-PM-100",
        "name": "Project Management - UAE",
        "company_code": "MPME",
        "department_code": "PM",
    },
    {
        "code": "MPME-ENG-100",
        "name": "Engineering - UAE",
        "company_code": "MPME",
        "department_code": "ENG",
    },
    {
        "code": "MPME-OPS-100",
        "name": "Operations - UAE",
        "company_code": "MPME",
        "department_code": "OPS",
    },
    {
        "code": "MPME-HSE-100",
        "name": "Health and Safety - UAE",
        "company_code": "MPME",
        "department_code": "HSE",
    },
)


# Roles that can never be a budget holder: auditors must stay independent of the budgets they
# review, and employee-level staff (graduates, coordinators) do not hold budgets.
OWNER_EXCLUDED_ROLES = frozenset({"AUDITOR", "EMPLOYEE"})

# Seniority order for choosing a budget holder; roles not listed rank after these, in USERS order.
OWNER_SENIORITY = ("FD", "FC", "FM", "PROJECT_MANAGER")

# Departments whose cost centre falls back to the entity's Finance Director when nobody in the
# same company and department qualifies.
OWNER_FALLBACK_DEPARTMENTS = frozenset({"FIN", "FCT", "AP", "AR", "TRS", "EXE"})


def _seniority_rank(user: dict) -> int:
    role_code = user["role_code"]
    if role_code in OWNER_SENIORITY:
        return OWNER_SENIORITY.index(role_code)
    return len(OWNER_SENIORITY)


def derive_cost_centre_owners() -> dict[str, str | None]:
    """Map each cost-centre code to its owner's username (or None).

    Candidates are users of the same home company and department whose role is not excluded,
    ranked by seniority. When a department has several cost centres in one company, the n-th
    cost centre takes the n-th ranked candidate (wrapping). With no candidate, the entity's
    Finance Director owns finance, control, payables, receivables, treasury and executive cost
    centres; every other department is left without an owner.
    """
    finance_directors = {
        user["home_company_code"]: user["username"] for user in USERS if user["role_code"] == "FD"
    }
    owners: dict[str, str | None] = {}
    seen: dict[tuple[str, str], int] = {}
    for cost_centre in COST_CENTRES:
        company_code = cost_centre["company_code"]
        department_code = cost_centre["department_code"]
        candidates = sorted(
            (
                user
                for user in USERS
                if user["home_company_code"] == company_code
                and user["department_code"] == department_code
                and user["role_code"] not in OWNER_EXCLUDED_ROLES
            ),
            key=_seniority_rank,
        )
        position = seen.get((company_code, department_code), 0)
        seen[(company_code, department_code)] = position + 1
        if candidates:
            owners[cost_centre["code"]] = candidates[position % len(candidates)]["username"]
        elif department_code in OWNER_FALLBACK_DEPARTMENTS:
            owners[cost_centre["code"]] = finance_directors.get(company_code)
        else:
            owners[cost_centre["code"]] = None
    return owners


def insert_companies(session: Session) -> None:
    session.add_all(
        Company(
            code=row["code"],
            legal_name=row["legal_name"],
            short_name=row["short_name"],
            country_code=row["country_code"],
            functional_currency_code=row["functional_currency_code"],
            registration_number=row["registration_number"],
            registered_address=row["registered_address"],
            timezone=row["timezone"],
            fiscal_year_start_month=row["fiscal_year_start_month"],
            is_active=True,
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        for row in COMPANIES
    )
    session.flush()


def insert_departments(session: Session) -> None:
    session.add_all(
        Department(code=row["code"], name=row["name"], description=row["description"])
        for row in DEPARTMENTS
    )
    session.flush()
    department_ids = dict(session.execute(select(Department.code, Department.id)).all())
    for row in DEPARTMENTS:
        if row["parent_code"] is not None:
            department = session.get(Department, department_ids[row["code"]])
            department.parent_department_id = department_ids[row["parent_code"]]
    session.flush()


def insert_cost_centres(session: Session) -> None:
    """Insert cost centres; users must already exist because owners are users."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    department_ids = dict(session.execute(select(Department.code, Department.id)).all())
    user_ids = dict(session.execute(select(User.username, User.id)).all())
    owners = derive_cost_centre_owners()
    session.add_all(
        CostCentre(
            code=row["code"],
            name=row["name"],
            company_id=company_ids[row["company_code"]],
            department_id=department_ids[row["department_code"]],
            owner_user_id=user_ids[owners[row["code"]]] if owners[row["code"]] else None,
            is_active=True,
        )
        for row in COST_CENTRES
    )
    session.flush()
