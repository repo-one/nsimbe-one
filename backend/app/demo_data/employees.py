"""Day 7 employee master data: 250 employees (docs/architecture/day-07-plan.md, D2 and Q2), their
salary history and the memo cost allocation shares (D3).

* The 3 scenario-G employees (EMP-UK-0012, EMP-UK-0047, EMP-UK-0103) come exactly from
  `docs/financial-rules/bar/scenario-G.yaml` `inputs.employees` (number, role, cost centre =
  department name, annual salary); a test asserts the seeded rows equal the YAML. They are the only
  employees in pay group `UK-MONTHLY-DEMO`, the processed October MCUK payroll. Their names, start
  dates and the manager are demo values (not bar figures).
* 247 more are generated deterministically (no random numbers, no clock): 147 MCUK, 62 MIEG and 38
  MPME, spread over the cost centres of their company. 34 of them are the people behind the demo
  users (every user except the two auditors and the system administrator): they carry the user's
  name, job title and department, and `user_id` (a linked user, for self-service claims).
* The other MCUK employees are pay group `UK-MONTHLY`, MIEG `DE-MONTHLY` and MPME `AE-MONTHLY`:
  NOT PROCESSED in the demo (no payroll run exists for them; payroll is built for MCUK only and
  only `UK-MONTHLY-DEMO` is run). `PAY_GROUPS` carries that label for the screens and the docs.
* Every employee has one allocation of 100.00 % to a cost centre (D3: a management allocation, not
  posted): the scenario-G fixture (0012 Operations and project LCT, 0047 Commercial, 0103 Finance)
  or their own cost centre.

Salaries are the company's functional currency, whole major units rounded to 500, demonstration
values. Nobody here is a real person.
"""

from datetime import date

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.demo_data.companies import COST_CENTRES, DEPARTMENTS
from app.demo_data.people import USERS
from app.models import (
    Company,
    CostCentre,
    Employee,
    EmployeeCostAllocation,
    EmployeeSalary,
    Project,
    User,
)

COUNTRY_CODES = {"MCUK": "UK", "MIEG": "DE", "MPME": "AE"}
DEMO_PAY_GROUP = "UK-MONTHLY-DEMO"

# pay group -> (company code, label, processed in the demo)
PAY_GROUPS = {
    DEMO_PAY_GROUP: ("MCUK", "UK monthly - demonstration run (scenario G)", True),
    "UK-MONTHLY": ("MCUK", "UK monthly - not processed in the demo", False),
    "DE-MONTHLY": ("MIEG", "Germany monthly - not processed in the demo", False),
    "AE-MONTHLY": ("MPME", "UAE monthly - not processed in the demo", False),
}
_COMPANY_PAY_GROUP = {"MCUK": "UK-MONTHLY", "MIEG": "DE-MONTHLY", "MPME": "AE-MONTHLY"}

# Roles that have no linked employee: the auditors are read-only and the administrator holds no
# workforce permission.
NO_EMPLOYEE_ROLES = frozenset({"AUDITOR", "SYS_ADMIN"})

# Salary of a linked user's employee by role (GBP major units; scaled for the company currency).
_ROLE_SALARY = {
    "GROUP_FD": 150000,
    "FD": 115000,
    "FC": 88000,
    "FM": 70000,
    "PROJECT_MANAGER": 74000,
    "PROJECT_ACCOUNTANT": 52000,
    "HR_PAYROLL": 40000,
    "AP_OFFICER": 29000,
    "AR_OFFICER": 30000,
    "TREASURY_ANALYST": 52000,
    "EMPLOYEE": 36000,
}
CURRENCY_PERCENT = {"MCUK": 100, "MIEG": 105, "MPME": 420}  # GBP, EUR, AED against a GBP base
_USER_START = {"callum.reid": date(2025, 9, 1)}  # a graduate joined in the 2025 intake

