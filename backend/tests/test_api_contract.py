from datetime import date

import pytest
from api_factories import (
    DAY3_ROUTES,
    DAY4_ROUTES,
    DAY5_ROUTES,
    DAY6_ROUTES,
    DAY7_ROUTES,
    DAY8_ROUTES,
    DAY9_ROUTES,
    DEMO_DATE,
    login_as,
    populate,
)
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.main import create_app
from app.models import SystemSetting

API = "/api/v1"
ME_KEYS = {
    "user", "roles", "permissions", "has_group_scope", "accessible_company_ids",
    "permissions_by_company",
}  # fmt: skip
CURRENCY_KEYS = {"code", "name", "symbol", "minor_units"}
PERIOD_KEYS = {
    "id", "company_id", "fiscal_year", "period_number", "name", "start_date", "end_date", "status"
}  # fmt: skip
COMPANY_KEYS = {
    "id", "code", "legal_name", "short_name", "country_code", "country_name",
    "functional_currency", "registration_number", "registered_address", "timezone",
    "fiscal_year_start_month", "current_period",
}  # fmt: skip
CONTRACT_PATHS = {
    f"{API}/health": "get",
    f"{API}/auth/login": "post",
    f"{API}/auth/logout": "post",
    f"{API}/auth/me": "get",
    f"{API}/companies": "get",
    f"{API}/companies/{{company_id}}": "get",
    f"{API}/companies/{{company_id}}/cost-centres": "get",
    f"{API}/departments": "get",
    f"{API}/financial-periods": "get",
    f"{API}/currencies": "get",
    f"{API}/users": "get",
    f"{API}/roles": "get",
}
PUBLIC_PATHS = {f"{API}/health", f"{API}/auth/login"}


@pytest.fixture
def world(db_session):
    return populate(db_session)


def _api_routes():
    paths = create_app().openapi()["paths"]
    return [(method.upper(), path) for path, ops in paths.items() for method in ops]


def _protected_routes():
    return [(m, p) for m, p in _api_routes() if p not in PUBLIC_PATHS]


@pytest.mark.parametrize(("method", "path"), _protected_routes())
def test_every_protected_endpoint_requires_a_session(client, world, method, path):
    url = path.replace("{company_id}", str(world.companies["MCUK"]))
    response = client.request(method, url)
    assert response.status_code == 401
    assert response.json() == {
        "detail": {"code": "not_authenticated", "message": "Authentication is required."}
    }


def test_protected_route_list_covers_the_contract():
    day1 = {
        (method.upper(), path)
        for path, method in CONTRACT_PATHS.items()
        if path not in PUBLIC_PATHS
    }
    journal = f"{API}/journals/{{journal_id}}"
    day2 = {
        ("GET", f"{API}/accounts"),
        ("GET", f"{API}/projects"),
        ("GET", f"{API}/journals"),
        ("POST", f"{API}/journals"),
        ("GET", journal),
        ("PUT", journal),
        ("POST", f"{journal}/submit"),
        ("POST", f"{journal}/approve"),
        ("POST", f"{journal}/reject"),
        ("POST", f"{journal}/post"),
        ("POST", f"{journal}/reverse"),
        ("GET", f"{API}/ledger"),
        ("GET", f"{API}/trial-balance"),
    }
    day3 = {(method, f"{API}{path}") for method, path in DAY3_ROUTES}
    day4 = {(method, f"{API}{path}") for method, path in DAY4_ROUTES}
    day5 = {(method, f"{API}{path}") for method, path in DAY5_ROUTES}
    day6 = {(method, f"{API}{path}") for method, path in DAY6_ROUTES}
    day7 = {(method, f"{API}{path}") for method, path in DAY7_ROUTES}
    day8 = {(method, f"{API}{path}") for method, path in DAY8_ROUTES}
    day9 = {(method, f"{API}{path}") for method, path in DAY9_ROUTES}
    assert len(day1) == 10 and len(day2) == 13 and len(day3) == 75 and len(day4) == 34
    assert len(day5) == 28 and len(day6) == 33 and len(day7) == 47
    assert len(day8) == 39 and len(day9) == 38
    assert set(_protected_routes()) == (
        day1 | day2 | day3 | day4 | day5 | day6 | day7 | day8 | day9
    )


