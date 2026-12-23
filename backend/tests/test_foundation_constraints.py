from datetime import date, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    Company,
    CostCentre,
    Currency,
    Department,
    FinancialPeriod,
    Permission,
    Role,
    RolePermission,
    User,
    UserRole,
    UserSession,
)


def _currency(code="GBP", minor_units=2):
    return Currency(code=code, name="Pound", symbol="£", minor_units=minor_units)


def _company(code="MCUK", name="Marrenby Construction UK Ltd", **overrides):
    values = {
        "code": code,
        "legal_name": name,
        "short_name": "Marrenby UK",
        "country_code": "GB",
        "functional_currency_code": "GBP",
        "registration_number": "SYN-0001",
        "registered_address": "1 Example Street",
        "timezone": "Europe/London",
    }
    values.update(overrides)
    return Company(**values)


def _department(code="FIN", name="Finance", **overrides):
    return Department(code=code, name=name, **overrides)


def _user(username="ada.lovelace", email="ada@marrenby-construction.example"):
    return User(
        username=username,
        email=email,
        full_name="Ada Lovelace",
        job_title="Analyst",
        home_company_id=1,
        department_id=1,
        password_hash="x",
    )


def _period(**overrides):
    values = {
        "company_id": 1,
        "fiscal_year": 2026,
        "period_number": 1,
        "name": "Jan 2026",
        "start_date": date(2026, 1, 1),
        "end_date": date(2026, 1, 31),
        "status": "open",
    }
    values.update(overrides)
    return FinancialPeriod(**values)


@pytest.fixture
def base_rows(db_session):
    """One currency, company, department, user and role, committed."""
    db_session.add(_currency())
    db_session.flush()
    db_session.add_all([_company(), _department()])
    db_session.flush()
    db_session.add_all([_user(), Role(code="FD", name="Finance Director", description="d")])
    db_session.commit()
    return db_session


def _rejects(session, *rows):
    session.add_all(rows)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_valid_rows_are_accepted(base_rows):
    base_rows.add(_period())
    base_rows.commit()


@pytest.mark.parametrize("code", ["GB", "GBPX", "gbp", "Gbp"])
def test_currency_code_must_be_three_uppercase_characters(db_session, code):
    _rejects(db_session, _currency(code=code))


@pytest.mark.parametrize("minor_units", [-1, 5])
def test_currency_minor_units_range(db_session, minor_units):
    _rejects(db_session, _currency(minor_units=minor_units))


@pytest.mark.parametrize("minor_units", [0, 4])
def test_currency_minor_units_bounds_accepted(db_session, minor_units):
    db_session.add(_currency(minor_units=minor_units))
    db_session.commit()


@pytest.mark.parametrize("month", [0, 13])
def test_company_fiscal_year_start_month_range(base_rows, month):
    _rejects(base_rows, _company(code="X", name="X Ltd", fiscal_year_start_month=month))


def test_company_code_and_legal_name_unique(base_rows):
    _rejects(base_rows, _company(name="Other Ltd"))
    _rejects(base_rows, _company(code="OTHER"))


def test_company_functional_currency_must_exist(base_rows):
    _rejects(base_rows, _company(code="X", name="X Ltd", functional_currency_code="ZZZ"))


@pytest.mark.parametrize("period_number", [0, 13])
def test_period_number_range(base_rows, period_number):
    _rejects(base_rows, _period(period_number=period_number))


def test_period_end_date_not_before_start_date(base_rows):
    _rejects(base_rows, _period(start_date=date(2026, 2, 1), end_date=date(2026, 1, 31)))


def test_period_end_date_equal_to_start_date_accepted(base_rows):
    base_rows.add(_period(start_date=date(2026, 1, 1), end_date=date(2026, 1, 1)))
    base_rows.commit()


def test_period_status_enum(base_rows):
    _rejects(base_rows, _period(status="pending"))


def test_period_unique_per_company_year_number(base_rows):
    base_rows.add(_period())
    base_rows.commit()
    _rejects(base_rows, _period(name="Duplicate"))


def test_period_company_must_exist(base_rows):
    _rejects(base_rows, _period(company_id=999))


def test_department_cannot_be_its_own_parent(base_rows):
    _rejects(base_rows, _department(code="X", name="X", id=50, parent_department_id=50))


def test_department_parent_must_exist(base_rows):
    _rejects(base_rows, _department(code="X", name="X", parent_department_id=999))


def test_department_code_and_name_unique(base_rows):
    _rejects(base_rows, _department(name="Other"))
    _rejects(base_rows, _department(code="OTHER"))