# scenario-G.yaml inputs.employees (id, role, cost centre, annual salary); names, start dates and
# the cost centre code are demo values.
G_EMPLOYEES = (
    {
        "number": "EMP-UK-0012",
        "first_name": "Darren",
        "last_name": "Pickford",
        "job_title": "Site Manager, LCT",
        "department": "Operations",
        "cost_centre": "MCUK-OPS-100",
        "annual_salary_minor": 5400000,
        "start_date": date(2018, 3, 5),
        "allocation_project": "LCT",
    },
    {
        "number": "EMP-UK-0047",
        "first_name": "Priyanka",
        "last_name": "Desai",
        "job_title": "Quantity Surveyor",
        "department": "Commercial",
        "cost_centre": "MCUK-COM-100",
        "annual_salary_minor": 4200000,
        "start_date": date(2020, 9, 14),
        "allocation_project": None,
    },
    {
        "number": "EMP-UK-0103",
        "first_name": "Joshua",
        "last_name": "Whitaker",
        "job_title": "Finance Assistant",
        "department": "Finance",
        "cost_centre": "MCUK-FIN-100",
        "annual_salary_minor": 2850000,
        "start_date": date(2023, 1, 16),
        "allocation_project": None,
    },
)

# Generated (non-user) headcount per cost centre, the cost centre manager included.
GENERATED_HEADCOUNT = {
    "MCUK-EXE-100": 3,
    "MCUK-FIN-100": 8,
    "MCUK-FCT-100": 7,
    "MCUK-AP-100": 6,
    "MCUK-AR-100": 5,
    "MCUK-TRS-100": 3,
    "MCUK-PRC-100": 6,
    "MCUK-COM-100": 9,
    "MCUK-PM-100": 8,
    "MCUK-PM-200": 6,
    "MCUK-ENG-100": 18,
    "MCUK-OPS-100": 19,
    "MCUK-OPS-200": 14,
    "MCUK-HR-100": 5,
    "MCUK-LEG-100": 3,
    "MCUK-IT-100": 6,
    "MCUK-HSE-100": 6,
    "MIEG-EXE-100": 2,
    "MIEG-FIN-100": 4,
    "MIEG-FCT-100": 4,
    "MIEG-AP-100": 3,
    "MIEG-AR-100": 3,
    "MIEG-PRC-100": 3,
    "MIEG-COM-100": 4,
    "MIEG-PM-100": 5,
    "MIEG-ENG-100": 8,
    "MIEG-OPS-100": 10,
    "MIEG-HR-100": 3,
    "MIEG-HSE-100": 3,
    "MPME-EXE-100": 2,
    "MPME-FIN-100": 3,
    "MPME-AP-100": 2,
    "MPME-AR-100": 2,
    "MPME-PRC-100": 2,
    "MPME-COM-100": 3,
    "MPME-PM-100": 3,
    "MPME-ENG-100": 5,
    "MPME-OPS-100": 6,
    "MPME-HSE-100": 1,
}

# department code -> (job titles, salary low, salary high) in GBP major units.
_PROFILES = {
    "EXE": (("Executive Assistant", "Strategy Analyst", "Company Secretary"), 38000, 70000),
    "FIN": (
        ("Management Accountant", "Financial Analyst", "Finance Business Partner"),
        38000,
        62000,
    ),
    "FCT": (("Financial Accountant", "Ledger Accountant", "Senior Accountant"), 36000, 58000),
    "AP": (("Accounts Payable Clerk", "Payments Analyst"), 26000, 36000),
    "AR": (("Credit Controller", "Accounts Receivable Clerk"), 26000, 37000),
    "TRS": (("Treasury Analyst", "Cash Management Analyst"), 40000, 60000),
    "PRC": (("Buyer", "Procurement Coordinator", "Category Manager"), 32000, 55000),
    "COM": (
        ("Quantity Surveyor", "Commercial Analyst", "Estimator", "Contracts Administrator"),
        36000,
        70000,
    ),
    "PM": (
        ("Project Manager", "Assistant Project Manager", "Planner", "Project Coordinator"),
        42000,
        80000,
    ),
    "ENG": (
        (
            "Civil Engineer",
            "Structural Engineer",
            "Services Engineer",
            "Design Coordinator",
            "Graduate Engineer",
        ),
        32000,
        68000,
    ),
    "OPS": (
        ("Site Supervisor", "Site Engineer", "Foreman", "Plant Operator", "Site Administrator"),
        28000,
        52000,
    ),
    "HR": (("HR Advisor", "Recruitment Coordinator", "Payroll Administrator"), 30000, 48000),
    "LEG": (("Contracts Lawyer", "Legal Counsel", "Paralegal"), 42000, 85000),
    "IT": (("Systems Analyst", "Support Technician", "Developer"), 34000, 62000),
    "HSE": (
        ("Health and Safety Advisor", "Environmental Advisor", "Safety Inspector"),
        36000,
        56000,
    ),
}