def test_openapi_lists_every_contract_path_with_response_models(client):
    schema = client.get("/openapi.json").json()
    for path, method in CONTRACT_PATHS.items():
        operation = schema["paths"][path][method]
        assert operation["summary"]
        assert operation["description"]
        success = [code for code in operation["responses"] if code.startswith("2")]
        assert success
        if method == "get":
            assert "schema" in operation["responses"]["200"]["content"]["application/json"]


def test_health_reports_settings_and_synthetic_classification(client, world):
    body = client.get(f"{API}/health").json()
    assert body == {
        "status": "ok",
        "database": "ok",
        "migration_revision": "0009_day9_audit_controls_close",
        "seed_version": "test-seed-1",
        "demo_date": DEMO_DATE.isoformat(),
        "data_classification": "synthetic",
    }


def test_health_nulls_when_settings_absent(client):
    body = client.get(f"{API}/health").json()
    assert body["seed_version"] is None
    assert body["demo_date"] is None
    assert body["data_classification"] == "synthetic"


def test_health_503_when_database_unreachable():
    class BrokenSession(Session):
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("unreachable"))

    application = create_app()
    application.dependency_overrides[get_db] = lambda: BrokenSession()
    response = TestClient(application).get(f"{API}/health")
    assert response.status_code == 503
    assert response.json()["database"] == "unreachable"
    assert response.json()["status"] == "error"


