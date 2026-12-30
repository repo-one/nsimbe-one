"""Minimal fixture data for the API tests, built through the models (independent of the seed)."""

import shutil
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database.session import SessionLocal, create_db_engine, get_db
from app.demo_data import access, companies, currencies, gl_access, gl_reference
from app.demo_data import periods as period_data
from app.demo_data.access_controls import seed_approval_matrix
from app.demo_data.seed import ALEMBIC_INI
from app.main import create_app
from app.models import (
    Company,
    CostCentre,
    Currency,
    Department,
    FinancialPeriod,
    Permission,
    Role,
    RolePermission,
    SystemSetting,
    User,
    UserRole,
)
from app.permissions.access import today

PASSWORD = "Test-Password-123"
LOGIN_URL = "/api/v1/auth/login"
DEMO_DATE = date(2026, 11, 16)

_PASSWORD_HASH = hash_password(PASSWORD)

_READ_ALL = ["companies.read", "org.read", "periods.read", "currencies.read"]
_ADMIN_READ = ["users.read", "roles.read"]
_ADMIN_ROLES = {"SYS_ADMIN", "GROUP_FD", "FD", "FC", "AUDITOR"}
_GROUP_SCOPE_ROLES = {"GROUP_FD", "AUDITOR", "TREASURY_ANALYST", "SYS_ADMIN"}
_ROLES = {
    "GROUP_FD": "Group Finance Director",
    "FD": "Finance Director",
    "FC": "Financial Controller",
    "FM": "Finance Manager",
    "AP_OFFICER": "AP Officer",
    "AR_OFFICER": "AR Officer",
    "TREASURY_ANALYST": "Treasury Analyst",
    "PROJECT_ACCOUNTANT": "Project Accountant",
    "HR_PAYROLL": "HR/Payroll Officer",
    "AUDITOR": "Auditor",
    "PROJECT_MANAGER": "Project Manager",
    "EMPLOYEE": "Employee",
    "SYS_ADMIN": "System Administrator",
    "NO_ACCESS": "Test role holding no permissions",
}
_COMPANIES = [
    ("MCUK", "Marrenby Construction UK Ltd", "Marrenby UK", "GB", "GBP", "Europe/London"),
    (
        "MIEG",
        "Marrenby Infrastructure Europe GmbH",
        "Marrenby Europe",
        "DE",
        "EUR",
        "Europe/Berlin",
    ),
    (
        "MPME",
        "Marrenby Projects Middle East LLC",
        "Marrenby Middle East",
        "AE",
        "AED",
        "Asia/Dubai",
    ),
]
_MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
]  # fmt: skip


@dataclass
class World:
    """Ids of the rows created by populate()."""

    companies: dict[str, int] = field(default_factory=dict)
    departments: dict[str, int] = field(default_factory=dict)
    cost_centres: dict[str, int] = field(default_factory=dict)
    users: dict[str, int] = field(default_factory=dict)


def _add_user(db: Session, world: World, username: str, home: str, dept: str, **extra) -> User:
    user = User(
        username=username,
        email=f"{username}@marrenby-construction.example",
        full_name=username.replace(".", " ").title(),
        job_title="Tester",
        home_company_id=world.companies[home],
        department_id=world.departments[dept],
        password_hash=_PASSWORD_HASH,
        **extra,
    )
    db.add(user)
    db.flush()
    world.users[username] = user.id
    return user


