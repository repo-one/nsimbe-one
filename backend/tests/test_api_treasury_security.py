"""Day 5 API security: every Day 5 endpoint needs a session, roles with no Day 5 permission get 403
on every one, and no endpoint answers 5xx to malformed bodies, ids, queries or content types.

Run on the Day 5 world with E-J1 Proposed (`d5_proposed_env`), so the revaluation, contract, bank
and company ids the probes hit are real.
"""

import re

import api_factories
import bar_journeys
from api_factories import API, DAY5_ROUTES
from bar_journeys import E, api, call

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d5_proposed_template = api_factories.d5_proposed_template
d5_proposed_env = api_factories.d5_proposed_env

AS_AT = E["inputs"]["revaluation_date"]


def concrete(path: str, value: str) -> str:
    return re.sub(r"\{[a-z_]+\}", value, path)


def valid_query(ctx, path: str) -> dict:
    """Parameters that satisfy a GET endpoint's validation (so only permissions are in play)."""
    company = ctx["company"]
    if path.endswith("/counterparty-accounts"):
        return {"company_id": company}
    if path == "/settlement-bank-accounts":
        return {"company_id": company, "kind": "ap_payment"}
    if path == "/fx-realised":
        return {"company_id": company, "date_from": "2026-10-01", "date_to": AS_AT}
    if path in ("/fx-exposure", "/treasury/liquidity-forecast"):
        return {"company_id": company, "as_at": AS_AT}
    if path.endswith("/fx-summary"):
        return {"as_at": AS_AT}
    if path == "/treasury/cash-position":
        return {"company_id": company, "as_at": AS_AT}
    if "{" in path and path.count("/") == 2 and not path.startswith("/contracts"):
        return {}
    return {"company_id": company}


def valid_body(ctx, method_path: str) -> dict:
    """A body that satisfies a POST endpoint's schema (so only permissions are in play)."""
    company = ctx["company"]
    if method_path in ("/fx-revaluations", "/fx-revaluations/preview"):
        return {"company_id": company, "period_id": 1}
    if method_path.endswith("/reject"):
        return {"reason": "valid reason"}
    if method_path == "/exchange-rates":
        return {
            "from_currency": "EUR",
            "to_currency": "GBP",
            "rate_date": "2027-01-04",
            "rate_type": "daily",
            "rate": "0.8800",
        }
    if method_path == "/contracts":
        return {
            "company_id": company,
            "contract_number": "CT-UK-2026-099",
            "customer_id": 1,
            "project_id": 1,
            "title": "t",
            "currency_code": "GBP",
            "contract_value_minor": 100,
            "signed_on": "2026-10-01",
            "milestones": [
                {"code": "M1", "description": "d", "share_percent": "100", "amount_minor": 100}
            ],
        }
    if method_path.endswith("/link-invoice"):
        return {"customer_invoice_id": 1}
    if method_path == "/fx-transactions":
        return {
            "company_id": company,
            "trade_date": AS_AT,
            "sell_bank_account_id": 1,
            "sell_amount_minor": 100,
            "buy_bank_account_id": 2,
            "buy_amount_minor": 100,
        }
    if method_path == "/intercompany-transactions":
        return {
            "from_company_id": company,
            "to_company_id": 2,
            "transaction_date": AS_AT,
            "currency_code": "GBP",
            "amount_minor": 100,
            "from_bank_account_id": 1,
            "to_bank_account_id": 9,
            "description": "d",
        }
    return {}


def test_every_day_5_endpoint_needs_a_session(d5_proposed_env):
    client = d5_proposed_env.client()
    for method, path in sorted(DAY5_ROUTES):
        response = client.request(method, f"{API}{concrete(path, '1')}")
        assert response.status_code == 401, (method, path, response.status_code)
        assert response.json()["detail"]["code"] == "not_authenticated"