_FIRST_NAMES = {
    "MCUK": (
        "Adam",
        "Beth",
        "Callan",
        "Dina",
        "Edward",
        "Freya",
        "Gareth",
        "Holly",
        "Ian",
        "Jodie",
        "Kieran",
        "Laura",
        "Martin",
        "Nadia",
        "Owen",
        "Paige",
        "Quentin",
        "Rhian",
        "Stuart",
        "Tara",
        "Umar",
        "Vicky",
        "Warren",
        "Xanthe",
        "Yusuf",
        "Zoe",
        "Alfie",
        "Bronwen",
        "Colin",
        "Daisy",
    ),
    "MIEG": (
        "Anja",
        "Bastian",
        "Clara",
        "Dieter",
        "Elke",
        "Felix",
        "Greta",
        "Hannes",
        "Ingrid",
        "Jonas",
        "Katja",
        "Lukas",
        "Monika",
        "Niklas",
        "Olga",
        "Paul",
        "Renate",
        "Sven",
        "Tanja",
        "Udo",
        "Vera",
        "Walter",
        "Yvonne",
        "Axel",
        "Birgit",
        "Christoph",
        "Dagmar",
        "Emil",
        "Frieda",
        "Georg",
    ),
    "MPME": (
        "Aisha",
        "Bilal",
        "Dalia",
        "Eman",
        "Faisal",
        "Ghada",
        "Hamad",
        "Iman",
        "Jamal",
        "Khalid",
        "Layla",
        "Mansour",
        "Noura",
        "Osama",
        "Rania",
        "Saeed",
        "Tariq",
        "Usra",
        "Waleed",
        "Yara",
        "Zayed",
        "Amira",
        "Basil",
        "Dana",
        "Ehab",
        "Fatin",
        "Hessa",
        "Ismail",
        "Jawad",
        "Kareem",
    ),
}
_LAST_NAMES = {
    "MCUK": (
        "Abbott",
        "Barnes",
        "Chadwick",
        "Dunmore",
        "Ellison",
        "Fairweather",
        "Garrity",
        "Hargreaves",
        "Ingham",
        "Jessop",
        "Kirkby",
        "Lockwood",
        "Marlow",
        "Naylor",
        "Ormerod",
        "Pemberton",
        "Quayle",
        "Radcliffe",
        "Southgate",
        "Thackeray",
        "Underhill",
        "Vaughan",
        "Wetherby",
        "Yardley",
        "Ashcroft",
        "Bellamy",
        "Crosby",
        "Denholm",
        "Eastwood",
        "Fenwick-Lowe",
    ),
    "MIEG": (
        "Albrecht",
        "Brandt",
        "Czerny",
        "Dietrich",
        "Eberhardt",
        "Falk",
        "Gruber",
        "Hartmann",
        "Imhof",
        "Jansen",
        "Kessler",
        "Lindner",
        "Maurer",
        "Neubauer",
        "Ostermann",
        "Pfeiffer",
        "Quast",
        "Reinhardt",
        "Sommer",
        "Thiele",
        "Ulrich",
        "Voss",
        "Weber",
        "Zimmer",
        "Ackermann",
        "Baumann",
        "Engel",
        "Fuchs",
        "Graf",
        "Hahn",
    ),
    "MPME": (
        "Al Amiri",
        "Al Blooshi",
        "Al Dhaheri",
        "Al Falasi",
        "Al Hammadi",
        "Al Jaberi",
        "Al Kaabi",
        "Al Mansoori",
        "Al Nuaimi",
        "Al Qubaisi",
        "Al Remeithi",
        "Al Shamsi",
        "Al Suwaidi",
        "Al Tamimi",
        "Al Zahili",
        "Haddad",
        "Iqbal",
        "Joseph",
        "Khan",
        "Lobo",
        "Mathew",
        "Nasser",
        "Pillai",
        "Qureshi",
        "Rahman",
        "Sharma",
        "Thomas",
        "Varghese",
        "Yadav",
        "Zachariah",
    ),
}