def test_cost_centre_company_must_exist(base_rows):
    _rejects(
        base_rows,
        CostCentre(code="X-FIN-100", name="Finance", company_id=999, department_id=1),
    )


def test_cost_centre_department_and_owner_must_exist(base_rows):
    _rejects(
        base_rows,
        CostCentre(code="X-FIN-100", name="Finance", company_id=1, department_id=999),
    )
    _rejects(
        base_rows,
        CostCentre(
            code="X-FIN-100", name="Finance", company_id=1, department_id=1, owner_user_id=999
        ),
    )


def test_cost_centre_code_unique(base_rows):
    base_rows.add(CostCentre(code="MCUK-FIN-100", name="Finance", company_id=1, department_id=1))
    base_rows.commit()
    _rejects(
        base_rows,
        CostCentre(code="MCUK-FIN-100", name="Again", company_id=1, department_id=1),
    )


def test_user_username_and_email_unique(base_rows):
    _rejects(base_rows, _user(email="other@marrenby-construction.example"))
    _rejects(base_rows, _user(username="other.person"))


def test_user_home_company_and_department_must_exist(base_rows):
    user = _user(username="a.b", email="a.b@marrenby-construction.example")
    user.home_company_id = 999
    _rejects(base_rows, user)


def test_user_role_duplicate_with_company_rejected(base_rows):
    base_rows.add(UserRole(user_id=1, role_id=1, company_id=1, valid_from=date(2026, 1, 1)))
    base_rows.commit()
    _rejects(base_rows, UserRole(user_id=1, role_id=1, company_id=1, valid_from=date(2026, 2, 1)))


def test_user_role_duplicate_group_scope_rejected(base_rows):
    """NULL company_id defeats a plain UNIQUE; the partial unique index must catch it."""
    base_rows.add(UserRole(user_id=1, role_id=1, company_id=None, valid_from=date(2026, 1, 1)))
    base_rows.commit()
    _rejects(
        base_rows,
        UserRole(user_id=1, role_id=1, company_id=None, valid_from=date(2026, 2, 1)),
    )


def test_user_role_group_scope_and_company_scope_may_coexist(base_rows):
    base_rows.add_all(
        [
            UserRole(user_id=1, role_id=1, company_id=None, valid_from=date(2026, 1, 1)),
            UserRole(user_id=1, role_id=1, company_id=1, valid_from=date(2026, 1, 1)),
        ]
    )
    base_rows.commit()


def test_user_role_valid_to_not_before_valid_from(base_rows):
    _rejects(
        base_rows,
        UserRole(
            user_id=1,
            role_id=1,
            company_id=1,
            valid_from=date(2026, 2, 1),
            valid_to=date(2026, 1, 1),
        ),
    )


def test_user_role_foreign_keys(base_rows):
    _rejects(base_rows, UserRole(user_id=999, role_id=1, company_id=1, valid_from=date(2026, 1, 1)))
    _rejects(base_rows, UserRole(user_id=1, role_id=999, company_id=1, valid_from=date(2026, 1, 1)))
    _rejects(base_rows, UserRole(user_id=1, role_id=1, company_id=999, valid_from=date(2026, 1, 1)))


def test_role_and_permission_codes_unique(base_rows):
    _rejects(base_rows, Role(code="FD", name="Other", description="d"))
    _rejects(base_rows, Role(code="OTHER", name="Finance Director", description="d"))
    base_rows.add(Permission(code="companies.read", module="org", description="d"))
    base_rows.commit()
    _rejects(base_rows, Permission(code="companies.read", module="org", description="d"))


def test_role_permission_pair_unique_and_fk_enforced(base_rows):
    base_rows.add(Permission(code="companies.read", module="org", description="d"))
    base_rows.commit()
    base_rows.add(RolePermission(role_id=1, permission_id=1))
    base_rows.commit()
    _rejects(base_rows, RolePermission(role_id=1, permission_id=1))
    _rejects(base_rows, RolePermission(role_id=1, permission_id=999))


def test_session_token_hash_unique_and_user_must_exist(base_rows):
    expires = datetime(2026, 1, 1)
    base_rows.add(UserSession(token_hash="a" * 64, user_id=1, expires_at=expires))
    base_rows.commit()
    _rejects(base_rows, UserSession(token_hash="a" * 64, user_id=1, expires_at=expires))
    _rejects(base_rows, UserSession(token_hash="b" * 64, user_id=999, expires_at=expires))