def test_roles_with_no_day_5_permission_get_403_on_every_endpoint(d5_proposed_env):
    ctx = api_factories.d4_context(d5_proposed_env)
    # the records the probes hit exist (id 1 of each): a refusal must not depend on existence
    mcuk_banks = {
        b["code"]: b["id"]
        for b in api(
            ctx,
            "sophie.hartley",
            "GET",
            "/settlement-bank-accounts",
            company_id=ctx["company"],
            kind="ap_payment",
        )["items"]
    }
    mieg = d5_proposed_env.company_ids["MIEG"]
    mieg_banks = {
        b["code"]: b["id"]
        for b in api(
            ctx,
            "harriet.lowe",
            "GET",
            "/intercompany-transactions/counterparty-accounts",
            company_id=mieg,
        )["items"]
    }
    api(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-transactions",
        {
            "company_id": ctx["company"],
            "trade_date": AS_AT,
            "sell_bank_account_id": mcuk_banks["BA-UK-GBP-01"],
            "sell_amount_minor": 100,
            "buy_bank_account_id": mcuk_banks["BA-UK-GBP-02"],
            "buy_amount_minor": 100,
        },
        201,
    )
    api(
        ctx,
        "harriet.lowe",
        "POST",
        "/intercompany-transactions",
        {
            "from_company_id": ctx["company"],
            "to_company_id": mieg,
            "transaction_date": "2026-10-30",
            "currency_code": "GBP",
            "amount_minor": 100,
            "from_bank_account_id": mcuk_banks["BA-UK-GBP-01"],
            "to_bank_account_id": mieg_banks["BA-EU-GBP-01"],
            "description": "d",
        },
        201,
    )
    # an employee of MCUK and a system administrator (group scope, no business permission): neither
    # holds any Day 5 permission
    for user in ("callum.reid", "daniel.pryor"):
        for method, path in sorted(DAY5_ROUTES):
            url = concrete(path, "1")
            if method == "GET":
                response = call(ctx, user, "GET", url, **valid_query(ctx, path))
            else:
                response = call(ctx, user, method, url, valid_body(ctx, path))
            assert response.status_code == 403, (
                user,
                method,
                path,
                response.status_code,
                response.text,
            )
    # the group cash position is the one endpoint that answers an empty list instead of a refusal
    for user in ("callum.reid", "daniel.pryor"):
        group = call(ctx, user, "GET", "/treasury/cash-position", as_at=AS_AT)
        assert group.status_code == 200 and group.json()["companies"] == []


def test_a_user_of_another_company_cannot_tell_a_record_exists(d5_proposed_env):
    ctx = api_factories.d4_context(d5_proposed_env)
    rid = api(ctx, "richard.ashworth", "GET", "/fx-revaluations", company_id=ctx["company"])[
        "items"
    ][0]["id"]
    contract = api(ctx, "richard.ashworth", "GET", "/contracts", company_id=ctx["company"])[
        "items"
    ][0]
    for user in ("matthias.richter", "stefan.kruger", "julia.neumann"):  # MIEG
        for method, path, body in (
            ("GET", f"/fx-revaluations/{rid}", None),
            ("POST", f"/fx-revaluations/{rid}/approve", None),
            ("POST", f"/fx-revaluations/{rid}/reject", {"reason": "not yours"}),
            ("GET", f"/contracts/{contract['id']}", None),
            ("GET", f"/contracts/{contract['id']}/fx-summary", None),
        ):
            params = {"as_at": AS_AT} if path.endswith("fx-summary") else {}
            response = call(ctx, user, method, path, body, **params)
            missing = call(
                ctx,
                user,
                method,
                path.replace(str(rid), "99999").replace(
                    f"/contracts/{contract['id']}", "/contracts/99999"
                ),
                body,
                **params,
            )
            assert response.status_code == 404 == missing.status_code, (user, method, path)
            assert response.json() == missing.json()  # indistinguishable from a missing record


