"""AC8 permission acceptance test (Day 9): every state-changing route of the app, every role.

Per-company permissions are checked INSIDE the services (there is no route-level metadata), so the
declared table `d9_routes.ROUTE_PERMISSIONS` holds every non-GET route of the app (Days 1-9) -> the
permission(s) it needs (any one of them), or "public" / "any authenticated", and whether the route
is approve-type (`sod=True`). This file proves and probes it:

1. coverage: the table covers EVERY non-GET route in `docs/api/openapi.json`, nothing more (a new
   route fails the test until it is declared);
2. every permission the table names exists and is held by at least one role;
3. every Day 9 route (reads included): each of the 13 roles that holds NONE of the route's
   permissions is refused with 403 (404 under company isolation) and no row changes: row counts of
   every table and a full-row fingerprint of the Day 9 workflow tables, before and after;
4. every Days 1-8 non-GET route: one probe as the strongest seeded role that LACKS the declared
   permission (the role holding the most other permissions), against a real row of a company the
   caller can see, with a body that passes validation (generated from the route's request schema in
   the OpenAPI document, plus the real references each route needs): 403 `forbidden`, and no row
   changes anywhere (row counts and a hash of every row of every table). The two routes with no
   permission to lack (login, logout) are listed with their reason;
5. the Day 9 approve-type routes refuse the preparer with 403 `segregation_of_duties` (control test
   sign-off and return by the tester, finding close by the owner, reopening by the user who closed):
   the same rule for every approve route of Days 2-8 is `test_d9_permission_sod.py`.

Roles come from the seeded demo users (one per role, MCUK); which roles hold a permission is read
from the seeded grants, not from this file.
"""

import hashlib
import json
import re
from pathlib import Path

import api_factories
import pytest
import test_api_ap as t_ap
import test_api_bank_bsr as t_bsr
import test_api_expenses as t_exp
import test_api_fx as t_fx
import test_api_requisitions as t_req
import test_api_treasury as t_tr
from api_factories import D9_ROLE_USERS, D8Api, D9Api
from bar_journeys import api as bj_api
from d9_routes import (
    ANY,
    NOT_SOD,
    PUBLIC,
    READ_PERMISSIONS,
    ROUTE_PERMISSIONS,
    Needs,
    codes_of,
    sod_routes,
)
from sqlalchemy import text
from test_api_d9_close import mark_closed_by

from app.core.config import get_settings
from app.engines.access.matrix import role_permission_matrix

OPENAPI = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"
API_PREFIX = "/api/v1"

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d5_ledger_template = api_factories.d5_ledger_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template

FC, FD, FM = D9_ROLE_USERS["FC"], D9_ROLE_USERS["FD"], D9_ROLE_USERS["FM"]
AUDITOR, ADMIN = D9_ROLE_USERS["AUDITOR"], D9_ROLE_USERS["SYS_ADMIN"]


def declared_permissions() -> set[str]:
    return {
        code
        for need in [*ROUTE_PERMISSIONS.values(), *READ_PERMISSIONS.values()]
        for code in codes_of(need)
    }


def openapi_operations(*, methods: set[str] | None = None) -> set[tuple[str, str]]:
    spec = json.loads(OPENAPI.read_text(encoding="utf-8"))
    return {
        (method.upper(), path.removeprefix(API_PREFIX))
        for path, item in spec["paths"].items()
        for method in item
        if methods is None or method.upper() in methods
    }


# --- 1. coverage ------------------------------------------------------------------------------


def test_the_table_covers_every_state_changing_route_in_the_openapi_document():
    actual = {(m, p) for m, p in openapi_operations() if m != "GET"}
    declared = set(ROUTE_PERMISSIONS)
    assert actual - declared == set(), (
        f"routes missing from the permission table: {actual - declared}"
    )
    assert declared - actual == set(), f"table routes the app does not have: {declared - actual}"
    assert len(actual) == 176  # 157 of Days 1-8 and 19 of Day 9