def test_response_shapes_match_the_contract(client, world):
    login_as(client, "group.fd")
    me = client.get(f"{API}/auth/me").json()
    assert set(me) == ME_KEYS
    assert set(me["user"]) == {
        "id", "username", "full_name", "email", "job_title", "home_company", "department"
    }  # fmt: skip
    assert set(me["user"]["home_company"]) == {"id", "code", "short_name"}
    assert set(me["user"]["department"]) == {"code", "name"}
    assert set(me["roles"][0]) == {"role_code", "role_name", "company"}
    assert me["roles"][0]["company"] is None

    companies = client.get(f"{API}/companies").json()
    assert [c["code"] for c in companies] == ["MCUK", "MIEG", "MPME"]
    assert all(set(c) == COMPANY_KEYS for c in companies)
    assert all(set(c["functional_currency"]) == CURRENCY_KEYS for c in companies)
    assert set(companies[0]["current_period"]) == PERIOD_KEYS
    assert [c["country_name"] for c in companies] == [
        "United Kingdom", "Germany", "United Arab Emirates"
    ]  # fmt: skip
    one = client.get(f"{API}/companies/{companies[1]['id']}").json()
    assert one == companies[1]

    mcuk = world.companies["MCUK"]
    centres = client.get(f"{API}/companies/{mcuk}/cost-centres").json()
    assert [c["code"] for c in centres] == ["MCUK-FIN-100", "MCUK-OPS-100"]
    assert set(centres[0]) == {
        "id",
        "code",
        "name",
        "company_id",
        "department",
        "owner",
        "is_active",
    }
    assert set(centres[0]["department"]) == {"id", "code", "name"}
    assert set(centres[0]["owner"]) == {"id", "full_name", "job_title"}
    assert centres[0]["owner"]["id"] == world.users["mcuk.fc"]
    assert centres[1]["owner"] is None

    departments = client.get(f"{API}/departments").json()
    assert [d["code"] for d in departments] == ["EXE", "FIN", "OPS", "PM"]
    assert set(departments[0]) == {"id", "code", "name", "description", "parent", "cost_centres"}
    assert departments[0]["parent"] is None
    assert set(departments[1]["parent"]) == {"id", "code", "name"}
    assert departments[1]["parent"]["code"] == "EXE"
    assert set(departments[1]["cost_centres"][0]) == {"id", "code", "name", "company_id"}
    assert len(departments[1]["cost_centres"]) == 2
    only_mieg = client.get(f"{API}/departments", params={"company_id": companies[1]["id"]}).json()
    assert [cc["code"] for d in only_mieg for cc in d["cost_centres"]] == ["MIEG-FIN-100"]

    periods = client.get(f"{API}/financial-periods", params={"company_id": mcuk}).json()
    assert len(periods) == 13
    assert all(set(p) == PERIOD_KEYS for p in periods)
    assert [p["start_date"] for p in periods] == sorted(p["start_date"] for p in periods)
    only_2025 = client.get(
        f"{API}/financial-periods", params={"company_id": mcuk, "fiscal_year": 2025}
    ).json()
    assert [p["name"] for p in only_2025] == ["Dec 2025"]

    currencies = client.get(f"{API}/currencies").json()
    assert [c["code"] for c in currencies] == ["AED", "EUR", "GBP", "USD"]
    # Day 5 adds `functional_for`: the accessible companies that use the currency as functional.
    assert all(set(c) == CURRENCY_KEYS | {"functional_for"} for c in currencies)
    by_code = {c["code"]: c["functional_for"] for c in currencies}
    assert [f["code"] for f in by_code["GBP"]] == ["MCUK"]
    assert [f["code"] for f in by_code["EUR"]] == ["MIEG"]
    assert [f["code"] for f in by_code["AED"]] == ["MPME"] and by_code["USD"] == []

    users = client.get(f"{API}/users").json()
    assert len(users) == 13
    assert set(users[0]) == {
        "id", "username", "full_name", "email", "job_title", "home_company", "department",
        "roles", "is_active", "last_login_at",
    }  # fmt: skip
    with_roles = next(u for u in users if u["roles"])
    assert set(with_roles["roles"][0]) == {"role_code", "role_name", "company_code"}

    roles = client.get(f"{API}/roles").json()
    assert len(roles) == 14
    assert set(roles[0]) == {
        "code", "name", "description", "allows_group_scope", "permissions", "user_count"
    }  # fmt: skip
    fc = next(r for r in roles if r["code"] == "FC")
    assert fc["permissions"] == [
        "companies.read", "currencies.read", "org.read", "periods.read", "roles.read", "users.read"
    ]  # fmt: skip
    assert fc["user_count"] == 2  # mcuk.fc and inactive.user; expired and NULL-company FCs excluded
    assert next(r for r in roles if r["code"] == "GROUP_FD")["allows_group_scope"] is True


@pytest.mark.parametrize(
    ("demo_date", "expected"),
    [
        (date(2026, 11, 16), "Nov 2026"),
        (date(2026, 3, 1), "Mar 2026"),
        (date(2026, 12, 5), None),  # Dec 2026 exists but is still 'future'
        (date(2025, 12, 15), None),  # Dec 2025 is closed, not open
        (date(2031, 1, 1), None),  # no period contains the date
    ],
)
def test_current_period_follows_the_demo_date(client, db_session, world, demo_date, expected):
    setting = db_session.scalar(select(SystemSetting).where(SystemSetting.key == "demo.date"))
    setting.value = demo_date.isoformat()
    db_session.commit()
    login_as(client, "mcuk.fc")
    company = client.get(f"{API}/companies/{world.companies['MCUK']}").json()
    if expected is None:
        assert company["current_period"] is None
    else:
        assert company["current_period"]["name"] == expected
        assert company["current_period"]["status"] == "open"


def test_current_period_falls_back_to_configured_demo_date(client, db_session, world):
    db_session.delete(
        db_session.scalar(select(SystemSetting).where(SystemSetting.key == "demo.date"))
    )
    db_session.commit()
    login_as(client, "mcuk.fc")
    company = client.get(f"{API}/companies/{world.companies['MCUK']}").json()
    assert company["current_period"]["name"] == "Nov 2026"


def test_financial_periods_requires_company_id(client, world):
    login_as(client, "mcuk.fc")
    assert client.get(f"{API}/financial-periods").status_code == 422