JUNK_BODIES = [
    None,
    {},
    [],
    [1, 2],
    "text",
    5,
    True,
    {"surplus": 1},
    {"reason": None},
    {"reason": "\x00\x01\x02\x03\x04"},
    {"reason": "\u00e9" * 600},
    {"company_id": 10**30, "period_id": -5},
    {"company_id": "1", "period_id": "1"},
    {"company_id": [1], "period_id": {"a": 1}},
    {"company_id": 1, "period_id": 10**30},
    {"company_id": 1, "period_id": 1, "x": "' OR 1=1 --"},
    {"from_currency": "EUR", "to_currency": "GBP", "rate_date": "9999-99-99", "rate": "1"},
    {"from_currency": ["EUR"], "to_currency": {}, "rate_date": 5, "rate_type": 7, "rate": 1.5},
    {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2027-01-04",
        "rate_type": "daily",
        "rate": "9" * 400,
    },
    {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2027-01-04",
        "rate_type": "daily",
        "rate": "99999999.9999",
    },
    {
        "company_id": 1,
        "contract_number": "CT-UK-2026-100",
        "customer_id": 1,
        "project_id": 1,
        "title": "t",
        "currency_code": "GBP",
        "contract_value_minor": 10**30,
        "signed_on": "2026-10-01",
        "milestones": [
            {"code": "M", "description": "d", "share_percent": "100", "amount_minor": 1}
        ],
    },
    {"company_id": 1, "contract_number": "x" * 500, "milestones": "none"},
    {"company_id": 1, "milestones": [None, 1, "a", [], {"code": {"a": 1}}]},
    {"customer_invoice_id": 10**30},
    {"customer_invoice_id": "1; DROP TABLE contracts"},
    {
        "company_id": 1,
        "trade_date": "0000-00-00",
        "sell_bank_account_id": 1,
        "sell_amount_minor": 1,
        "buy_bank_account_id": 1,
        "buy_amount_minor": 1,
    },
    {
        "company_id": 1,
        "trade_date": "2026-10-31",
        "sell_bank_account_id": 1,
        "sell_amount_minor": 10**30,
        "buy_bank_account_id": 2,
        "buy_amount_minor": 1,
    },
    {
        "company_id": 1,
        "trade_date": "2026-10-31",
        "sell_bank_account_id": 1,
        "sell_amount_minor": 1,
        "buy_bank_account_id": 2,
        "buy_amount_minor": 1,
        "reference": "\x00",
    },
    {
        "from_company_id": 1,
        "to_company_id": 1,
        "transaction_date": "2026-10-31",
        "currency_code": "GBP",
        "amount_minor": 1,
        "from_bank_account_id": 1,
        "to_bank_account_id": 1,
        "description": "d",
    },
    {
        "from_company_id": 1,
        "to_company_id": 2,
        "transaction_date": "2026-10-31",
        "currency_code": "G\x00P",
        "amount_minor": 10**30,
        "from_bank_account_id": -1,
        "to_bank_account_id": "9",
        "description": "\u00e9" * 300,
    },
]
JUNK_IDS = ["0", "abc", "99999999999999999999", "1%20OR%201%3D1", "-1", "1.5", "%00"]
JUNK_QUERIES = [
    {"company_id": "abc"},
    {"company_id": "0"},
    {"company_id": "1", "limit": "0"},
    {"company_id": "1", "limit": "9999999999999999999999"},
    {"company_id": "1", "offset": "-1"},
    {"company_id": "1", "status": "x'; DROP TABLE users;--"},
    {"company_id": "1", "as_at": "not-a-date"},
    {"company_id": "1", "as_at": "2026-02-30"},
    {"company_id": "1", "as_at": "9999-12-31"},
    {"company_id": "1", "as_at": "2026-10-31", "weeks": "0"},
    {"company_id": "1", "as_at": "2026-10-31", "weeks": "999999999999999999"},
    {"company_id": "1", "date_from": "2026-12-31", "date_to": "2026-01-01"},
    {"company_id": "1", "date_from": "x", "date_to": "y"},
    {"company_id": "1", "kind": "ap_payment", "currency": "x"},
    {"company_id": "1", "kind": "ap_payment", "currency": ["EUR"] * 50},
    {"company_id": "1", "kind": "x\x00"},
    {"company_id": "1", "as_at": "2026-10-31", "from": "EUR", "to": "%", "rate_type": "x"},
    {"from": "'; --", "to": "GBP", "source": "x"},
    {"company_id": "1", "as_at": "2026-10-31", "date_from": "2026-10-01", "date_to": "2026-10-31"},
]


