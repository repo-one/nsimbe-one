"""Day 5 API: currencies, exchange rates, FX revaluation, exposure and the realised-FX register.

Permissions per company (404 inaccessible, 403 `forbidden`, 403 `segregation_of_duties`), validation
(422), status rules (409) and audit rows for every endpoint. The bar figures themselves are asserted
in test_api_d5_bar.py; here only structure and rules. Databases are copies of the Day 5 worlds built
through the API (tests/api_factories.py): `d5_ledger_env` has scenario E's ledger posted, no
revaluation; `d5_proposed_env` has E-J1 prepared and Proposed.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import E, api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d5_proposed_template = api_factories.d5_proposed_template
d5_ledger_env = api_factories.d5_ledger_env
d5_proposed_env = api_factories.d5_proposed_env


def code_of(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else detail


def expect(ctx, user, method, path, status, code=None, body=None, **params):
    response = call(ctx, user, method, path, body, **params)
    assert response.status_code == status, f"{user} {method} {path}: {response.text}"
    if code is not None:
        assert code_of(response) == code, response.text
    return response


def new_ctx(env) -> dict:
    return api_factories.d4_context(env)


def listing(ctx, user, path, **params) -> dict:
    """GET with query parameters (`api()` has its own `status` argument, so filters go here)."""
    response = call(ctx, user, "GET", path, **params)
    assert response.status_code == 200, response.text
    return response.json()


def revaluation_id(ctx) -> int:
    """The one revaluation of the world (E-J1, Proposed)."""
    page = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])
    return page["items"][0]["id"]


# --- currencies and rates ---------------------------------------------------------------------


def test_currencies_list_the_entities_that_use_each_as_functional_currency(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    rows = {c["code"]: c for c in api(ctx, "harriet.lowe", "GET", "/currencies")}
    assert [f["code"] for f in rows["GBP"]["functional_for"]] == ["MCUK"]
    assert [f["code"] for f in rows["EUR"]["functional_for"]] == ["MIEG"]
    assert [f["code"] for f in rows["AED"]["functional_for"]] == ["MPME"]
    assert rows["USD"]["functional_for"] == []
    assert set(rows["EUR"]) == {"code", "name", "symbol", "minor_units", "functional_for"}
    # a user of one entity sees only that entity (no information about the others)
    mieg = {c["code"]: c for c in api(ctx, "stefan.kruger", "GET", "/currencies")}
    assert mieg["GBP"]["functional_for"] == []
    assert [f["code"] for f in mieg["EUR"]["functional_for"]] == ["MIEG"]


def rates(ctx, user="sophie.hartley", **params):
    return api(ctx, user, "GET", "/exchange-rates", **params)


def test_rates_are_filterable_by_pair_dates_type_and_source(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    everything = rates(ctx, limit=1)
    assert everything["total"] > 400
    bar = rates(ctx, source="synthetic_bar", **{"from": "EUR", "to": "GBP"})
    demo = rates(ctx, source="synthetic_demo", limit=200)
    manual = rates(ctx, source="manual")
    assert bar["total"] == 8 and {r["source"] for r in bar["items"]} == {"synthetic_bar"}
    assert demo["total"] > 0 and {r["source"] for r in demo["items"]} == {"synthetic_demo"}
    assert manual["total"] == 0
    assert all(r["created_by"] is None for r in bar["items"] + demo["items"])
    assert all(r["is_synthetic"] for r in bar["items"] + demo["items"])
    closing = rates(ctx, rate_type="closing", limit=200)
    assert closing["total"] > 0 and {r["rate_type"] for r in closing["items"]} == {"closing"}
    daily = rates(ctx, rate_type="daily", **{"from": "EUR", "to": "GBP"})
    assert {r["rate_type"] for r in daily["items"]} <= {"daily"}
    one_day = rates(
        ctx, **{"from": "EUR", "to": "GBP"}, date_from="2026-10-31", date_to="2026-10-31"
    )
    assert [r["rate"] for r in one_day["items"]] == [E["inputs"]["closing_rate"]]
    # newest date first, then paging
    dates = [r["rate_date"] for r in rates(ctx, limit=50)["items"]]
    assert dates == sorted(dates, reverse=True)
    assert rates(ctx, limit=3, offset=3)["items"] == rates(ctx, limit=6)["items"][3:]


@pytest.mark.parametrize(
    "params",
    [
        {"rate_type": "weekly"},
        {"source": "bloomberg"},
        {"date_from": "2026-12-01", "date_to": "2026-01-01"},
        {"from": "eur"},
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
        {"date_from": "not-a-date"},
    ],
)
def test_rate_filters_are_validated(d5_ledger_env, params):
    ctx = new_ctx(d5_ledger_env)
    assert call(ctx, "sophie.hartley", "GET", "/exchange-rates", **params).status_code == 422


def test_a_treasury_analyst_adds_a_rate_stored_at_4dp_as_manual_with_audit(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    body = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-12-15",
        "rate_type": "closing",
        "rate": "0.88",
    }
    created = api(ctx, "harriet.lowe", "POST", "/exchange-rates", body, 201)
    assert created["rate"] == "0.8800" and created["rate_type"] == "closing"
    assert created["source"] == "manual" and created["is_synthetic"] is True
    assert created["created_by"]["id"] == d5_ledger_env.user_ids["harriet.lowe"]
    listed = rates(ctx, source="manual")
    assert [r["id"] for r in listed["items"]] == [created["id"]]
    with d5_ledger_env.session() as db:
        row = db.scalars(select(AuditLog).where(AuditLog.action == "exchange_rate.created")).one()
        assert row.entity_id == str(created["id"])
    # the financial controller may add one too; the same pair and date is refused (insert-only)
    duplicate = expect(ctx, "richard.ashworth", "POST", "/exchange-rates", 409, "rate_exists", body)
    assert duplicate.json()["detail"]["existing_rate_id"] == created["id"]
    other = {**body, "rate_date": "2026-12-16", "from_currency": "USD", "rate": "0.7912"}
    assert api(ctx, "richard.ashworth", "POST", "/exchange-rates", other, 201)["rate"] == "0.7912"


def test_rates_cannot_be_edited_or_deleted_through_the_api(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    for method in ("PUT", "PATCH", "DELETE"):
        assert call(ctx, "harriet.lowe", method, "/exchange-rates/1").status_code in (404, 405)
        assert call(ctx, "harriet.lowe", method, "/exchange-rates").status_code in (404, 405)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"rate": "0"}, "invalid_rate"),
        ({"rate": "0.0000"}, "invalid_rate"),
        ({"from_currency": "XXX"}, "invalid_currency"),
        ({"to_currency": "EUR"}, "invalid_pair"),
    ],
)
def test_rate_creation_rules_are_in_the_engine(d5_ledger_env, change, code):
    ctx = new_ctx(d5_ledger_env)
    body = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-12-15",
        "rate_type": "daily",
        "rate": "0.88",
        **change,
    }
    expect(ctx, "harriet.lowe", "POST", "/exchange-rates", 422, code, body)


@pytest.mark.parametrize(
    "change",
    [
        {"rate": "-0.5"},
        {"rate": "1e3"},
        {"rate": "0.12345"},
        {"rate": "abc"},
        {"rate": 0.88},
        {"rate": None},
        {"rate_type": "weekly"},
        {"rate_date": "2026-12-15T00:00:00"},
        {"rate_date": "15/12/2026"},
        {"from_currency": "eur"},
        {"surplus": 1},
    ],
)
def test_rate_creation_refuses_malformed_input(d5_ledger_env, change):
    ctx = new_ctx(d5_ledger_env)
    body = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-12-15",
        "rate_type": "daily",
        "rate": "0.88",
        **change,
    }
    assert call(ctx, "harriet.lowe", "POST", "/exchange-rates", body).status_code == 422
    assert rates(ctx, source="manual")["total"] == 0  # nothing was written


@pytest.mark.parametrize(
    "user", ["james.holloway", "sophie.hartley", "samuel.fenwick", "emma.whitfield"]
)
def test_only_rate_managers_add_rates(d5_ledger_env, user):
    ctx = new_ctx(d5_ledger_env)
    body = {
        "from_currency": "EUR",
        "to_currency": "GBP",
        "rate_date": "2026-12-15",
        "rate_type": "daily",
        "rate": "0.88",
    }
    expect(ctx, user, "POST", "/exchange-rates", 403, "forbidden", body)
    assert rates(ctx, source="manual")["total"] == 0


def test_rates_need_a_session(d5_ledger_env):
    client = d5_ledger_env.client()
    assert client.get("/api/v1/exchange-rates").status_code == 401
    assert client.post("/api/v1/exchange-rates", json={}).status_code == 401


# --- revaluation: preview, prepare, permissions ----------------------------------------------


def october(ctx) -> dict:
    return bar_journeys.bar_period(ctx, E["inputs"]["revaluation_date"])


def reval_body(ctx, period_row=None) -> dict:
    return {"company_id": ctx["company"], "period_id": (period_row or october(ctx))["id"]}


def test_preview_saves_nothing_and_prepare_creates_one_proposed_revaluation(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    body = reval_body(ctx)
    preview = api(ctx, "harriet.lowe", "POST", "/fx-revaluations/preview", body)
    page = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])
    assert page == {"items": [], "total": 0}  # the preview saved nothing
    assert preview["items_count"] == len(preview["items"]) == 3
    assert preview["total_debit_minor"] == preview["total_credit_minor"]
    assert (
        preview["total_gain_minor"] - preview["total_loss_minor"] == preview["net_unrealised_minor"]
    )
    assert preview["anomalies"] == []
    prepared = api(ctx, "harriet.lowe", "POST", "/fx-revaluations", body, 201)
    assert prepared["status"] == "proposed" and prepared["journal_status"] == "pending_approval"
    assert prepared["items"] == preview["items"]
    page = api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])
    assert [r["id"] for r in page["items"]] == [prepared["id"]] and page["total"] == 1
    assert "items" not in page["items"][0] and "journal_lines" not in page["items"][0]
    only = listing(
        ctx, "harriet.lowe", "/fx-revaluations", company_id=ctx["company"], status="posted"
    )
    assert only["total"] == 0
    with d5_ledger_env.session() as db:
        actions = list(
            db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "fx_revaluation"))
        )
    assert actions == ["fx_revaluation.prepared"]
    # a second live revaluation for the period is refused
    expect(ctx, "richard.ashworth", "POST", "/fx-revaluations", 409, "revaluation_exists", body)


def test_prepare_rules_missing_rate_closed_period_unknown_period_and_validation(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    november = bar_journeys.bar_period(ctx, "2026-11-30")
    missing = expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations/preview",
        422,
        "rate_not_found",
        reval_body(ctx, november),
    )
    assert (
        "EUR" in missing.json()["detail"]["message"]
        and "2026-11-30" in missing.json()["detail"]["message"]
    )
    periods = api(ctx, "harriet.lowe", "GET", "/financial-periods", company_id=ctx["company"])
    not_open = next(p for p in periods if p["status"] != "open")
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations",
        409,
        "period_not_open",
        reval_body(ctx, not_open),
    )
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations",
        404,
        "not_found",
        {"company_id": ctx["company"], "period_id": 99999},
    )
    mieg_periods = api(
        ctx,
        "harriet.lowe",
        "GET",
        "/financial-periods",
        company_id=d5_ledger_env.company_ids["MIEG"],
    )
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations",
        404,
        "not_found",
        {"company_id": ctx["company"], "period_id": mieg_periods[0]["id"]},
    )
    for body in (
        {},
        {"company_id": ctx["company"]},
        {"company_id": 0, "period_id": 1},
        {"company_id": "a", "period_id": 1},
        {**reval_body(ctx), "x": 1},
        {"company_id": ctx["company"], "period_id": 10**30},
    ):
        assert call(ctx, "harriet.lowe", "POST", "/fx-revaluations", body).status_code == 422
    # nothing was prepared by any of the refusals
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])["total"] == 0
    )


def test_a_period_with_nothing_to_revalue_is_refused(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    mieg = d5_ledger_env.company_ids["MIEG"]
    periods = api(ctx, "harriet.lowe", "GET", "/financial-periods", company_id=mieg)
    october_mieg = next(p for p in periods if p["start_date"] <= "2026-10-31" <= p["end_date"])
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        "/fx-revaluations",
        422,
        "nothing_to_revalue",
        {"company_id": mieg, "period_id": october_mieg["id"]},
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("emma.whitfield", 403),  # AR officer
        ("sophie.hartley", 403),  # AP officer
        ("samuel.fenwick", 403),  # auditor: read-only
        ("alison.crowther", 403),  # FD approves, does not prepare
        ("julia.neumann", 404),  # MIEG: the company is not hers
        ("matthias.richter", 404),
    ],
)
def test_only_preparers_in_the_company_may_preview_or_prepare(d5_ledger_env, user, status):
    ctx = new_ctx(d5_ledger_env)
    body = reval_body(ctx)
    for path in ("/fx-revaluations/preview", "/fx-revaluations"):
        response = call(ctx, user, "POST", path, body)
        assert response.status_code == status, (user, path, response.text)
        assert code_of(response) == ("not_found" if status == 404 else "forbidden")
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])["total"] == 0
    )


def test_the_finance_manager_and_controller_may_prepare(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    assert api(ctx, "james.holloway", "POST", "/fx-revaluations/preview", reval_body(ctx))["items"]
    prepared = api(ctx, "richard.ashworth", "POST", "/fx-revaluations", reval_body(ctx), 201)
    # a controller who prepared it cannot approve it herself
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{prepared['id']}/approve",
        403,
        "segregation_of_duties",
    )
    assert prepared["allowed_actions"] == []


# --- revaluation: reading and the approval workflow ------------------------------------------


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("richard.ashworth", 200),
        ("james.holloway", 200),
        ("samuel.fenwick", 200),
        ("nicholas.ashdown", 200),
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
    ],
)
def test_reading_revaluations_needs_fx_read_in_the_company(d5_proposed_env, user, status):
    ctx = new_ctx(d5_proposed_env)
    listed = call(ctx, user, "GET", "/fx-revaluations", company_id=ctx["company"])
    assert listed.status_code == status
    detail = call(ctx, user, "GET", f"/fx-revaluations/{revaluation_id(ctx)}")
    assert detail.status_code == status


def test_unknown_revaluation_and_bad_ids_are_clean_errors(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    expect(ctx, "richard.ashworth", "GET", "/fx-revaluations/99999", 404, "not_found")
    expect(ctx, "richard.ashworth", "POST", "/fx-revaluations/99999/approve", 404, "not_found")
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        "/fx-revaluations/99999/reject",
        404,
        "not_found",
        {"reason": "does not exist"},
    )
    for path in ("/fx-revaluations/0", "/fx-revaluations/abc", "/fx-revaluations/-1"):
        assert call(ctx, "richard.ashworth", "GET", path).status_code == 422
    for params in (
        {},
        {"company_id": 0},
        {"company_id": "x"},
        {"company_id": 1, "status": "x"},
        {"company_id": 1, "limit": 0},
        {"company_id": 1, "offset": -1},
    ):
        assert call(ctx, "richard.ashworth", "GET", "/fx-revaluations", **params).status_code == 422
    expect(ctx, "richard.ashworth", "GET", "/fx-revaluations", 404, "not_found", company_id=99999)


def test_only_an_approver_who_is_not_the_preparer_may_decide(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    rid = revaluation_id(ctx)
    # no permission: FM, AR, AP, auditor. 404 for MIEG
    for user in ("james.holloway", "emma.whitfield", "sophie.hartley", "samuel.fenwick"):
        expect(ctx, user, "POST", f"/fx-revaluations/{rid}/approve", 403, "forbidden")
        expect(
            ctx,
            user,
            "POST",
            f"/fx-revaluations/{rid}/reject",
            403,
            "forbidden",
            {"reason": "not my decision"},
        )
    for user in ("julia.neumann", "matthias.richter"):
        expect(ctx, user, "POST", f"/fx-revaluations/{rid}/approve", 404, "not_found")
    # the preparer: segregation of duties, whatever permission she holds
    expect(
        ctx, "harriet.lowe", "POST", f"/fx-revaluations/{rid}/approve", 403, "segregation_of_duties"
    )
    expect(
        ctx,
        "harriet.lowe",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        403,
        "segregation_of_duties",
        {"reason": "withdrawn"},
    )
    detail = api(ctx, "richard.ashworth", "GET", f"/fx-revaluations/{rid}")
    assert detail["status"] == "proposed" and detail["allowed_actions"] == ["approve", "reject"]
    # allowed_actions follow the caller: the FD and Group FD may decide, FM and auditor may not
    for user, actions in (
        ("alison.crowther", ["approve", "reject"]),
        ("nicholas.ashdown", ["approve", "reject"]),
        ("james.holloway", []),
        ("samuel.fenwick", []),
        ("harriet.lowe", []),
    ):
        assert api(ctx, user, "GET", f"/fx-revaluations/{rid}")["allowed_actions"] == actions, user


def test_rejection_needs_a_reason_and_lets_the_period_be_prepared_again(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    rid = revaluation_id(ctx)
    for reason in ("", "ab", None, 5, "x" * 501):
        assert (
            call(
                ctx,
                "richard.ashworth",
                "POST",
                f"/fx-revaluations/{rid}/reject",
                {"reason": reason},
            ).status_code
            == 422
        )
    assert (
        call(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/reject", {}).status_code
        == 422
    )
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        422,
        "invalid_reason",
        {"reason": "four"},
    )
    rejected = api(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        {"reason": "Rates to be confirmed first."},
    )
    assert rejected["status"] == "rejected" and rejected["journal_status"] == "rejected"
    assert rejected["rejected_by"]["id"] == d5_proposed_env.user_ids["richard.ashworth"]
    assert rejected["rejection_reason"] == "Rates to be confirmed first."
    assert (
        rejected["rejected_at"]
        and rejected["allowed_actions"] == []
        and rejected["approved_by"] is None
    )
    expect(
        ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve", 409, "invalid_status"
    )
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        409,
        "invalid_status",
        {"reason": "once more"},
    )
    again = api(ctx, "harriet.lowe", "POST", "/fx-revaluations", reval_body(ctx), 201)
    assert again["id"] != rid and again["revaluation_number"].endswith("-02")
    assert (
        api(ctx, "harriet.lowe", "GET", "/fx-revaluations", company_id=ctx["company"])["total"] == 2
    )
    only = listing(
        ctx, "harriet.lowe", "/fx-revaluations", company_id=ctx["company"], status="rejected"
    )
    assert [r["id"] for r in only["items"]] == [rid]
    with d5_proposed_env.session() as db:
        actions = set(
            db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "fx_revaluation"))
        )
    assert {"fx_revaluation.rejected", "fx_revaluation.prepared"} <= actions


def test_approval_is_stale_when_the_items_changed_since_preparation(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    rid = revaluation_id(ctx)
    # another Bayern invoice (EUR, project LCT) changes the creditor item after preparation
    spec = bar_journeys.journals_of(bar_journeys.H)["BF-J1"]
    invoice = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        {
            "company_id": ctx["company"],
            "counterparty_code": bar_journeys.dimension(spec, "supplier"),
            "supplier_invoice_number": "BF-2026-STALE",
            "invoice_date": spec["gl_date"],
            "lines": [
                {
                    "description": "extra",
                    "account_code": "5100",
                    "project_code": "LCT",
                    "amount_minor": 100000,
                }
            ],
        },
        201,
    )
    api(ctx, "sophie.hartley", "POST", f"/supplier-invoices/{invoice['id']}/submit")
    api(ctx, "james.holloway", "POST", f"/supplier-invoices/{invoice['id']}/approve")
    stale = expect(
        ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve", 409, "revaluation_stale"
    )
    assert "prepare it again" in stale.json()["detail"]["message"]
    detail = api(ctx, "richard.ashworth", "GET", f"/fx-revaluations/{rid}")
    assert detail["status"] == "proposed" and detail["journal_status"] == "pending_approval"
    # reject it and prepare again: the new revaluation carries the new item
    api(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        {"reason": "Stale: new invoice."},
    )
    again = api(ctx, "harriet.lowe", "POST", "/fx-revaluations", reval_body(ctx), 201)
    assert (
        len(again["items"]) == 4 and again["items"] != detail["items"]
    )  # the new invoice is an item
    assert (
        api(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{again['id']}/approve")["status"]
        == "posted"
    )


def test_a_posted_revaluation_is_final_and_a_later_period_cannot_precede_it(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    rid = revaluation_id(ctx)
    posted = api(ctx, "richard.ashworth", "POST", f"/fx-revaluations/{rid}/approve")
    assert posted["status"] == "posted"
    expect(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{rid}/reject",
        409,
        "invalid_status",
        {"reason": "too late now"},
    )
    expect(ctx, "alison.crowther", "POST", f"/fx-revaluations/{rid}/approve", 409, "invalid_status")
    expect(
        ctx, "harriet.lowe", "POST", "/fx-revaluations", 409, "revaluation_exists", reval_body(ctx)
    )
    # the GL cannot change it either
    journal_id = posted["journal"]["id"]
    for step in ("reverse", "post", "approve", "reject"):
        response = call(
            ctx,
            "richard.ashworth",
            "POST",
            f"/journals/{journal_id}/{step}",
            {"reason": "no way", "gl_date": "2026-11-02"},
        )
        assert response.status_code in (403, 409, 422), (step, response.text)
        assert response.status_code != 200
    with d5_proposed_env.session() as db:
        actions = set(
            db.scalars(select(AuditLog.action).where(AuditLog.entity_type == "fx_revaluation"))
        )
    assert {"fx_revaluation.approved", "fx_revaluation.posted"} <= actions


def test_the_approvals_queue_lists_it_for_every_user_who_may_decide(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    for user in ("richard.ashworth", "alison.crowther", "nicholas.ashdown"):
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["company"])
        assert [i["type"] for i in queue["items"] if i["type"] == "fx_revaluation"] == [
            "fx_revaluation"
        ], user
    for user in ("harriet.lowe", "james.holloway", "emma.whitfield", "samuel.fenwick"):
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["company"])
        assert not [i for i in queue["items"] if i["type"] == "fx_revaluation"], user


# --- exposure and the realised-FX register ---------------------------------------------------


def test_exposure_has_currencies_items_and_contracts_and_needs_fx_read(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    exposure = api(
        ctx, "james.holloway", "GET", "/fx-exposure", company_id=ctx["company"], as_at="2026-10-31"
    )
    (eur,) = exposure["currencies"]
    assert eur["currency_code"] == "EUR" and eur["as_at_rate"] == E["inputs"]["closing_rate"]
    assert (
        eur["monetary_assets_minor"] - eur["monetary_liabilities_minor"]
        == eur["net_exposure_minor"]
    )
    assert eur["monetary_liabilities_minor"] > 0 and eur["valued_minor"] is not None
    assert {i["account_code"] for i in exposure["items"]} == {"1020", "1100", "2100"}
    assert len(exposure["contracts"]) == 1 and exposure["anomalies"] == []
    assert exposure["functional_currency"] == "GBP" and exposure["as_at"] == "2026-10-31"
    for user, status in (
        ("emma.whitfield", 403),
        ("sophie.hartley", 403),
        ("julia.neumann", 404),
        ("samuel.fenwick", 200),
    ):
        got = call(ctx, user, "GET", "/fx-exposure", company_id=ctx["company"], as_at="2026-10-31")
        assert got.status_code == status, user


def test_exposure_names_a_missing_rate_instead_of_inventing_one(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    exposure = api(
        ctx, "harriet.lowe", "GET", "/fx-exposure", company_id=ctx["company"], as_at="2026-11-02"
    )
    (eur,) = exposure["currencies"]
    assert eur["as_at_rate"] is None and eur["valued_minor"] is None
    assert "EUR" in eur["missing_rate_message"] and "2026-11-02" in eur["missing_rate_message"]
    (contract,) = exposure["contracts"]
    assert contract["as_at_rate"] is None and contract["movement_since_signing_minor"] is None
    assert contract["missing_rate_message"]


def test_exposure_of_an_entity_without_foreign_balances_is_empty(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    mieg = d5_ledger_env.company_ids["MIEG"]
    exposure = api(ctx, "harriet.lowe", "GET", "/fx-exposure", company_id=mieg, as_at="2026-10-31")
    assert exposure["currencies"] == [] and exposure["items"] == [] and exposure["contracts"] == []


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"as_at": "2026-10-31"},
        {"company_id": 1},
        {"company_id": 1, "as_at": "31-10-2026"},
        {"company_id": 0, "as_at": "2026-10-31"},
        {"company_id": 1, "as_at": "1999-01-01"},
    ],
)
def test_exposure_and_realised_validate_their_parameters(d5_ledger_env, params):
    ctx = new_ctx(d5_ledger_env)
    assert call(ctx, "harriet.lowe", "GET", "/fx-exposure", **params).status_code == 422
    assert call(ctx, "harriet.lowe", "GET", "/fx-realised", **params).status_code == 422


def test_the_realised_register_lists_the_settlements_and_checks_the_ledger(d5_ledger_env):
    ctx = new_ctx(d5_ledger_env)
    base = {"company_id": ctx["company"], "date_from": "2026-10-01", "date_to": "2026-10-31"}
    register = api(ctx, "james.holloway", "GET", "/fx-realised", **base)
    assert {r["settlement_kind"] for r in register["rows"]} == {"ap_payment", "ar_receipt"}
    assert (
        register["agrees"]
        and register["register_total_minor"] == register["ledger_7100_movement_minor"]
    )
    # an empty range is an empty, agreeing register
    empty = api(
        ctx,
        "james.holloway",
        "GET",
        "/fx-realised",
        **{**base, "date_from": "2026-12-01", "date_to": "2026-12-31"},
    )
    assert empty["rows"] == [] and empty["register_total_minor"] == 0 and empty["agrees"]
    expect(
        ctx,
        "james.holloway",
        "GET",
        "/fx-realised",
        422,
        "invalid_range",
        **{**base, "date_from": "2026-11-01", "date_to": "2026-10-01"},
    )
    for user, status in (("emma.whitfield", 403), ("julia.neumann", 404), ("samuel.fenwick", 200)):
        assert call(ctx, user, "GET", "/fx-realised", **base).status_code == status, user


# --- the GL knows the new journal sources -----------------------------------------------------


def test_the_gl_lists_fx_journals_with_their_source_and_no_actions(d5_proposed_env):
    ctx = new_ctx(d5_proposed_env)
    journals = api(ctx, "richard.ashworth", "GET", "/journals", company_id=ctx["company"])
    (fx,) = [j for j in journals if j["source"] == "fx_revaluation"]
    assert fx["status"] == "pending_approval" and fx["gl_date"] == E["inputs"]["revaluation_date"]
    detail = api(ctx, "richard.ashworth", "GET", f"/journals/{fx['id']}")
    assert detail["allowed_actions"] == [] and detail["source_reference"].startswith(
        "FXR-UK-2026-10-"
    )
    for step in ("approve", "reject", "post", "reverse"):
        response = call(
            ctx,
            "richard.ashworth",
            "POST",
            f"/journals/{fx['id']}/{step}",
            {"reason": "not allowed", "gl_date": "2026-10-31"},
        )
        assert response.status_code == 409 and code_of(response) == "subledger_journal", step