def test_the_day_9_table_matches_the_day_9_route_set():
    day9 = {(m, p) for m, p in api_factories.DAY9_ROUTES}
    declared = {key for key in ROUTE_PERMISSIONS if key in day9} | set(READ_PERMISSIONS)
    assert declared == day9
    assert len(day9) == 38


def test_every_non_get_route_has_a_declared_requirement():
    for route, need in ROUTE_PERMISSIONS.items():
        assert need in (PUBLIC, ANY) or (isinstance(need, Needs) and need.codes), route
    public = [r for r, n in ROUTE_PERMISSIONS.items() if n == PUBLIC]
    assert public == [("POST", "/auth/login")]


# --- 2. the permissions exist and are held ----------------------------------------------------


@pytest.fixture(scope="module")
def world(d3_template, tmp_path_factory):
    monkeypatch = pytest.MonkeyPatch()
    base = tmp_path_factory.mktemp("d9_matrix")
    monkeypatch.setenv("NSIMBE_EVIDENCE_DIR", str(base / "evidence"))
    monkeypatch.setenv("NSIMBE_BACKUP_DIR", str(base / "backups"))
    get_settings.cache_clear()
    env = api_factories.open_env(d3_template, base)
    driver = D9Api(env)
    for username in D9_ROLE_USERS.values():
        driver.c(username)  # sign every demo user in once
    yield driver
    api_factories.close_env(env)
    get_settings.cache_clear()
    monkeypatch.undo()


@pytest.fixture(scope="module")
def grants(world) -> dict[str, frozenset[str]]:
    with world.env.session() as db:
        return role_permission_matrix(db).grants


def test_every_declared_permission_exists_and_some_role_holds_it(world, grants):
    with world.env.session() as db:
        catalogue = {row[0] for row in db.execute(text("SELECT code FROM permissions"))}
    named = declared_permissions()
    assert named <= catalogue, sorted(named - catalogue)
    held = set().union(*grants.values())
    assert named <= held, sorted(named - held)
    assert sorted(grants) == sorted(D9_ROLE_USERS)


# --- 3. the Day 9 routes refuse every role that lacks the permission --------------------------

WORKFLOW_TABLES = (
    "control_tests",
    "control_signoffs",
    "control_evidence",
    "attachments",
    "period_close_attempts",
    "period_close_signoffs",
    "financial_periods",
    "audit_findings",
    "audit_actions",
    "audit_evidence",
    "compliance_calendar",
    "backup_history",
)


def tables(env) -> list[str]:
    with env.session() as db:
        return [
            row[0]
            for row in db.execute(
                text(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name"
                )
            )
        ]


def snapshot(env) -> tuple[dict[str, int], str]:
    """Row count of every table, and a hash of every row of the Day 9 workflow tables."""
    with env.session() as db:
        counts = {
            name: db.execute(text(f'SELECT COUNT(*) FROM "{name}"')).scalar()
            for name in tables(env)
        }
        digest = hashlib.sha256()
        for name in WORKFLOW_TABLES:
            for row in db.execute(text(f'SELECT * FROM "{name}" ORDER BY id')):
                digest.update(repr(tuple(row)).encode())
    return counts, digest.hexdigest()


@pytest.fixture(scope="module")
def state(world) -> dict:
    """One live record of every kind, so a refusal is the permission's and not a 404's."""
    mcuk = world.mcuk
    test = world.manual_test(FC)
    finding = world.post(
        AUDITOR,
        "/audit-findings",
        {
            "company_id": mcuk,
            "title": "Matrix probe finding",
            "severity": "low",
            "description": "A finding to probe permissions.",
            "recommendation": "None.",
            "owner_user_id": world.env.user_ids[FC],
        },
        201,
    )
    finding = world.post(
        FC,
        f"/audit-findings/{finding['id']}/actions",
        {
            "description": "Probe action",
            "owner_user_id": world.env.user_ids[FM],
            "due_date": "2026-12-31",
        },
        201,
    )
    items = world.get(FC, "/compliance-calendar", company_id=mcuk)["items"]
    item = next(i for i in items if i["allowed_actions"] == ["complete"])
    return {
        "company_id": mcuk,
        "period_id": world.period_id(),
        "control_id": world.control("KC2")["id"],
        "test_id": test["id"],
        "attachment_id": world.upload(FC)["id"],
        "finding_id": finding["id"],
        "action_id": finding["actions"][0]["id"],
        "item_id": item["id"],
        "backup_id": world.post(ADMIN, "/backups", None, 201)["id"],
        "attempt_id": world.post(
            FC,
            "/period-close/attempts",
            {"company_id": mcuk, "period_id": world.period_id()},
            201,
        )["attempt"]["id"],
    }


