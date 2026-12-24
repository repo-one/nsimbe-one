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