def test_no_endpoint_answers_500_to_junk_bodies_ids_queries_or_content_types(d5_proposed_env):
    env = d5_proposed_env
    ctx = api_factories.d4_context(env)
    rid = api(ctx, "richard.ashworth", "GET", "/fx-revaluations", company_id=ctx["company"])[
        "items"
    ][0]["id"]
    clients = {
        user: bar_journeys.user_client(ctx, user)
        for user in ("harriet.lowe", "richard.ashworth", "nicholas.ashdown", "hannah.doyle")
    }
    callers = list(clients.items())
    checked = 0
    for number, (method, path) in enumerate(sorted(DAY5_ROUTES)):
        # alternate the caller: preparers, an approver and a Group FD reach different branches
        for user, client in (callers[number % 4], callers[(number + 1) % 4]):
            for value in ["1", *JUNK_IDS]:
                url = f"{API}{concrete(path, value)}"
                if method == "GET":
                    for query in JUNK_QUERIES:
                        response = client.get(url, params=query)
                        assert response.status_code < 500, (user, url, query, response.text)
                        checked += 1
                    continue
                for body in JUNK_BODIES:
                    response = client.request(method, url, json=body)
                    assert response.status_code < 500, (user, method, url, body, response.text)
                    checked += 1
            url = f"{API}{concrete(path, '1')}"
            if method != "GET":
                for content in (b"{not json", b"", b"\xff\xfe\x00", b"[" * 5000):
                    response = client.request(
                        method, url, content=content, headers={"content-type": "application/json"}
                    )
                    assert response.status_code < 500, (method, url, content[:20])
                    checked += 1
                response = client.request(
                    method, url, content=b"a=1", headers={"content-type": "text/plain"}
                )
                assert response.status_code < 500
    assert checked > 2000
    # nothing the probes did corrupted the world: the revaluation is still readable and balanced
    detail = api(ctx, "richard.ashworth", "GET", f"/fx-revaluations/{rid}")
    assert detail["revaluation_number"].startswith("FXR-UK-2026-10-")
    assert detail["total_debit_minor"] == detail["total_credit_minor"]
    ledger = api(ctx, "richard.ashworth", "GET", "/trial-balance", company_id=ctx["company"])
    assert ledger["is_balanced"] is True


def test_unknown_methods_and_paths_under_the_day_5_prefixes_are_clean_404_or_405(d5_proposed_env):
    ctx = api_factories.d4_context(d5_proposed_env)
    client = bar_journeys.user_client(ctx, "harriet.lowe")
    for method, path in (
        ("DELETE", "/fx-revaluations/1"),
        ("PUT", "/fx-revaluations/1"),
        ("PATCH", "/exchange-rates/1"),
        ("DELETE", "/exchange-rates/1"),
        ("PUT", "/contracts/1"),
        ("DELETE", "/contracts/1"),
        ("PUT", "/fx-transactions/1"),
        ("DELETE", "/intercompany-transactions/1"),
        ("GET", "/fx-revaluations/1/approve"),
        ("GET", "/treasury"),
        ("POST", "/treasury/cash-position"),
        ("GET", "/treasury/nothing"),
        ("GET", "/fx-exposure/1"),
        ("GET", "/contracts/1/milestones"),
        ("PUT", "/settlement-bank-accounts"),
    ):
        response = client.request(method, f"{API}{path}")
        assert response.status_code in (404, 405), (method, path, response.status_code)