def probe(s: dict, method: str, template: str) -> tuple[str, dict | None, dict]:
    """(path, json body, query params) of a request that is valid for an authorised caller."""
    path = template.format(
        attempt_id=s["attempt_id"],
        period_id=s["period_id"],
        control_id=s["control_id"],
        test_id=s["test_id"],
        attachment_id=s["attachment_id"],
        finding_id=s["finding_id"],
        action_id=s["action_id"],
        item_id=s["item_id"],
        backup_id=s["backup_id"],
    )
    company = {"company_id": s["company_id"]}
    file_body = api_factories.d9_file_body(s["company_id"])
    posts = {
        "/period-close/attempts": (company | {"period_id": s["period_id"]}, {}),
        "/periods/{period_id}/reopen": ({"reason": "Probe reopen"}, {}),
        "/control-tests": (
            {"control_id": s["control_id"], "period_id": s["period_id"], "result": "effective"},
            {},
        ),
        "/control-tests/{test_id}/evidence": ({"description": "Probe note"}, {}),
        "/control-tests/{test_id}/submit": (None, {}),
        "/control-tests/{test_id}/signoff": ({}, {}),
        "/control-tests/{test_id}/return": ({"reason": "Probe return"}, {}),
        "/attachments": (file_body, {}),
        "/audit-findings": (
            {
                "company_id": s["company_id"],
                "title": "Probe",
                "severity": "low",
                "description": "Probe.",
                "recommendation": "Probe.",
                "owner_user_id": 1,
            },
            {},
        ),
        "/audit-findings/{finding_id}/actions": (
            {"description": "Probe", "owner_user_id": 1, "due_date": "2026-12-31"},
            {},
        ),
        "/audit-actions/{action_id}/complete": ({"note": "Probe"}, {}),
        "/audit-findings/{finding_id}/evidence": ({"attachment_id": s["attachment_id"]}, {}),
        "/audit-findings/{finding_id}/respond": (None, {}),
        "/audit-findings/{finding_id}/remediate": (None, {}),
        "/audit-findings/{finding_id}/close": ({"comment": "Probe"}, {}),
        "/compliance-calendar/{item_id}/complete": ({"reference": "PROBE"}, {}),
        "/backups": (None, {}),
        "/backups/{backup_id}/verify": (None, {}),
    }
    if method == "POST" or method == "PUT":
        body, params = posts.get(template, (None, {}))
        if template == "/control-tests/{test_id}" and method == "PUT":
            body = {"steps": "Probe edit"}
        return path, body, params
    gets = {
        "/period-close": company | {"period_id": s["period_id"]},
        "/controls": company,
        "/control-tests": company,
        "/audit-findings": company,
        "/compliance-calendar": company,
        "/access/users": company,
        "/access/sod-conflicts": company,
        "/approval-matrix": company,
        "/audit-trail": {"entity_type": "control_test", "entity_id": str(s["test_id"])},
        "/audit-logs": {},
        "/audit-logs/export": {},
    }
    return path, None, gets.get(template, {})


DAY9_ROUTE_LIST = sorted(
    [
        *((m, p) for m, p in ROUTE_PERMISSIONS if (m, p) in api_factories.DAY9_ROUTES),
        *READ_PERMISSIONS,
    ]
)
DAY9_NEEDS = {
    **{k: v for k, v in ROUTE_PERMISSIONS.items() if k in api_factories.DAY9_ROUTES},
    **READ_PERMISSIONS,
}