def round_500(value: int) -> int:
    return (value + 250) // 500 * 500


def _scaled(company_code: str, gbp_major: int) -> int:
    return round_500(gbp_major * CURRENCY_PERCENT[company_code] // 100)


def _department_names() -> dict[str, str]:
    return {row["code"]: row["name"] for row in DEPARTMENTS}


def _cost_centres() -> dict[str, dict]:
    return {row["code"]: row for row in COST_CENTRES}


def _split_name(full_name: str) -> tuple[str, str]:
    first, _, last = full_name.partition(" ")
    return first, last


def _linked_users() -> list[dict]:
    return [user for user in USERS if user["role_code"] not in NO_EMPLOYEE_ROLES]


def _user_cost_centre(user: dict, cost_centres: dict[str, dict]) -> str:
    company, department = user["home_company_code"], user["department_code"]
    for row in COST_CENTRES:
        if row["company_code"] == company and row["department_code"] == department:
            return row["code"]
    return f"{company}-FIN-100"  # the company has no cost centre for the user's department


def _salary_history(
    company_code: str, start_date: date, current_major: int
) -> list[tuple[date, int]]:
    """(effective from, annual salary minor): a 2026 review when the employee started before
    April 2025 (so there is a history), otherwise one row from the start date."""
    current = _scaled(company_code, current_major)
    if start_date < date(2025, 4, 1):
        earlier = _scaled(company_code, current_major * 94 // 100)
        if earlier != current:
            return [(start_date, earlier * 100), (date(2026, 4, 1), current * 100)]
    return [(start_date, current * 100)]


def employee_rows() -> list[dict]:
    """Every employee in insert order (the 3 scenario-G employees first), as plain dicts."""
    cost_centres = _cost_centres()
    departments = _department_names()
    rows: list[dict] = []
    used_names: set[tuple[str, str]] = {_split_name(user["full_name"]) for user in USERS} | {
        (g["first_name"], g["last_name"]) for g in G_EMPLOYEES
    }
    taken_numbers = {g["number"] for g in G_EMPLOYEES}

    for g in G_EMPLOYEES:
        company = "MCUK"
        rows.append(
            {
                "number": g["number"],
                "company": company,
                "first_name": g["first_name"],
                "last_name": g["last_name"],
                "job_title": g["job_title"],
                "cost_centre": g["cost_centre"],
                "employment_type": "permanent",
                "pay_group": DEMO_PAY_GROUP,
                "start_date": g["start_date"],
                "leave_date": None,
                "status": "active",
                "manager": None,  # filled below: the cost centre manager
                "username": None,
                "salaries": [(g["start_date"], g["annual_salary_minor"])],
                "allocations": [(g["cost_centre"], g["allocation_project"], "100.00")],
                "kind": "scenario_g",
            }
        )

    users_by_cc: dict[str, list[dict]] = {}
    for user in _linked_users():
        users_by_cc.setdefault(_user_cost_centre(user, cost_centres), []).append(user)

    for company in ("MCUK", "MIEG", "MPME"):
        country = COUNTRY_CODES[company]
        counter = 0  # employee number counter (generated numbers skip the scenario-G ones)
        drawn = 0  # name draw counter
        manager_number: dict[str, str] = {}
        company_rows: list[dict] = []

        def next_number(company: str = company, country: str = country) -> str:
            nonlocal counter
            while True:
                counter += 1
                number = f"EMP-{country}-{counter:04d}"
                if number not in taken_numbers:
                    taken_numbers.add(number)
                    return number

        def next_name(company: str = company) -> tuple[str, str]:
            nonlocal drawn
            firsts, lasts = _FIRST_NAMES[company], _LAST_NAMES[company]
            while True:
                drawn += 1
                size = len(firsts)  # every (first, last) pair is reached once in n * n draws
                block = drawn // size
                name = (
                    firsts[drawn % size],
                    lasts[(drawn * 11 + block * 7 + 5) % len(lasts)],
                )
                if name not in used_names:
                    used_names.add(name)
                    return name

        for cc in (row for row in COST_CENTRES if row["company_code"] == company):
            code, dept = cc["code"], cc["department_code"]
            titles, low, high = _PROFILES[dept]
            is_exe = dept == "EXE"
            # the cost centre manager (the company's managing director for the EXE cost centre)
            first, last = next_name()
            number = next_number()
            manager_number[code] = number
            start = date(2012, 1, 2).toordinal() + (len(rows) * 53 + len(company_rows) * 17) % 3200
            company_rows.append(
                {
                    "number": number,
                    "company": company,
                    "first_name": first,
                    "last_name": last,
                    "job_title": "Managing Director" if is_exe else f"{departments[dept]} Manager",
                    "cost_centre": code,
                    "employment_type": "permanent",
                    "pay_group": _COMPANY_PAY_GROUP[company],
                    "start_date": date.fromordinal(start),
                    "leave_date": None,
                    "status": "active",
                    "manager": None,
                    "username": None,
                    "salaries": None,
                    "salary_major": high * 12 // 10,
                    "allocations": [(code, None, "100.00")],
                    "kind": "manager",
                    "is_head": is_exe,
                }
            )
            # the people behind the demo users of this cost centre
            for user in users_by_cc.get(code, []):
                first, last = _split_name(user["full_name"])
                company_rows.append(
                    {
                        "number": next_number(),
                        "company": company,
                        "first_name": first,
                        "last_name": last,
                        "job_title": user["job_title"],
                        "cost_centre": code,
                        "employment_type": "permanent",
                        "pay_group": _COMPANY_PAY_GROUP[company],
                        "start_date": _USER_START.get(
                            user["username"],
                            date.fromordinal(
                                date(2014, 1, 6).toordinal() + (len(company_rows) * 211) % 3300
                            ),
                        ),
                        "leave_date": None,
                        "status": "active",
                        "manager": None,
                        "username": user["username"],
                        "salaries": None,
                        "salary_major": _ROLE_SALARY[user["role_code"]],
                        "allocations": [(code, None, "100.00")],
                        "kind": "user",
                    }
                )
            # generated staff
            for index in range(1, GENERATED_HEADCOUNT[code]):
                first, last = next_name()
                position = len(company_rows)
                new_joiner = position % 10 == 7
                start = (
                    date(2026, 1, 5).toordinal() + (position * 13) % 150
                    if new_joiner
                    else date(2012, 1, 2).toordinal() + (position * 53) % 4400
                )
                start_date = date.fromordinal(start)
                leaver = not new_joiner and position % 47 == 23
                company_rows.append(
                    {
                        "number": next_number(),
                        "company": company,
                        "first_name": first,
                        "last_name": last,
                        "job_title": titles[(position * 5 + index) % len(titles)],
                        "cost_centre": code,
                        "employment_type": "fixed_term" if position % 9 == 4 else "permanent",
                        "pay_group": _COMPANY_PAY_GROUP[company],
                        "start_date": start_date,
                        "leave_date": date(2026, 3, 31) if leaver else None,
                        "status": "leaver" if leaver else "active",
                        "manager": None,
                        "username": None,
                        "salaries": None,
                        "salary_major": low + (position * 7919) % (high - low + 1),
                        "allocations": [(code, None, "100.00")],
                        "kind": "staff",
                    }
                )
        head = next(row["number"] for row in company_rows if row.get("is_head"))
        by_number = {row["number"]: row for row in company_rows}
        for row in company_rows:
            if row.get("is_head"):
                row["manager"] = None
            elif row["kind"] == "manager":
                row["manager"] = head
            else:
                row["manager"] = manager_number[row["cost_centre"]]
            if row["salaries"] is None:
                row["salaries"] = _salary_history(company, row["start_date"], row["salary_major"])
        if company == "MCUK":
            for row in rows:  # the scenario-G employees report to their cost centre manager
                row["manager"] = manager_number[row["cost_centre"]]
            # callum.reid's line manager is michael.brennan's employee (expenses demo, plan)
            manager = next(r for r in company_rows if r["username"] == "michael.brennan")
            callum = next(r for r in company_rows if r["username"] == "callum.reid")
            callum["manager"] = manager["number"]
            assert by_number[callum["manager"]]["username"] == "michael.brennan"
        rows.extend(company_rows)
    return rows


def insert_employees(session: Session) -> None:
    """Insert the 250 employees, their salary history and allocation shares; companies, cost
    centres, users and projects must already exist."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    centres = {
        code: (cc_id, company_id, department_id)
        for code, cc_id, company_id, department_id in session.execute(
            select(CostCentre.code, CostCentre.id, CostCentre.company_id, CostCentre.department_id)
        )
    }
    user_ids = dict(session.execute(select(User.username, User.id)).all())
    project_ids = dict(session.execute(select(Project.code, Project.id)).all())
    rows = employee_rows()

    employees: dict[str, Employee] = {}
    for row in rows:
        cost_centre_id, _company_id, department_id = centres[row["cost_centre"]]
        employee = Employee(
            company_id=company_ids[row["company"]],
            employee_number=row["number"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            job_title=row["job_title"],
            department_id=department_id,
            cost_centre_id=cost_centre_id,
            employment_type=row["employment_type"],
            pay_group=row["pay_group"],
            start_date=row["start_date"],
            leave_date=row["leave_date"],
            status=row["status"],
            user_id=user_ids[row["username"]] if row["username"] else None,
            created_at=SEED_TIMESTAMP,
            updated_at=SEED_TIMESTAMP,
        )
        session.add(employee)
        employees[row["number"]] = employee
    session.flush()

    for row in rows:
        if row["manager"]:
            # a Core update naming updated_at: the column's onupdate would otherwise stamp the clock
            session.execute(
                update(Employee)
                .where(Employee.id == employees[row["number"]].id)
                .values(
                    line_manager_employee_id=employees[row["manager"]].id,
                    updated_at=SEED_TIMESTAMP,
                )
            )
    session.flush()

    for row in rows:
        employee = employees[row["number"]]
        for effective_from, annual_minor in row["salaries"]:
            session.add(
                EmployeeSalary(
                    employee_id=employee.id,
                    annual_salary_minor=annual_minor,
                    effective_from=effective_from,
                    created_at=SEED_TIMESTAMP,
                )
            )
        for cost_centre_code, project_code, share in row["allocations"]:
            session.add(
                EmployeeCostAllocation(
                    employee_id=employee.id,
                    cost_centre_id=centres[cost_centre_code][0],
                    project_id=project_ids[project_code] if project_code else None,
                    share=share,
                    effective_from=row["start_date"],
                )
            )
    session.flush()