def populate(db: Session) -> World:
    """Three companies, four currencies, roles/permissions per the plan, users, periods."""
    world = World()
    db.add_all(
        Currency(code=code, name=code, symbol=code, minor_units=2)
        for code in ("GBP", "EUR", "USD", "AED")
    )
    db.flush()  # the models declare no relationships, so insert order is ours to enforce
    db.add_all(
        [
            SystemSetting(key="demo.date", value=DEMO_DATE.isoformat()),
            SystemSetting(key="seed.version", value="test-seed-1"),
        ]
    )
    for code, legal, short, country, currency, tz in _COMPANIES:
        company = Company(
            code=code,
            legal_name=legal,
            short_name=short,
            country_code=country,
            functional_currency_code=currency,
            registration_number=f"SYN-{code}",
            registered_address="1 Synthetic Street",
            timezone=tz,
        )
        db.add(company)
        db.flush()
        world.companies[code] = company.id
    for code, name, parent in (
        ("EXE", "Executive Management", None),
        ("FIN", "Finance", "EXE"),
        ("OPS", "Operations", "EXE"),
        ("PM", "Project Management", "OPS"),
    ):
        department = Department(
            code=code,
            name=name,
            parent_department_id=world.departments[parent] if parent else None,
        )
        db.add(department)
        db.flush()
        world.departments[code] = department.id

    role_ids: dict[str, int] = {}
    permission_ids: dict[str, int] = {}
    for code in _READ_ALL + _ADMIN_READ:
        permission = Permission(code=code, module=code.split(".")[0], description=code)
        db.add(permission)
        db.flush()
        permission_ids[code] = permission.id
    for code, name in _ROLES.items():
        role = Role(
            code=code, name=name, description=name, allows_group_scope=code in _GROUP_SCOPE_ROLES
        )
        db.add(role)
        db.flush()
        role_ids[code] = role.id
        granted = [] if code == "NO_ACCESS" else list(_READ_ALL)
        if code in _ADMIN_ROLES:
            granted += _ADMIN_READ
        db.add_all(
            RolePermission(role_id=role.id, permission_id=permission_ids[p]) for p in granted
        )

    users = [
        ("group.fd", "MCUK", "FIN", "GROUP_FD", None),
        ("sys.admin", "MCUK", "EXE", "SYS_ADMIN", None),
        ("mcuk.fc", "MCUK", "FIN", "FC", "MCUK"),
        ("mcuk.pm", "MCUK", "PM", "PROJECT_MANAGER", "MCUK"),
        ("mieg.fd", "MIEG", "FIN", "FD", "MIEG"),
        ("mieg.ap", "MIEG", "FIN", "AP_OFFICER", "MIEG"),
        ("mpme.fm", "MPME", "FIN", "FM", "MPME"),
    ]
    start = today() - timedelta(days=400)
    for username, home, dept, role, scope in users:
        user = _add_user(db, world, username, home, dept)
        db.add(
            UserRole(
                user_id=user.id,
                role_id=role_ids[role],
                company_id=world.companies[scope] if scope else None,
                valid_from=start,
            )
        )
    inactive = _add_user(db, world, "inactive.user", "MCUK", "FIN", is_active=False)
    db.add(
        UserRole(
            user_id=inactive.id,
            role_id=role_ids["FC"],
            company_id=world.companies["MCUK"],
            valid_from=start,
        )
    )
    expired = _add_user(db, world, "expired.user", "MCUK", "FIN")
    db.add(
        UserRole(
            user_id=expired.id,
            role_id=role_ids["FC"],
            company_id=world.companies["MCUK"],
            valid_from=start,
            valid_to=today() - timedelta(days=1),
        )
    )
    mcuk, mieg = world.companies["MCUK"], world.companies["MIEG"]
    extra_users = [
        # (username, home, [(role, company_id or None, valid_to or None)])
        ("no.access", "MCUK", [("NO_ACCESS", mcuk, None)]),
        # FC does not allow group scope, so its NULL-company assignment must be ignored.
        ("bad.scope", "MCUK", [("FC", None, None), ("EMPLOYEE", mcuk, None)]),
        ("bad.scope.only", "MCUK", [("FC", None, None)]),
        ("former.mieg", "MPME", [("AP_OFFICER", mieg, today() - timedelta(days=1))]),
    ]
    for username, home, assignments in extra_users:
        user = _add_user(db, world, username, home, "FIN")
        db.add_all(
            UserRole(
                user_id=user.id,
                role_id=role_ids[role],
                company_id=company_id,
                valid_from=start,
                valid_to=valid_to,
            )
            for role, company_id, valid_to in assignments
        )

    owner_id = world.users["mcuk.fc"]
    for company_code, dept_code, number, name, owner in (
        ("MCUK", "FIN", 100, "Finance", owner_id),
        ("MCUK", "OPS", 100, "Operations", None),
        ("MIEG", "FIN", 100, "Finance", None),
        ("MPME", "OPS", 100, "Operations", None),
    ):
        centre = CostCentre(
            code=f"{company_code}-{dept_code}-{number}",
            name=name,
            company_id=world.companies[company_code],
            department_id=world.departments[dept_code],
            owner_user_id=owner,
        )
        db.add(centre)
        db.flush()
        world.cost_centres[centre.code] = centre.id

    for company_id in world.companies.values():
        for month in range(1, 13):
            first = date(2026, month, 1)
            last = date(2026 + month // 12, month % 12 + 1, 1) - timedelta(days=1)
            db.add(
                FinancialPeriod(
                    company_id=company_id,
                    fiscal_year=2026,
                    period_number=month,
                    name=f"{_MONTHS[month - 1]} 2026",
                    start_date=first,
                    end_date=last,
                    status="open" if first <= DEMO_DATE else "future",
                )
            )
        db.add(
            FinancialPeriod(
                company_id=company_id,
                fiscal_year=2025,
                period_number=12,
                name="Dec 2025",
                start_date=date(2025, 12, 1),
                end_date=date(2025, 12, 31),
                status="closed",
            )
        )
    db.commit()
    return world


def login_as(client: TestClient, username: str, password: str = PASSWORD):
    """Log in as a fixture user; replaces any cookie the client already holds."""
    client.cookies.clear()
    response = client.post(LOGIN_URL, json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response


# --- General ledger world (Day 2) ---------------------------------------------------------
# A migrated database with the real chart of accounts, projects, roles and Day 2 grants, plus
# named users. Built once per test module and copied per test.

GL_USERS: dict[str, list[tuple[str, str | None]]] = {
    "hannah.doyle": [("PROJECT_ACCOUNTANT", "MCUK")],
    "richard.ashworth": [("FC", "MCUK")],
    "second.fc": [("FC", "MCUK")],
    "james.holloway": [("FM", "MCUK")],
    "mieg.fc": [("FC", "MIEG")],
    "mieg.pa": [("PROJECT_ACCOUNTANT", "MIEG")],
    # FC in MIEG but only a Project Accountant in MCUK: the union holds approve, MCUK does not.
    "split.user": [("FC", "MIEG"), ("PROJECT_ACCOUNTANT", "MCUK")],
    "group.fd": [("GROUP_FD", None)],
    "the.auditor": [("AUDITOR", None)],
    "an.employee": [("EMPLOYEE", "MCUK")],
    "sys.admin": [("SYS_ADMIN", None)],
}


@dataclass
class GlEnv:
    engine: object
    app: object
    company_ids: dict[str, int]
    user_ids: dict[str, int]
    clients: list = field(default_factory=list)

    def client(self, username: str | None = None) -> TestClient:
        """A separate TestClient (own cookie jar), signed in as `username` unless None."""
        test_client = TestClient(self.app)
        self.clients.append(test_client)
        if username is not None:
            response = test_client.post(
                LOGIN_URL, json={"username": username, "password": PASSWORD}
            )
            assert response.status_code == 200, response.text
        return test_client

    def session(self) -> Session:
        return SessionLocal(bind=self.engine)

    def set_period_status(self, company: str, name: str, status: str) -> None:
        with self.session() as db:
            period = db.scalars(
                select(FinancialPeriod).where(
                    FinancialPeriod.company_id == self.company_ids[company],
                    FinancialPeriod.name == name,
                )
            ).one()
            period.status = status
            db.commit()

    def close(self) -> None:
        for test_client in self.clients:
            test_client.close()


@pytest.fixture(scope="module")
def gl_template(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("gl_api") / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    with Session(bind=engine) as db:
        currencies.insert_currencies(db)
        companies.insert_companies(db)
        companies.insert_departments(db)
        access.insert_access(db)
        gl_access.insert_gl_access(db)
        db.add_all(
            [
                SystemSetting(key="demo.date", value=DEMO_DATE.isoformat()),
                SystemSetting(key="seed.version", value="test-gl-api"),
            ]
        )
        period_data.insert_periods(db, DEMO_DATE)
        gl_reference.insert_chart_of_accounts(db)
        gl_reference.insert_projects(db)
        company_ids = dict(db.execute(select(Company.code, Company.id)).all())
        role_ids = dict(db.execute(select(Role.code, Role.id)).all())
        department_id = db.scalars(select(Department.id)).first()
        for company_code in ("MCUK", "MIEG"):
            db.add(
                CostCentre(
                    code=f"CC-{company_code}",
                    name=f"Cost centre {company_code}",
                    company_id=company_ids[company_code],
                    department_id=department_id,
                )
            )
        start = today() - timedelta(days=400)
        for username, assignments in GL_USERS.items():
            user = User(
                username=username,
                email=f"{username}@marrenby-construction.example",
                full_name=username.replace(".", " ").title(),
                job_title="Test user",
                home_company_id=company_ids["MCUK"],
                department_id=department_id,
                password_hash=_PASSWORD_HASH,
            )
            db.add(user)
            db.flush()
            for role_code, company_code in assignments:
                db.add(
                    UserRole(
                        user_id=user.id,
                        role_id=role_ids[role_code],
                        company_id=company_ids[company_code] if company_code else None,
                        valid_from=start,
                    )
                )
        seed_approval_matrix(db)  # Day 9 P4: the approve hooks fail closed
        db.commit()
    engine.dispose()
    return path


@pytest.fixture
def gl_env(gl_template, tmp_path):
    path = Path(shutil.copy(gl_template, tmp_path / "gl.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    application = create_app()

    def _get_test_db():
        with SessionLocal(bind=engine) as session:
            yield session

    application.dependency_overrides[get_db] = _get_test_db
    with Session(bind=engine) as db:
        env = GlEnv(
            engine=engine,
            app=application,
            company_ids=dict(db.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(db.execute(select(User.username, User.id)).all()),
        )
    yield env
    env.close()
    engine.dispose()


# --- Day 3 world ------------------------------------------------------------------------
# The real seed (version day03.1: Day 3 permissions, the bar's synthetic EURGBP rates and master
# data, the demo actors) in a migrated database, built once per test module and copied per test.
# Every actor logs in as themselves with SEED_PASSWORD.

SEED_PASSWORD = PASSWORD

DAY3_ROUTES = {
    ("GET", "/exchange-rates"),
    ("GET", "/suppliers"),
    ("GET", "/suppliers/{supplier_id}"),
    ("POST", "/suppliers"),
    ("PUT", "/suppliers/{supplier_id}"),
    ("GET", "/customers"),
    ("GET", "/customers/{customer_id}"),
    ("POST", "/customers"),
    ("PUT", "/customers/{customer_id}"),
    ("GET", "/customers/{customer_id}/statement"),
    ("GET", "/contractors"),
    ("GET", "/contractors/{contractor_id}"),
    ("POST", "/contractors"),
    ("PUT", "/contractors/{contractor_id}"),
    ("GET", "/contractor-assignments"),
    ("GET", "/contractor-assignments/{assignment_id}"),
    ("POST", "/contractor-assignments"),
    ("PUT", "/contractor-assignments/{assignment_id}"),
    ("GET", "/timesheets"),
    ("GET", "/timesheets/{timesheet_id}"),
    ("POST", "/timesheets"),
    ("POST", "/timesheets/{timesheet_id}/approve"),
    ("POST", "/timesheets/{timesheet_id}/reject"),
    ("POST", "/timesheets/{timesheet_id}/self-bill"),
    ("GET", "/purchase-orders"),
    ("GET", "/purchase-orders/{po_id}"),
    ("POST", "/purchase-orders"),
    ("PUT", "/purchase-orders/{po_id}"),
    ("POST", "/purchase-orders/{po_id}/submit"),
    ("POST", "/purchase-orders/{po_id}/approve"),
    ("POST", "/purchase-orders/{po_id}/reject"),
    ("POST", "/purchase-orders/{po_id}/cancel"),
    ("POST", "/purchase-orders/{po_id}/goods-receipts"),
    ("GET", "/goods-receipts"),
    ("GET", "/supplier-invoices"),
    ("GET", "/supplier-invoices/{invoice_id}"),
    ("POST", "/supplier-invoices"),
    ("PUT", "/supplier-invoices/{invoice_id}"),
    ("POST", "/supplier-invoices/{invoice_id}/submit"),
    ("POST", "/supplier-invoices/{invoice_id}/approve"),
    ("POST", "/supplier-invoices/{invoice_id}/reject"),
    ("POST", "/supplier-invoices/{invoice_id}/cancel"),
    ("GET", "/supplier-credit-notes"),
    ("GET", "/supplier-credit-notes/{note_id}"),
    ("POST", "/supplier-credit-notes"),
    ("PUT", "/supplier-credit-notes/{note_id}"),
    ("POST", "/supplier-credit-notes/{note_id}/submit"),
    ("POST", "/supplier-credit-notes/{note_id}/approve"),
    ("POST", "/supplier-credit-notes/{note_id}/reject"),
    ("GET", "/payment-batches/proposal"),
    ("GET", "/payment-batches"),
    ("GET", "/payment-batches/{batch_id}"),
    ("POST", "/payment-batches"),
    ("POST", "/payment-batches/{batch_id}/submit"),
    ("POST", "/payment-batches/{batch_id}/approve"),
    ("POST", "/payment-batches/{batch_id}/reject"),
    ("POST", "/payment-batches/{batch_id}/release"),
    ("POST", "/payment-batches/{batch_id}/cancel"),
    ("GET", "/customer-invoices"),
    ("GET", "/customer-invoices/{invoice_id}"),
    ("POST", "/customer-invoices"),
    ("PUT", "/customer-invoices/{invoice_id}"),
    ("POST", "/customer-invoices/{invoice_id}/submit"),
    ("POST", "/customer-invoices/{invoice_id}/approve"),
    ("POST", "/customer-invoices/{invoice_id}/reject"),
    ("POST", "/customer-invoices/{invoice_id}/cancel"),
    ("GET", "/customer-receipts"),
    ("GET", "/customer-receipts/{receipt_id}"),
    ("POST", "/customer-receipts"),
    ("PUT", "/customer-receipts/{receipt_id}"),
    ("POST", "/customer-receipts/{receipt_id}/submit"),
    ("POST", "/customer-receipts/{receipt_id}/approve"),
    ("POST", "/customer-receipts/{receipt_id}/reject"),
    ("GET", "/debtor-ageing"),
    ("GET", "/approvals"),
}

DAY4_ROUTES = {
    ("GET", "/bank-accounts"),
    ("GET", "/bank-accounts/{account_id}"),
    ("POST", "/bank-accounts"),
    ("PUT", "/bank-accounts/{account_id}"),
    ("GET", "/bank-accounts/{account_id}/mappings"),
    ("POST", "/bank-accounts/{account_id}/mappings"),
    ("PUT", "/statement-mappings/{mapping_id}"),
    ("POST", "/bank-statements/preview"),
    ("POST", "/bank-statements"),
    ("GET", "/bank-statements"),
    ("GET", "/bank-statements/{statement_id}"),
    ("GET", "/reconciliations"),
    ("POST", "/reconciliations"),
    ("GET", "/reconciliations/{reconciliation_id}"),
    ("POST", "/reconciliations/{reconciliation_id}/run-matching"),
    ("POST", "/reconciliations/{reconciliation_id}/manual-matches"),
    ("POST", "/reconciliations/{reconciliation_id}/matches/{match_id}/reverse"),
    ("POST", "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/confirm"),
    ("POST", "/reconciliations/{reconciliation_id}/exceptions/{exception_id}/reject"),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments"),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve"),
    ("POST", "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject"),
    ("POST", "/reconciliations/{reconciliation_id}/submit"),
    ("POST", "/reconciliations/{reconciliation_id}/sign-off"),
    ("POST", "/reconciliations/{reconciliation_id}/reject-signoff"),
    ("GET", "/suspense-items"),
    ("GET", "/suspense-items/{item_id}"),
    ("POST", "/suspense-items/{item_id}/clearance"),
    ("POST", "/suspense-items/{item_id}/clearance/approve"),
    ("POST", "/suspense-items/{item_id}/clearance/reject"),
    ("GET", "/balance-sheet-reconciliations"),
    ("POST", "/balance-sheet-reconciliations"),
    ("POST", "/balance-sheet-reconciliations/{record_id}/review"),
    ("POST", "/balance-sheet-reconciliations/{record_id}/reject"),
}


DAY5_ROUTES = {
    ("POST", "/exchange-rates"),
    ("GET", "/fx-revaluations"),
    ("POST", "/fx-revaluations/preview"),
    ("POST", "/fx-revaluations"),
    ("GET", "/fx-revaluations/{revaluation_id}"),
    ("POST", "/fx-revaluations/{revaluation_id}/approve"),
    ("POST", "/fx-revaluations/{revaluation_id}/reject"),
    ("GET", "/fx-exposure"),
    ("GET", "/fx-realised"),
    ("GET", "/contracts"),
    ("POST", "/contracts"),
    ("GET", "/contracts/{contract_id}"),
    ("POST", "/contracts/{contract_id}/milestones/{milestone_id}/link-invoice"),
    ("GET", "/contracts/{contract_id}/fx-summary"),
    ("GET", "/fx-transactions"),
    ("POST", "/fx-transactions"),
    ("GET", "/fx-transactions/{transaction_id}"),
    ("POST", "/fx-transactions/{transaction_id}/approve"),
    ("POST", "/fx-transactions/{transaction_id}/reject"),
    ("GET", "/intercompany-transactions"),
    ("POST", "/intercompany-transactions"),
    ("GET", "/intercompany-transactions/counterparty-accounts"),
    ("GET", "/intercompany-transactions/{record_id}"),
    ("POST", "/intercompany-transactions/{record_id}/approve"),
    ("POST", "/intercompany-transactions/{record_id}/reject"),
    ("GET", "/treasury/cash-position"),
    ("GET", "/treasury/liquidity-forecast"),
    ("GET", "/settlement-bank-accounts"),
}


DAY6_ROUTES = {
    ("GET", "/project-finance"),
    ("GET", "/projects/{project_id}/finance"),
    ("GET", "/projects/{project_id}/cost-report"),
    ("GET", "/projects/{project_id}/actual-costs"),
    ("GET", "/projects/{project_id}/commitments"),
    ("GET", "/projects/{project_id}/billing"),
    ("GET", "/projects/{project_id}/budgets"),
    ("POST", "/projects/{project_id}/budgets"),
    ("POST", "/project-budgets/{budget_id}/approve"),
    ("POST", "/project-budgets/{budget_id}/reject"),
    ("GET", "/projects/{project_id}/take-on"),
    ("POST", "/projects/{project_id}/take-on"),
    ("POST", "/project-take-ons/{take_on_id}/approve"),
    ("POST", "/project-take-ons/{take_on_id}/reject"),
    ("GET", "/projects/{project_id}/variations"),
    ("POST", "/projects/{project_id}/variations"),
    ("POST", "/project-variations/{variation_id}/approve"),
    ("POST", "/project-variations/{variation_id}/reject"),
    ("GET", "/projects/{project_id}/forecasts"),
    ("POST", "/projects/{project_id}/forecasts"),
    ("POST", "/project-forecasts/{forecast_id}/approve"),
    ("POST", "/project-forecasts/{forecast_id}/reject"),
    ("GET", "/work-in-progress"),
    ("POST", "/projects/{project_id}/wip"),
    ("GET", "/work-in-progress/{wip_id}"),
    ("POST", "/work-in-progress/{wip_id}/approve"),
    ("POST", "/work-in-progress/{wip_id}/reject"),
    ("GET", "/contracts/{contract_id}/retention"),
    ("GET", "/retention"),
    ("POST", "/contracts/{contract_id}/retention-releases"),
    ("GET", "/retention-releases/{release_id}"),
    ("POST", "/retention-releases/{release_id}/approve"),
    ("POST", "/retention-releases/{release_id}/reject"),
}


DAY7_ROUTES = {
    ("GET", "/employees"),
    ("GET", "/employees/me"),
    ("GET", "/employees/{employee_id}"),
    ("POST", "/employees"),
    ("PUT", "/employees/{employee_id}"),
    ("POST", "/employees/{employee_id}/salary"),
    ("GET", "/workforce"),
    ("GET", "/payroll-rule-sets"),
    ("GET", "/payroll-runs"),
    ("POST", "/payroll-runs"),
    ("GET", "/payroll-runs/{run_id}"),
    ("PUT", "/payroll-runs/{run_id}/inputs"),
    ("POST", "/payroll-runs/{run_id}/calculate"),
    ("POST", "/payroll-runs/{run_id}/submit"),
    ("POST", "/payroll-runs/{run_id}/approve"),
    ("POST", "/payroll-runs/{run_id}/reject"),
    ("POST", "/payroll-runs/{run_id}/pay"),
    ("POST", "/payroll-runs/{run_id}/adopt-net-pay"),
    ("GET", "/payroll-runs/{run_id}/net-pay-candidates"),
    ("GET", "/payroll-runs/{run_id}/allocation"),
    ("GET", "/payslips/{run_id}/{employee_id}"),
    ("GET", "/payroll-liabilities"),
    ("GET", "/employee-loans"),
    ("GET", "/expense-categories"),
    ("GET", "/expense-claims"),
    ("POST", "/expense-claims"),
    ("GET", "/expense-claims/{claim_id}"),
    ("PUT", "/expense-claims/{claim_id}"),
    ("POST", "/expense-claims/{claim_id}/submit"),
    ("POST", "/expense-claims/{claim_id}/manager-approve"),
    ("POST", "/expense-claims/{claim_id}/finance-approve"),
    ("POST", "/expense-claims/{claim_id}/reject"),
    ("GET", "/expense-reimbursements"),
    ("POST", "/expense-reimbursements"),
    ("GET", "/expense-reimbursements/{batch_id}"),
    ("POST", "/expense-reimbursements/{batch_id}/approve"),
    ("POST", "/expense-reimbursements/{batch_id}/reject"),
    ("GET", "/expense-balances"),
    ("GET", "/timesheets/{timesheet_id}/cost-flow"),
    ("GET", "/purchase-requisitions"),
    ("POST", "/purchase-requisitions"),
    ("GET", "/purchase-requisitions/{requisition_id}"),
    ("PUT", "/purchase-requisitions/{requisition_id}"),
    ("POST", "/purchase-requisitions/{requisition_id}/submit"),
    ("POST", "/purchase-requisitions/{requisition_id}/approve"),
    ("POST", "/purchase-requisitions/{requisition_id}/reject"),
    ("POST", "/purchase-requisitions/{requisition_id}/convert"),
}


DAY8_ROUTES = {
    ("GET", "/reports/trial-balance"),
    ("GET", "/reports/profit-and-loss"),
    ("GET", "/reports/balance-sheet"),
    ("GET", "/reports/cash-flow"),
    ("GET", "/reports/drill"),
    ("GET", "/reports/kpis"),
    ("GET", "/reports/project-profitability"),
    ("GET", "/reports/{kind}/export"),
    ("GET", "/exports"),
    ("GET", "/management-accounts"),
    ("POST", "/management-accounts"),
    ("GET", "/management-accounts/{pack_id}"),
    ("PUT", "/management-accounts/{pack_id}/comments"),
    ("POST", "/management-accounts/{pack_id}/submit"),
    ("POST", "/management-accounts/{pack_id}/issue"),
    ("POST", "/management-accounts/{pack_id}/return"),
    ("GET", "/management-accounts/{pack_id}/export"),
    ("GET", "/budgets"),
    ("POST", "/budgets"),
    ("GET", "/budgets/{budget_id}"),
    ("PUT", "/budgets/{budget_id}/lines"),
    ("POST", "/budgets/{budget_id}/import"),
    ("POST", "/budgets/{budget_id}/submit"),
    ("POST", "/budgets/{budget_id}/approve"),
    ("POST", "/budgets/{budget_id}/reject"),
    ("GET", "/budget-variance"),
    ("GET", "/forecasts"),
    ("POST", "/forecasts"),
    ("GET", "/forecasts/{version_id}"),
    ("PUT", "/forecasts/{version_id}/lines"),
    ("POST", "/forecasts/{version_id}/copy"),
    ("POST", "/forecasts/{version_id}/submit"),
    ("POST", "/forecasts/{version_id}/approve"),
    ("POST", "/forecasts/{version_id}/reject"),
    ("GET", "/forecast-scenarios"),
    ("POST", "/forecast-scenarios"),
    ("GET", "/forecast-scenarios/{scenario_id}"),
    ("PUT", "/forecast-scenarios/{scenario_id}/assumptions"),
    ("POST", "/forecast-scenarios/{scenario_id}/create-version"),
}


DAY9_ROUTES = {
    ("GET", "/period-close"),
    ("POST", "/period-close/attempts"),
    ("GET", "/period-close/attempts/{attempt_id}"),
    ("POST", "/periods/{period_id}/reopen"),
    ("GET", "/controls"),
    ("GET", "/controls/{control_id}"),
    ("GET", "/control-tests"),
    ("POST", "/control-tests"),
    ("GET", "/control-tests/{test_id}"),
    ("PUT", "/control-tests/{test_id}"),
    ("POST", "/control-tests/{test_id}/evidence"),
    ("POST", "/control-tests/{test_id}/submit"),
    ("POST", "/control-tests/{test_id}/signoff"),
    ("POST", "/control-tests/{test_id}/return"),
    ("POST", "/attachments"),
    ("GET", "/attachments/{attachment_id}"),
    ("GET", "/attachments/{attachment_id}/download"),
    ("GET", "/audit-logs"),
    ("GET", "/audit-logs/export"),
    ("GET", "/audit-trail"),
    ("GET", "/audit-findings"),
    ("POST", "/audit-findings"),
    ("GET", "/audit-findings/{finding_id}"),
    ("POST", "/audit-findings/{finding_id}/actions"),
    ("POST", "/audit-actions/{action_id}/complete"),
    ("POST", "/audit-findings/{finding_id}/evidence"),
    ("POST", "/audit-findings/{finding_id}/respond"),
    ("POST", "/audit-findings/{finding_id}/remediate"),
    ("POST", "/audit-findings/{finding_id}/close"),
    ("GET", "/compliance-calendar"),
    ("POST", "/compliance-calendar/{item_id}/complete"),
    ("GET", "/access/role-permissions"),
    ("GET", "/access/users"),
    ("GET", "/access/sod-conflicts"),
    ("GET", "/approval-matrix"),
    ("GET", "/backups"),
    ("POST", "/backups"),
    ("POST", "/backups/{backup_id}/verify"),
}


def seeded_template(directory: Path) -> Path:
    """A migrated database with the real seed (every demo actor, empty of transactions)."""
    from app.demo_data.seed import run_seed

    path = directory / "template.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    try:
        run_seed(engine, DEMO_DATE, SEED_PASSWORD, reset=False)
    finally:
        engine.dispose()
    return path


@pytest.fixture(scope="module")
def d3_template(tmp_path_factory) -> Path:
    return seeded_template(tmp_path_factory.mktemp("d3_api"))


def open_env(template: Path, directory: Path) -> GlEnv:
    """A fresh copy of a template database behind its own app (close it with `env.close()`)."""
    path = Path(shutil.copy(template, directory / "env.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    application = create_app()

    def _get_test_db():
        with SessionLocal(bind=engine) as session:
            yield session

    application.dependency_overrides[get_db] = _get_test_db
    with Session(bind=engine) as db:
        return GlEnv(
            engine=engine,
            app=application,
            company_ids=dict(db.execute(select(Company.code, Company.id)).all()),
            user_ids=dict(db.execute(select(User.username, User.id)).all()),
        )


def close_env(env: GlEnv) -> None:
    env.close()
    env.engine.dispose()


@pytest.fixture
def d3_env(d3_template, tmp_path):
    env = open_env(d3_template, tmp_path)
    yield env
    close_env(env)


# --- Day 3 API driver -------------------------------------------------------------------

API = "/api/v1"


def make_user(env: GlEnv, username: str, roles: list[tuple[str, str | None]]) -> None:
    """A test user (password SEED_PASSWORD) holding roles as (role code, company code or None)."""
    with env.session() as db:
        company_ids = dict(db.execute(select(Company.code, Company.id)).all())
        role_ids = dict(db.execute(select(Role.code, Role.id)).all())
        user = User(
            username=username,
            email=f"{username}@marrenby-construction.example",
            full_name=username.replace(".", " ").title(),
            job_title="Test user",
            home_company_id=company_ids["MCUK"],
            department_id=db.scalars(select(Department.id)).first(),
            password_hash=_PASSWORD_HASH,
        )
        db.add(user)
        db.flush()
        for role_code, company_code in roles:
            db.add(
                UserRole(
                    user_id=user.id,
                    role_id=role_ids[role_code],
                    company_id=company_ids[company_code] if company_code else None,
                    valid_from=today() - timedelta(days=400),
                )
            )
        db.commit()
        env.user_ids[username] = user.id


def add_role(env: GlEnv, username: str, role_code: str, company_code: str | None) -> None:
    """Give an existing user one more role (a test setup, not an API call)."""
    with env.session() as db:
        company_ids = dict(db.execute(select(Company.code, Company.id)).all())
        role_id = db.scalar(select(Role.id).where(Role.code == role_code))
        user_id = db.scalar(select(User.id).where(User.username == username))
        db.add(
            UserRole(
                user_id=user_id,
                role_id=role_id,
                company_id=company_ids[company_code] if company_code else None,
                valid_from=today() - timedelta(days=400),
            )
        )
        db.commit()


class D3Api:
    """Drives the Day 3 API as named users; the builders create documents through the endpoints."""

    def __init__(self, env: GlEnv) -> None:
        self.env = env
        self._clients: dict[str, TestClient] = {}
        self.mcuk = env.company_ids["MCUK"]
        self.mieg = env.company_ids["MIEG"]

    def c(self, user: str) -> TestClient:
        if user not in self._clients:
            self._clients[user] = self.env.client(user)
        return self._clients[user]

    def call(self, user, method, path, body=None, **params):
        return self.c(user).request(method, f"{API}{path}", json=body, params=params or None)

    def ok(self, user, method, path, body=None, expect=200, **params):
        response = self.call(user, method, path, body, **params)
        assert response.status_code == expect, f"{method} {path}: {response.text}"
        return response.json()

    def get(self, user, path, **params):
        return self.ok(user, "GET", path, None, 200, **params)

    def post(self, user, path, body=None, expect=200):
        return self.ok(user, "POST", path, body, expect)

    def err(self, user, method, path, body=None, expect=403, **params):
        """The error code of a call that must fail with the given status."""
        response = self.call(user, method, path, body, **params)
        assert response.status_code == expect, f"{method} {path}: {response.text}"
        detail = response.json()["detail"]
        return detail["code"] if isinstance(detail, dict) else detail

    # --- builders -----------------------------------------------------------------------

    def po(self, *, supplier="SUP-DE-RHEIN", qty=20000, price=62500, approve=True, **extra):
        body = {
            "company_id": self.mcuk,
            "supplier_code": supplier,
            "order_date": "2026-09-28",
            "lines": [
                {
                    "description": "reinforcing steel bar B500B",
                    "account_code": "5100",
                    "project_code": "LCT",
                    "quantity_centi": qty,
                    "unit": "tonne",
                    "unit_price_minor": price,
                }
            ],
            **extra,
        }
        po = self.post("hannah.doyle", "/purchase-orders", body, 201)
        if approve:
            self.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
            po = self.post("james.holloway", f"/purchase-orders/{po['id']}/approve")
        return po

    def receive(self, po, qty=20000, date="2026-10-02", **extra):
        return self.post(
            "michael.brennan",
            f"/purchase-orders/{po['id']}/goods-receipts",
            {
                "receipt_date": date,
                "lines": [{"line_number": 1, "quantity_received_centi": qty}],
                **extra,
            },
            201,
        )

    def invoice_body(
        self,
        *,
        number,
        supplier="SUP-UK-KESTR",
        date="2026-10-05",
        po=None,
        qty=20000,
        price=62500,
        amount=100000,
        **extra,
    ):
        line = {"description": "supply", "account_code": "5100", "project_code": "LCT"}
        if po is not None:
            line.update(
                purchase_order_line_id=po["lines"][0]["id"],
                quantity_centi=qty,
                unit_price_minor=price,
            )
        else:
            line["amount_minor"] = amount
        body = {
            "company_id": self.mcuk,
            "counterparty_code": supplier,
            "supplier_invoice_number": number,
            "invoice_date": date,
            "lines": [line],
            **extra,
        }
        if po is not None:
            body["purchase_order_id"] = po["id"]
        return body

    def invoice(self, *, approve=False, submit=False, **kwargs):
        invoice = self.post(
            "sophie.hartley", "/supplier-invoices", self.invoice_body(**kwargs), 201
        )
        if approve or submit:
            invoice = self.post("sophie.hartley", f"/supplier-invoices/{invoice['id']}/submit")
        if approve:
            invoice = self.post("james.holloway", f"/supplier-invoices/{invoice['id']}/approve")
        return invoice

    def batch(self, ids_by_party, payment_date="2026-10-26", stage="draft"):
        """A batch for {counterparty: [invoice ids]} taken to `stage`: draft, submitted,
        approved or released (sophie creates, richard approves, harriet releases)."""
        batch = self.post(
            "sophie.hartley",
            "/payment-batches",
            {
                "company_id": self.mcuk,
                "payment_date": payment_date,
                "bank_account_code": "1010",
                "payments": [
                    {"counterparty_code": party, "invoice_ids": ids}
                    for party, ids in ids_by_party.items()
                ],
            },
            201,
        )
        steps = {
            "submitted": [("sophie.hartley", "submit")],
            "approved": [("sophie.hartley", "submit"), ("richard.ashworth", "approve")],
            "released": [
                ("sophie.hartley", "submit"),
                ("richard.ashworth", "approve"),
                ("harriet.lowe", "release"),
            ],
        }
        for user, step in steps.get(stage, []):
            batch = self.post(user, f"/payment-batches/{batch['id']}/{step}")
        return batch

    def customer_invoice_body(
        self, *, number=None, customer="CUS-UK-THAMES", date="2026-10-09", amount=1000000,
        retention="0", **extra,
    ):  # fmt: skip
        body = {
            "company_id": self.mcuk,
            "customer_code": customer,
            "invoice_date": date,
            "retention_rate": retention,
            "project_code": "TIU",
            "lines": [
                {
                    "description": "interim application",
                    "project_code": "TIU",
                    "amount_minor": amount,
                }
            ],
            **extra,
        }
        if number:
            body["number"] = number
        return body

    def customer_invoice(self, *, approve=True, **kwargs):
        invoice = self.post(
            "emma.whitfield", "/customer-invoices", self.customer_invoice_body(**kwargs), 201
        )
        if approve:
            self.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/submit")
            invoice = self.post("james.holloway", f"/customer-invoices/{invoice['id']}/approve")
        return invoice

    def receipt(
        self, invoice, *, amount=None, date="2026-10-30", approve=True,
        customer="CUS-UK-THAMES", currency="GBP",
    ):  # fmt: skip
        amount = amount or invoice["outstanding_minor"]
        receipt = self.post(
            "emma.whitfield",
            "/customer-receipts",
            {
                "company_id": self.mcuk,
                "customer_code": customer,
                "receipt_date": date,
                "amount_minor": amount,
                "currency_code": currency,
                "payer_reference": "TEST PAYER",
                "allocations": [{"invoice_id": invoice["id"], "amount_minor": amount}],
            },
            201,
        )
        if approve:
            self.post("emma.whitfield", f"/customer-receipts/{receipt['id']}/submit")
            receipt = self.post("richard.ashworth", f"/customer-receipts/{receipt['id']}/approve")
        return receipt


@pytest.fixture
def api(d3_env) -> D3Api:
    return D3Api(d3_env)


# --- Day 8 API driver --------------------------------------------------------------------
# Budgets, forecasts and packs built through the endpoints with the demo actors of the Day 8 plan:
# james.holloway (FM) prepares, alison.crowther (FD) approves, richard.ashworth (FC) prepares and
# issues. The amounts are the TEST's own (not bar figures): the figures that matter are read back
# from the API and compared with the ledger.

D8_YEAR = 2026
D8_MONTHS = [f"2026-{m:02d}" for m in (10, 11, 12)] + [f"2027-{m:02d}" for m in range(1, 10)]
D8_ACTORS = {
    "GROUP_FD": "nicholas.ashdown",
    "FD": "alison.crowther",
    "FC": "richard.ashworth",
    "FM": "james.holloway",
    "PROJECT_ACCOUNTANT": "hannah.doyle",
    "PROJECT_MANAGER": "michael.brennan",
    "AUDITOR": "samuel.fenwick",
    "SYS_ADMIN": "daniel.pryor",
}
D8_PREPARER, D8_APPROVER = "james.holloway", "alison.crowther"
D8_BUDGET_AMOUNTS = {"4000": 100_000_000, "5100": 10_000_000, "5200": 60_000_000, "6300": 300_000}


def d8_lines(amounts: dict[str, int] | None = None, months: list[str] | None = None) -> list[dict]:
    return [
        {"account_code": code, "period": month, "amount_minor": amount}
        for code, amount in (amounts or D8_BUDGET_AMOUNTS).items()
        for month in (months or D8_MONTHS)
    ]


class D8Api(D3Api):
    """The Day 3 driver plus builders for budgets, forecasts, scenarios and packs."""

    def budget(self, state="draft", *, name="Test budget", amounts=None, user=D8_PREPARER) -> dict:
        budget = self.post(
            user,
            "/budgets",
            {"company_id": self.mcuk, "fiscal_year": D8_YEAR, "name": name},
            201,
        )
        self.ok(
            user,
            "PUT",
            f"/budgets/{budget['id']}/lines",
            {"lines": d8_lines(amounts)},
        )
        steps = {"submitted": ["submit"], "approved": ["submit", "approve"]}.get(state, [])
        for step in steps:
            who = D8_APPROVER if step == "approve" else user
            budget = self.post(who, f"/budgets/{budget['id']}/{step}")
        return self.get(user, f"/budgets/{budget['id']}")

    def forecast(self, budget, state="draft", *, through="2026-10", name="Test forecast") -> dict:
        version = self.post(
            D8_PREPARER,
            "/forecasts",
            {
                "company_id": self.mcuk,
                "name": name,
                "base_budget_id": budget["id"],
                "actuals_through": through,
            },
            201,
        )
        steps = {"submitted": ["submit"], "approved": ["submit", "approve"]}.get(state, [])
        for step in steps:
            who = D8_APPROVER if step == "approve" else D8_PREPARER
            version = self.post(who, f"/forecasts/{version['id']}/{step}")
        return self.get(D8_PREPARER, f"/forecasts/{version['id']}")

    def pack(self, period="2026-10", user=D8_PREPARER, **extra) -> dict:
        return self.post(
            user,
            "/management-accounts",
            {"company_id": self.mcuk, "period": period, **extra},
            201,
        )


# --- Day 4 worlds -----------------------------------------------------------------------
# The bar ledger side of scenario D built through the API once per test process (A/B/C walked,
# opening balances, L1 L2 L3 L8 L9, the G-J2 stand-in), then the statement imported and the
# reconciliation started. Tests copy these databases (`open_env`); nobody changes the templates.


@pytest.fixture(scope="session")
def d4_ledger_template(tmp_path_factory) -> Path:
    """Seeded database with the ledger side of scenario D posted; nothing banking yet."""
    import bar_journeys

    base = seeded_template(tmp_path_factory.mktemp("d4_base"))
    env = open_env(base, tmp_path_factory.mktemp("d4_ledger_env"))
    try:
        ctx = bar_journeys.walk_abc(env)
        bar_journeys.post_ledger_side(ctx)
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture(scope="session")
def d4_recon_template(d4_ledger_template, tmp_path_factory) -> Path:
    """The same, with the bar statement imported and its reconciliation started."""
    import bar_journeys

    env = open_env(d4_ledger_template, tmp_path_factory.mktemp("d4_recon_env"))
    try:
        ctx = {
            "env": env,
            "company": env.company_ids["MCUK"],
            "clients": {},
        }
        bar_journeys.import_bar_statement(ctx)
        bar_journeys.start_bar_reconciliation(ctx)
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture
def d4_ledger_env(d4_ledger_template, tmp_path):
    env = open_env(d4_ledger_template, tmp_path)
    yield env
    close_env(env)


@pytest.fixture
def d4_recon_env(d4_recon_template, tmp_path):
    env = open_env(d4_recon_template, tmp_path)
    yield env
    close_env(env)


def d4_context(env: GlEnv) -> dict:
    return {"env": env, "company": env.company_ids["MCUK"], "clients": {}}


def _first_reconciliation(ctx: dict) -> dict:
    import bar_journeys

    items = bar_journeys.api(
        ctx, "harriet.lowe", "GET", "/reconciliations", company_id=ctx["company"]
    )["items"]
    ctx["rec0"] = bar_journeys.api(ctx, "harriet.lowe", "GET", f"/reconciliations/{items[0]['id']}")
    return ctx["rec0"]


@pytest.fixture(scope="session")
def d4_adjusted_template(d4_recon_template, tmp_path_factory) -> Path:
    """Proposals confirmed, both adjustments posted (suspense item open); not yet submitted."""
    import bar_journeys

    env = open_env(d4_recon_template, tmp_path_factory.mktemp("d4_adjusted_env"))
    try:
        ctx = d4_context(env)
        _first_reconciliation(ctx)
        bar_journeys.adjust_bar_reconciliation(ctx)
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture(scope="session")
def d4_closed_template(d4_adjusted_template, tmp_path_factory) -> Path:
    """The bar reconciliation submitted and signed off (closed)."""
    import bar_journeys

    env = open_env(d4_adjusted_template, tmp_path_factory.mktemp("d4_closed_env"))
    try:
        ctx = d4_context(env)
        rec = _first_reconciliation(ctx)
        bar_journeys.sign_off_bar_reconciliation(ctx, rec)
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


# --- Day 5 worlds -----------------------------------------------------------------------
# The Day 4 ledger world plus, through the API: the EUR 2m contract, K-J1, the M1 link, K-J2 and
# BF-J1 (scenario E's ledger); then the October revaluation prepared and left Proposed. Tests copy
# these databases (`open_env`); nobody changes the templates.


@pytest.fixture(scope="session")
def d5_ledger_template(d4_ledger_template, tmp_path_factory) -> Path:
    """Scenario E's ledger posted (contract, K-J1, K-J2, BF-J1); no revaluation yet."""
    import bar_journeys

    env = open_env(d4_ledger_template, tmp_path_factory.mktemp("d5_ledger_env"))
    try:
        bar_journeys.walk_day5(d4_context(env))
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture(scope="session")
def d5_proposed_template(d5_ledger_template, tmp_path_factory) -> Path:
    """The same with E-J1 prepared by harriet.lowe and left Proposed."""
    import bar_journeys

    env = open_env(d5_ledger_template, tmp_path_factory.mktemp("d5_proposed_env"))
    try:
        bar_journeys.prepare_bar_revaluation(d4_context(env))
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture
def d5_ledger_env(d5_ledger_template, tmp_path):
    env = open_env(d5_ledger_template, tmp_path)
    yield env
    close_env(env)


@pytest.fixture
def d5_proposed_env(d5_proposed_template, tmp_path):
    env = open_env(d5_proposed_template, tmp_path)
    yield env
    close_env(env)


@pytest.fixture
def d4_adjusted_env(d4_adjusted_template, tmp_path):
    env = open_env(d4_adjusted_template, tmp_path)
    yield env
    close_env(env)


@pytest.fixture
def d4_closed_env(d4_closed_template, tmp_path):
    env = open_env(d4_closed_template, tmp_path)
    yield env
    close_env(env)


# --- Day 6 worlds -----------------------------------------------------------------------
# The Day 5 ledger world plus, through the API, scenario F's state (BTH contract, take-on, budget,
# two POs, forecast, a pending variation, the October WIP valuation: no journal) and the TIU
# contract with retention release 1 posted (C-J3, 20 Nov 2026). Tests copy this database
# (`open_env`); nobody changes the template. Dec 2026, Nov 2027 and Dec 2027 stay future here:
# C-J4 to C-J6 are walked in an isolated database (`d6_future_env`).


@pytest.fixture(scope="session")
def d6_ledger_template(d5_ledger_template, tmp_path_factory) -> Path:
    import bar_journeys

    env = open_env(d5_ledger_template, tmp_path_factory.mktemp("d6_ledger_env"))
    try:
        bar_journeys.walk_day6(d4_context(env))
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture
def d6_ledger_env(d6_ledger_template, tmp_path):
    env = open_env(d6_ledger_template, tmp_path)
    yield env
    close_env(env)


# --- Day 7 worlds -----------------------------------------------------------------------
# Scenario G adopts Day 4's L5 and its bank line carries the Day 4 match (BT-1007; B-J2's BT-1008),
# so the Day 7 world is built on the Day 4 world WITH the reconciliation closed (the order of the
# shared e2e database: Day 4's match before Days 5, 6 and 7). `d6_matched_template` adds the Day 5
# and Day 6 walks; `d7_ledger_template` adds, through the API, scenario G (the run
# PAYROLL-UK-2026-10 prepared by lauren.nicholls and approved by richard.ashworth: G-J1 posted; L5
# adopted as the net pay, never re-posted) and the read of scenario B's cost-flow view. Tests copy
# these databases (`open_env`); nobody changes the templates. The non-bar expense and requisition
# demos are NOT in them (they post in November in the tests that need them).


@pytest.fixture(scope="session")
def d6_matched_template(d4_closed_template, tmp_path_factory) -> Path:
    import bar_journeys

    env = open_env(d4_closed_template, tmp_path_factory.mktemp("d6m_env"))
    try:
        ctx = d4_context(env)
        bar_journeys.walk_day5(ctx)
        bar_journeys.walk_day6(ctx)
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture(scope="session")
def d7_ledger_template(d6_matched_template, tmp_path_factory) -> Path:
    import bar_journeys

    env = open_env(d6_matched_template, tmp_path_factory.mktemp("d7_ledger_env"))
    try:
        bar_journeys.walk_day7(d4_context(env))
        env.engine.dispose()
        return Path(env.engine.url.database)
    finally:
        env.close()


@pytest.fixture
def d7_ledger_env(d7_ledger_template, tmp_path):
    env = open_env(d7_ledger_template, tmp_path)
    yield env
    close_env(env)


FUTURE_PERIODS = ("Dec 2026", "Nov 2027", "Dec 2027")


@pytest.fixture
def d6_future_env(d4_ledger_template, tmp_path):
    """An ISOLATED copy of the Day 4 ledger world with Dec 2026, Nov 2027 and Dec 2027 set open
    (the test helper `set_period_status`), for the retention releases dated in those months."""
    env = open_env(d4_ledger_template, tmp_path)
    for name in FUTURE_PERIODS:
        env.set_period_status("MCUK", name, "open")
    yield env
    close_env(env)


# --- Day 9 API driver --------------------------------------------------------------------
# The seeded world (Day 9 seed: control register, approval matrix, SoD rules, compliance
# calendar) driven as one demo user per role. Evidence and backup directories are temporary.

D9_ROLE_USERS = {
    "AP_OFFICER": "sophie.hartley",
    "AR_OFFICER": "emma.whitfield",
    "AUDITOR": "samuel.fenwick",
    "EMPLOYEE": "callum.reid",
    "FC": "richard.ashworth",
    "FD": "alison.crowther",
    "FM": "james.holloway",
    "GROUP_FD": "nicholas.ashdown",
    "HR_PAYROLL": "lauren.nicholls",
    "PROJECT_ACCOUNTANT": "hannah.doyle",
    "PROJECT_MANAGER": "michael.brennan",
    "SYS_ADMIN": "daniel.pryor",
    "TREASURY_ANALYST": "harriet.lowe",
}
D9_LOOKUP_USER = "nicholas.ashdown"  # group scope: reads ids in every company
D9_OTHER_COMPANY_FC = "stefan.kruger"  # Finance Controller of MIEG only
D9_TEXT_FILE = {"filename": "evidence.txt", "content_type": "text/plain", "text": "evidence\n"}


def d9_file_body(
    company_id: int,
    *,
    filename: str = "evidence.txt",
    content_type: str = "text/plain",
    content: bytes = b"sample evidence\n",
) -> dict:
    import base64

    return {
        "company_id": company_id,
        "filename": filename,
        "content_type": content_type,
        "content_base64": base64.b64encode(content).decode("ascii"),
    }


@pytest.fixture
def d9_dirs(tmp_path, monkeypatch):
    """Temporary evidence and backup directories (the app reads both from the environment)."""
    from app.core.config import get_settings

    evidence, backups = tmp_path / "evidence", tmp_path / "backups"
    monkeypatch.setenv("NSIMBE_EVIDENCE_DIR", str(evidence))
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(backups))
    get_settings.cache_clear()
    yield {"evidence": evidence, "backups": backups}
    get_settings.cache_clear()


class D9Api(D3Api):
    """The Day 3 driver plus Day 9 lookups and builders."""

    def period_id(self, name: str = "Oct 2026", company: int | None = None) -> int:
        company = company or self.mcuk
        periods = self.get(D9_LOOKUP_USER, "/financial-periods", company_id=company)
        return next(p["id"] for p in periods if p["name"] == name)

    def control(self, code: str, company: int | None = None) -> dict:
        items = self.get(D9_LOOKUP_USER, "/controls", company_id=company or self.mcuk)["items"]
        return next(c for c in items if c["code"] == code)

    def upload(self, user: str, company: int | None = None, **kwargs) -> dict:
        return self.post(user, "/attachments", d9_file_body(company or self.mcuk, **kwargs), 201)

    def manual_test(
        self, user: str, code: str = "KC2", *, period: str = "Oct 2026", **extra
    ) -> dict:
        body = {
            "control_id": self.control(code)["id"],
            "period_id": self.period_id(period),
            "sample_description": "Five items picked at random",
            "steps": "Compared each item with its support",
            "result": "effective",
            **extra,
        }
        return self.post(user, "/control-tests", body, 201)

    def submitted_test(self, user: str = "richard.ashworth", code: str = "KC2", **extra) -> dict:
        test = self.manual_test(user, code, **extra)
        self.post(
            user,
            f"/control-tests/{test['id']}/evidence",
            {"description": "Working paper"},
            201,
        )
        return self.post(user, f"/control-tests/{test['id']}/submit")


@pytest.fixture
def d9(d3_env, d9_dirs) -> D9Api:
    return D9Api(d3_env)