@pytest.mark.parametrize(("method", "template"), DAY9_ROUTE_LIST, ids=lambda v: str(v))
def test_every_role_without_the_permission_is_refused_and_nothing_changes(
    world, grants, state, method, template
):
    needed = set(codes_of(DAY9_NEEDS[(method, template)]))
    refused_roles = [role for role in sorted(D9_ROLE_USERS) if not grants[role] & needed]
    assert refused_roles, "every route is refused to somebody"
    path, body, params = probe(state, method, template)
    for role in refused_roles:
        before = snapshot(world.env)
        response = world.call(D9_ROLE_USERS[role], method, path, body, **params)
        assert response.status_code in (403, 404), (role, method, template, response.text)
        if response.status_code == 403:
            assert response.json()["detail"]["code"] == "forbidden", (role, method, template)
        assert snapshot(world.env) == before, (role, method, template)


@pytest.mark.parametrize(("method", "template"), DAY9_ROUTE_LIST, ids=lambda v: str(v))
def test_an_anonymous_caller_is_refused_with_401(world, state, method, template):
    path, body, params = probe(state, method, template)
    before = snapshot(world.env)
    response = world.env.client().request(
        method, f"/api/v1{path}", json=body, params=params or None
    )
    assert response.status_code == 401, (method, template)
    assert snapshot(world.env) == before


COMPANY_READS = [
    ("GET", "/period-close"),
    ("GET", "/controls"),
    ("GET", "/control-tests"),
    ("GET", "/audit-findings"),
    ("GET", "/compliance-calendar"),
    ("GET", "/access/users"),
    ("GET", "/access/sod-conflicts"),
    ("GET", "/approval-matrix"),
]


@pytest.mark.parametrize(("method", "template"), COMPANY_READS, ids=lambda v: str(v))
def test_a_company_the_caller_cannot_access_is_a_404_not_a_403(world, state, method, template):
    """Company isolation: the MIEG-only finance controller asking about MCUK gets 404."""
    path, body, params = probe(state, method, template)
    response = world.call(api_factories.D9_OTHER_COMPANY_FC, method, path, body, **params)
    assert response.status_code == 404, (method, template, response.text)


# --- 4. the Day 9 approve-type routes refuse the preparer -------------------------------------


def test_the_tester_cannot_sign_off_their_own_control_test(world):
    test = world.submitted_test(FC)
    before = snapshot(world.env)
    response = world.call(FC, "POST", f"/control-tests/{test['id']}/signoff", {})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    assert snapshot(world.env) == before
    response = world.call(FC, "POST", f"/control-tests/{test['id']}/return", {"reason": "Self"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    assert snapshot(world.env) == before


def test_the_owner_of_a_finding_cannot_close_it_even_holding_findings_close(world):
    owner = FM  # holds findings.respond; given the auditor role as a test setup
    api_factories.add_role(world.env, owner, "AUDITOR", None)
    finding = world.post(
        AUDITOR,
        "/audit-findings",
        {
            "company_id": world.mcuk,
            "title": "Owner closes own finding",
            "severity": "low",
            "description": "Probe.",
            "recommendation": "Probe.",
            "owner_user_id": world.env.user_ids[owner],
        },
        201,
    )
    finding = world.post(
        owner,
        f"/audit-findings/{finding['id']}/actions",
        {
            "description": "Fix",
            "owner_user_id": world.env.user_ids[owner],
            "due_date": "2026-12-31",
        },
        201,
    )
    world.post(owner, f"/audit-findings/{finding['id']}/respond")
    world.post(owner, f"/audit-actions/{finding['actions'][0]['id']}/complete", {"note": "Done"})
    world.post(owner, f"/audit-findings/{finding['id']}/remediate")
    before = snapshot(world.env)
    response = world.call(
        owner, "POST", f"/audit-findings/{finding['id']}/close", {"comment": "ok"}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    assert snapshot(world.env) == before


def test_the_user_who_closed_a_period_cannot_reopen_it(world):
    mark_closed_by(world, FD)
    before = snapshot(world.env)
    response = world.call(
        FD, "POST", f"/periods/{world.period_id()}/reopen", {"reason": "Reopen what I closed"}
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "segregation_of_duties"
    assert snapshot(world.env) == before


# The Day 9 approve-type routes this file exercises (the flag lives in `d9_routes`).
D9_SOD_EXERCISED = {
    ("POST", "/control-tests/{test_id}/signoff"),
    ("POST", "/control-tests/{test_id}/return"),
    ("POST", "/audit-findings/{finding_id}/close"),
    ("POST", "/periods/{period_id}/reopen"),
}


def test_every_flagged_day_9_route_is_exercised_here():
    flagged = {key for key in sod_routes() if key in api_factories.DAY9_ROUTES}
    assert flagged == D9_SOD_EXERCISED, {
        "flagged but not exercised": sorted(flagged - D9_SOD_EXERCISED),
        "exercised but not flagged": sorted(D9_SOD_EXERCISED - flagged),
    }
    assert not D9_SOD_EXERCISED & set(NOT_SOD)


# --- 5. Days 1-8: every non-GET route, the strongest role that lacks the permission --------------

NOT_PROBED: dict[tuple[str, str], str] = {
    ("POST", "/auth/login"): (
        "public: there is no permission to lack (the credential check is test_auth_*.py)"
    ),
    ("POST", "/auth/logout"): (
        "any authenticated user may sign themselves out: no role lacks the requirement"
    ),
}
DAY1_8 = sorted(
    key
    for key in ROUTE_PERMISSIONS
    if key not in api_factories.DAY9_ROUTES and key not in NOT_PROBED
)

# (path segment before the parameter, parameter) -> table. A route's real target is a row of it.
TABLES = {
    ("journals", "journal_id"): "journal_headers",
    ("suppliers", "supplier_id"): "suppliers",
    ("customers", "customer_id"): "customers",
    ("contractors", "contractor_id"): "contractors",
    ("contractor-assignments", "assignment_id"): "contractor_assignments",
    ("timesheets", "timesheet_id"): "timesheets",
    ("purchase-orders", "po_id"): "purchase_orders",
    ("supplier-invoices", "invoice_id"): "supplier_invoices",
    ("supplier-credit-notes", "note_id"): "supplier_credit_notes",
    ("payment-batches", "batch_id"): "payment_batches",
    ("customer-invoices", "invoice_id"): "customer_invoices",
    ("customer-receipts", "receipt_id"): "customer_receipts",
    ("bank-accounts", "account_id"): "bank_accounts",
    ("statement-mappings", "mapping_id"): "statement_import_mappings",
    ("reconciliations", "reconciliation_id"): "reconciliation_sessions",
    ("exceptions", "exception_id"): "reconciliation_exceptions",
    ("matches", "match_id"): "reconciliation_matches",
    ("adjustments", "adjustment_id"): "reconciliation_adjustments",
    ("suspense-items", "item_id"): "suspense_items",
    ("balance-sheet-reconciliations", "record_id"): "balance_sheet_reconciliations",
    ("fx-revaluations", "revaluation_id"): "fx_revaluations",
    ("fx-transactions", "transaction_id"): "fx_transactions",
    ("intercompany-transactions", "record_id"): "intercompany_transactions",
    ("contracts", "contract_id"): "contracts",
    ("milestones", "milestone_id"): "contract_milestones",
    ("projects", "project_id"): "projects",
    ("project-budgets", "budget_id"): "project_budgets",
    ("project-take-ons", "take_on_id"): "project_take_ons",
    ("project-variations", "variation_id"): "project_variations",
    ("project-forecasts", "forecast_id"): "project_forecasts",
    ("work-in-progress", "wip_id"): "work_in_progress",
    ("retention-releases", "release_id"): "project_retention",
    ("employees", "employee_id"): "employees",
    ("payroll-runs", "run_id"): "payroll_runs",
    ("expense-claims", "claim_id"): "expense_reports",
    ("expense-reimbursements", "batch_id"): "expense_reimbursement_batches",
    ("purchase-requisitions", "requisition_id"): "purchase_requisitions",
    ("management-accounts", "pack_id"): "management_accounts",
    ("budgets", "budget_id"): "budgets",
    ("forecasts", "version_id"): "forecast_versions",
    ("forecast-scenarios", "scenario_id"): "forecast_scenarios",
}
# Child rows are addressed under their parent: the child's parent column picks the parent's id.
PARENT_COLUMN = {
    "exception_id": ("session_id", "reconciliation_id"),
    "match_id": ("session_id", "reconciliation_id"),
    "adjustment_id": ("session_id", "reconciliation_id"),
    "milestone_id": ("contract_id", "contract_id"),
}
QUERY = {"as_at": "2026-10-31"}


def spec_of() -> dict:
    return json.loads(OPENAPI.read_text(encoding="utf-8"))


def _node(spec: dict, node: dict) -> dict:
    while "$ref" in node:
        node = spec["components"]["schemas"][node["$ref"].split("/")[-1]]
    return node


def from_pattern(pattern: str) -> str:
    """The shortest string a (simple) regular expression accepts: first choice, minimum repeats."""
    from re import _constants as c
    from re import _parser

    def walk(items) -> str:
        out = []
        for op, arg in items:
            if op == c.LITERAL:
                out.append(chr(arg))
            elif op == c.IN:
                kind, value = arg[0]
                if kind == c.CATEGORY:
                    out.append("1" if value == c.CATEGORY_DIGIT else "a")
                elif kind == c.RANGE:
                    out.append(chr(value[0]))
                else:
                    out.append(chr(value))
            elif op in (c.MAX_REPEAT, c.MIN_REPEAT):
                low, _high, sub = arg
                out.append(walk(sub) * low)
            elif op == c.SUBPATTERN:
                out.append(walk(arg[3]))
            elif op == c.BRANCH:
                out.append(walk(arg[1][0]))
            elif op not in (c.AT,):
                raise AssertionError(f"cannot generate from {pattern}")
        return "".join(out)

    value = walk(_parser.parse(pattern))
    assert re.fullmatch(pattern, value), (pattern, value)
    return value


def sample(spec: dict, node: dict, name: str, ids: dict[str, int]):
    """A value that satisfies the schema `node` (required fields only), for the field `name`."""
    node = _node(spec, node)
    for key in ("anyOf", "oneOf"):
        if key in node:
            options = [o for o in node[key] if _node(spec, o).get("type") != "null"]
            return sample(spec, options[0], name, ids)
    if "allOf" in node:
        return sample(spec, node["allOf"][0], name, ids)
    if "enum" in node:
        return node["enum"][0]
    kind = node.get("type")
    if kind == "object":
        props = node.get("properties", {})
        value = {k: sample(spec, props[k], k, ids) for k in node.get("required", [])}
        for text_field in ("hours", "hours_approved"):
            if text_field in props and f"{text_field}_centi" in props and text_field not in value:
                value[f"{text_field}_centi"] = 4000  # exactly one of the pair (timesheet lines)
        return value
    if kind == "array":
        count = max(node.get("minItems", 0), 1)
        return [sample(spec, node["items"], name, ids) for _ in range(count)]
    if kind == "boolean":
        return False
    if kind in ("integer", "number"):
        if name in ids:
            return ids[name]
        value = node.get("minimum", 1)
        if "exclusiveMinimum" in node:
            value = node["exclusiveMinimum"] + 1
        if name.endswith("_minor"):
            value = max(value, 100_000)
        value = min(value, node.get("maximum", value))
        return int(value) if kind == "integer" else float(value)
    if kind == "string":
        if node.get("format") == "date" or name.endswith("_date") or name == "date":
            return "2026-10-15"
        if node.get("format") == "date-time":
            return "2026-10-15T09:00:00Z"
        if name.startswith("currency") or name.endswith("_currency"):
            return "GBP"
        if name in ("period", "from_period", "to_period", "actuals_through"):
            return "2026-10"
        if name.endswith("_base64"):
            return "ZXZpZGVuY2UK"
        if "pattern" in node:
            return from_pattern(node["pattern"])
        value = "Probe".ljust(node.get("minLength", 0), "x")
        return value[: node.get("maxLength", len(value))]
    raise AssertionError(f"cannot sample {node} for {name}")


def request_body(spec: dict, method: str, template: str, ids: dict[str, int]):
    operation = spec["paths"][f"{API_PREFIX}{template}"][method.lower()]
    content = operation.get("requestBody", {}).get("content", {})
    if not content:
        return None
    return sample(spec, content["application/json"]["schema"], "", ids)


def query_of(method: str, template: str) -> dict:
    operation = spec_of()["paths"][f"{API_PREFIX}{template}"][method.lower()]
    names = {p["name"] for p in operation.get("parameters", []) if p["in"] == "query"}
    return {name: value for name, value in QUERY.items() if name in names}


def build_world8_rows(driver: D8Api) -> None:
    """The rows Days 3-8 documents need that the Day 7 world does not hold yet (all through the
    API, by the usual preparers)."""
    env = driver.env
    ctx = api_factories.d4_context(env)
    ctx["mieg"] = env.company_ids["MIEG"]
    invoice = driver.invoice(number="MX-CN-INV", amount=100_000, approve=True)
    t_ap.credit_note(driver, invoice, number="MX-CN-1")
    bj_api(ctx, "harriet.lowe", "POST", "/fx-revaluations", t_fx.reval_body(ctx), 201)
    bj_api(ctx, "harriet.lowe", "POST", "/fx-transactions", t_tr.tx_body(ctx), 201)
    bj_api(ctx, "harriet.lowe", "POST", "/intercompany-transactions", t_tr.ic_body(ctx), 201)
    t_exp.approved(ctx)
    bj_api(ctx, t_exp.PREPARER, "POST", "/expense-reimbursements", t_exp.batch_body(ctx), 201)
    t_exp.submitted(ctx)
    t_req.create(ctx)
    budget = driver.budget("approved")
    version = driver.forecast(budget, "approved")
    driver.post(
        api_factories.D8_PREPARER,
        "/forecast-scenarios",
        {"company_id": driver.mcuk, "base_version_id": version["id"], "name": "Probe scenario"},
        201,
    )
    driver.pack()
    periods = bj_api(ctx, "richard.ashworth", "GET", "/financial-periods", company_id=driver.mcuk)
    ctx["period"] = next(p for p in periods if p["name"] == "Oct 2026")
    t_bsr.prepare(ctx, "james.holloway", "1010")


@pytest.fixture(scope="module")
def world8(d7_ledger_template, tmp_path_factory):
    """One copy of the Day 7 world (Days 2-7 bar data) plus a row of every kind the Days 3-8 routes
    act on; shared by every probe (a refused probe changes nothing, which each test asserts)."""
    env = api_factories.open_env(d7_ledger_template, tmp_path_factory.mktemp("d9_matrix8"))
    driver = D8Api(env)
    build_world8_rows(driver)
    for username in D9_ROLE_USERS.values():
        driver.c(username)
    yield driver
    api_factories.close_env(env)


@pytest.fixture(scope="module")
def grants8(world8) -> dict[str, frozenset[str]]:
    with world8.env.session() as db:
        return role_permission_matrix(db).grants


def target_path(env, template: str) -> str:
    """The route's path with every parameter replaced by the id of a real row."""
    segments = template.strip("/").split("/")
    values: dict[str, int] = {}
    with env.session() as db:
        for position, segment in enumerate(segments):
            if not segment.startswith("{"):
                continue
            name = segment[1:-1]
            table = TABLES[(segments[position - 1], name)]
            if name in PARENT_COLUMN:
                parent, parent_param = PARENT_COLUMN[name]
                row = db.execute(
                    text(f'SELECT id, {parent} FROM "{table}" ORDER BY id LIMIT 1')
                ).first()
                assert row is not None, f"the world has no row in {table}"
                values[parent_param], values[name] = row[1], row[0]
            elif name not in values:
                row = db.execute(text(f'SELECT id FROM "{table}" ORDER BY id LIMIT 1')).first()
                assert row is not None, f"the world has no row in {table}"
                values[name] = row[0]
    return template.format(**values)


_TABLE_NAMES: dict[int, list[str]] = {}


def full_snapshot(env) -> tuple[dict[str, int], str]:
    """Row count of every table and a hash of every row of every table (sessions excepted: a
    sign-in is not a change of the books)."""
    names = _TABLE_NAMES.setdefault(id(env), tables(env))
    with env.session() as db:
        counts = {n: db.execute(text(f'SELECT COUNT(*) FROM "{n}"')).scalar() for n in names}
        digest = hashlib.sha256()
        for name in names:
            if name == "user_sessions":
                continue
            digest.update(name.encode())
            for row in db.execute(text(f'SELECT * FROM "{name}" ORDER BY rowid')):
                digest.update(repr(tuple(row)).encode())
    return counts, digest.hexdigest()


def strongest_non_holder(grants: dict[str, frozenset[str]], needed: set[str]) -> str:
    """The role that holds none of `needed` and the most permissions otherwise (tie: by code)."""
    candidates = [role for role in sorted(D9_ROLE_USERS) if not grants[role] & needed]
    assert candidates, f"every role holds one of {sorted(needed)}"
    return max(candidates, key=lambda role: len(grants[role]))


def probe_request(world8, method: str, template: str) -> tuple[str, object, dict]:
    ids = {"company_id": world8.mcuk, "from_company_id": world8.mcuk, "to_company_id": world8.mieg}
    path = target_path(world8.env, template)
    body = request_body(spec_of(), method, template, ids)
    return path, body, query_of(method, template)


def test_the_routes_that_cannot_be_probed_are_the_two_without_a_permission_to_lack():
    unprobed = {
        key
        for key, need in ROUTE_PERMISSIONS.items()
        if key not in api_factories.DAY9_ROUTES and not isinstance(need, Needs)
    }
    assert unprobed == set(NOT_PROBED)
    assert all(NOT_PROBED.values())
    assert len(DAY1_8) == 155 and len(DAY1_8) + len(NOT_PROBED) == 157


def test_every_day_1_8_route_has_a_target_table():
    for _method, template in DAY1_8:
        segments = template.strip("/").split("/")
        for position, segment in enumerate(segments):
            if segment.startswith("{"):
                assert (segments[position - 1], segment[1:-1]) in TABLES, template


@pytest.mark.parametrize(("method", "template"), DAY1_8, ids=lambda v: str(v))
def test_the_strongest_role_without_the_permission_is_refused_and_nothing_changes(
    world8, grants8, method, template
):
    needed = set(codes_of(ROUTE_PERMISSIONS[(method, template)]))
    role = strongest_non_holder(grants8, needed)
    path, body, params = probe_request(world8, method, template)
    before = full_snapshot(world8.env)
    response = world8.call(D9_ROLE_USERS[role], method, path, body, **params)
    where = (role, method, template, response.status_code, response.text)
    assert response.status_code == 403, where
    assert response.json()["detail"]["code"] == "forbidden", where
    assert full_snapshot(world8.env) == before, where


@pytest.mark.parametrize(("method", "template"), DAY1_8, ids=lambda v: str(v))
def test_an_anonymous_caller_is_refused_with_401_on_every_day_1_8_route(world8, method, template):
    path, body, params = probe_request(world8, method, template)
    before = full_snapshot(world8.env)
    response = world8.env.client().request(
        method, f"{api_factories.API}{path}", json=body, params=params or None
    )
    assert response.status_code == 401, (method, template, response.status_code)
    assert full_snapshot(world8.env) == before
