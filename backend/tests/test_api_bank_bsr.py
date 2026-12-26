"""Day 4 API: balance sheet reconciliations (overview, prepare, review, reject) and the approvals
queue entries they and the other Day 4 documents create.

Runs on a copy of the database with the bar reconciliation signed off (`d4_closed_env`), so the
bank account 1010 has a closed reconciliation ending on the period end of October 2026.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import D, api, call, ok

d4_closed_template = api_factories.d4_closed_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_recon_template = api_factories.d4_recon_template
d4_ledger_template = api_factories.d4_ledger_template
d4_closed_env = api_factories.d4_closed_env
make_user = api_factories.make_user

BSR = "/balance-sheet-reconciliations"


@pytest.fixture
def ctx(d4_closed_env):
    context = api_factories.d4_context(d4_closed_env)
    make_user(d4_closed_env, "dual.user", [("PROJECT_ACCOUNTANT", "MCUK"), ("FC", "MCUK")])
    make_user(d4_closed_env, "an.auditor", [("AUDITOR", None)])
    make_user(d4_closed_env, "mieg.fc", [("FC", "MIEG")])
    periods = api(
        context, "richard.ashworth", "GET", "/financial-periods", company_id=context["company"]
    )
    context["period"] = next(p for p in periods if p["name"] == "Oct 2026")
    context["future"] = next(p for p in periods if p["status"] == "future")
    return context


def overview(ctx, user="james.holloway", period=None) -> dict:
    period = period or ctx["period"]
    return api(ctx, user, "GET", BSR, company_id=ctx["company"], period_id=period["id"])


def row_of(page: dict, code: str) -> dict:
    return next(r for r in page["rows"] if r["account"]["code"] == code)


def prepare(ctx, user, code, support=None, explanation="Reconciled to the source", status=201):
    body = {
        "company_id": ctx["company"],
        "period_id": ctx["period"]["id"],
        "account_code": code,
        "explanation": explanation,
    }
    if support is not None:
        body["supporting_balance_minor"] = support
    return api(ctx, user, "POST", BSR, body, status)


def test_the_overview_lists_every_balance_sheet_account_with_its_support(ctx):
    page = overview(ctx)
    assert page["company_id"] == ctx["company"]
    assert page["period"]["name"] == "Oct 2026" and page["period"]["end_date"] == "2026-10-31"
    assert page["period"]["status"] == "open"
    types = {r["account"]["account_type"] for r in page["rows"]}
    assert types == {"asset", "liability", "equity"}
    codes = [r["account"]["code"] for r in page["rows"]]
    assert codes == sorted(codes)
    bank = row_of(page, "1010")
    adjusted = next(
        f for f in D["expected"]["figures"] if f["figure"].startswith("Adjusted ledger")
    )
    assert bank["support_source"] == "bank_reconciliation" and bank["currency_code"] == "GBP"
    assert bank["gl_balance_minor"] == bank["supporting_balance_minor"] == adjusted["minor"]
    assert bank["difference_minor"] == 0 and "REC-UK-2026-" in bank["support_note"]
    assert bank["reconciliation"] is None and bank["allowed_actions"] == ["prepare"]
    suspense = row_of(page, "2900")
    assert suspense["support_source"] == "suspense_register"
    assert suspense["gl_balance_minor"] == suspense["supporting_balance_minor"] == -240000
    assert suspense["difference_minor"] == 0
    assert row_of(page, "1100")["support_source"] == "sub_ledger"
    assert row_of(page, "2100")["support_source"] == "sub_ledger"
    manual = row_of(page, "1190")
    assert manual["support_source"] == "manual" and manual["supporting_balance_minor"] is None
    assert manual["difference_minor"] is None and manual["allowed_actions"] == ["prepare"]
    other_bank = row_of(page, "1011")  # a bank account with no closed reconciliation
    assert (
        other_bank["support_source"] == "manual" or other_bank["supporting_balance_minor"] is None
    )


def test_an_account_without_a_closed_reconciliation_cannot_be_prepared(ctx):
    page = overview(ctx)
    # 1020 is the EUR account: it has no closed reconciliation for this period
    row = row_of(page, "1020")
    assert row["support_source"] == "bank_reconciliation"
    assert row["supporting_balance_minor"] is None and row["allowed_actions"] == []
    response = call(
        ctx,
        "james.holloway",
        "POST",
        BSR,
        {
            "company_id": ctx["company"],
            "period_id": ctx["period"]["id"],
            "account_code": "1020",
            "explanation": "Nothing to support it",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "bank_reconciliation_not_closed"


def test_a_bank_account_is_prepared_and_reviewed_by_two_people(ctx):
    record = prepare(ctx, "james.holloway", "1010")
    assert record["status"] == "prepared" and record["difference_minor"] == 0
    assert record["gl_balance_minor"] == record["supporting_balance_minor"]
    assert record["prepared_by"]["id"] == ctx["env"].user_ids["james.holloway"]
    assert record["explanation"] == "Reconciled to the source"
    assert record["reviewed_by"] is None and record["rejected_by"] is None
    page = overview(ctx, "richard.ashworth")
    row = row_of(page, "1010")
    assert row["reconciliation"]["id"] == record["id"] and row["allowed_actions"] == [
        "review",
        "reject",
    ]
    assert row_of(overview(ctx, "james.holloway"), "1010")["allowed_actions"] == []
    queue = api(ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"])
    (item,) = [i for i in queue["items"] if i["type"] == "bsr_review"]
    assert (item["id"], item["action"], item["period_id"]) == (
        record["id"],
        "review",
        ctx["period"]["id"],
    )
    assert item["number"] == "1010 Oct 2026"
    james_queue = api(ctx, "james.holloway", "GET", "/approvals", company_id=ctx["company"])
    assert not [i for i in james_queue["items"] if i["type"] == "bsr_review"]
    own = call(ctx, "james.holloway", "POST", f"{BSR}/{record['id']}/review")
    assert own.status_code == 403 and own.json()["detail"]["code"] == "forbidden"
    reviewed = api(ctx, "richard.ashworth", "POST", f"{BSR}/{record['id']}/review")
    assert reviewed["status"] == "reviewed"
    assert reviewed["reviewed_by"]["id"] == ctx["env"].user_ids["richard.ashworth"]
    assert reviewed["reviewed_at"] is not None
    after = row_of(overview(ctx, "richard.ashworth"), "1010")
    assert after["reconciliation"]["status"] == "reviewed" and after["allowed_actions"] == []
    again = call(ctx, "james.holloway", "POST", BSR, {
        "company_id": ctx["company"], "period_id": ctx["period"]["id"],
        "account_code": "1010", "explanation": "Again",
    })  # fmt: skip
    assert again.status_code == 409 and again.json()["detail"]["code"] == "reconciliation_exists"


def test_the_suspense_account_takes_its_figure_from_the_register(ctx):
    record = prepare(ctx, "james.holloway", "2900", explanation="Open suspense item BT-1004")
    assert record["gl_balance_minor"] == record["supporting_balance_minor"] == -240000
    assert record["difference_minor"] == 0
    twice = call(
        ctx,
        "james.holloway",
        "POST",
        BSR,
        {
            "company_id": ctx["company"],
            "period_id": ctx["period"]["id"],
            "account_code": "2900",
            "explanation": "A second live one",
        },
    )
    assert twice.status_code == 409 and twice.json()["detail"]["code"] == "reconciliation_exists"


def test_a_figure_typed_for_a_system_sourced_account_is_refused(ctx):
    typed = call(
        ctx,
        "james.holloway",
        "POST",
        BSR,
        {
            "company_id": ctx["company"],
            "period_id": ctx["period"]["id"],
            "account_code": "1100",
            "supporting_balance_minor": 1,
            "explanation": "Typed over the sub-ledger",
        },
    )
    assert typed.status_code == 422
    assert typed.json()["detail"]["code"] == "supporting_balance_not_editable"


def test_a_manual_account_needs_a_figure_and_an_explanation_and_review_needs_a_nil_difference(ctx):
    missing = call(
        ctx, "james.holloway", "POST", BSR,
        {"company_id": ctx["company"], "period_id": ctx["period"]["id"], "account_code": "1190",
         "explanation": "No figure given"},
    )  # fmt: skip
    assert missing.status_code == 422
    assert missing.json()["detail"]["code"] == "supporting_balance_required"
    short = call(
        ctx, "james.holloway", "POST", BSR,
        {"company_id": ctx["company"], "period_id": ctx["period"]["id"], "account_code": "1190",
         "supporting_balance_minor": 165000, "explanation": "abc"},
    )  # fmt: skip
    assert short.status_code == 422 and short.json()["detail"]["code"] == "explanation_required"
    gl = row_of(overview(ctx), "1190")["gl_balance_minor"]
    off = prepare(
        ctx, "james.holloway", "1190", gl - 5000, "Employee loan schedule, 50 pounds short"
    )
    assert off["difference_minor"] == 5000 and off["supporting_balance_minor"] == gl - 5000
    row = row_of(overview(ctx, "richard.ashworth"), "1190")
    assert row["supporting_balance_minor"] == gl - 5000 and row["difference_minor"] == 5000
    assert row["reconciliation"]["difference_minor"] == 5000
    assert row["allowed_actions"] == ["review", "reject"]  # the screen shows Review disabled
    refused = call(ctx, "richard.ashworth", "POST", f"{BSR}/{off['id']}/review")
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "difference_not_zero"
    assert refused.json()["detail"]["difference_minor"] == 5000
    rejected = api(
        ctx, "richard.ashworth", "POST", f"{BSR}/{off['id']}/reject", {"reason": "Fix the schedule"}
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "Fix the schedule"
    assert rejected["rejected_by"]["id"] == ctx["env"].user_ids["richard.ashworth"]
    after = row_of(overview(ctx, "james.holloway"), "1190")
    assert after["reconciliation"]["status"] == "rejected" and after["allowed_actions"] == [
        "prepare"
    ]
    assert after["supporting_balance_minor"] is None  # a rejected figure supports nothing
    right = prepare(ctx, "james.holloway", "1190", gl, "Employee loan schedule agrees")
    assert right["difference_minor"] == 0 and right["id"] != off["id"]
    assert (
        api(ctx, "richard.ashworth", "POST", f"{BSR}/{right['id']}/review")["status"] == "reviewed"
    )
    gone = call(
        ctx, "richard.ashworth", "POST", f"{BSR}/{off['id']}/reject", {"reason": "Already rejected"}
    )
    assert gone.status_code == 409 and gone.json()["detail"]["code"] == "invalid_status"


def test_the_preparer_cannot_review_or_reject_their_own_reconciliation(ctx):
    record = prepare(ctx, "dual.user", "1010")
    page = overview(ctx, "dual.user")
    assert row_of(page, "1010")["allowed_actions"] == []
    for path, body in (
        (f"{BSR}/{record['id']}/review", None),
        (f"{BSR}/{record['id']}/reject", {"reason": "My own work"}),
    ):
        response = call(ctx, "dual.user", "POST", path, body)
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "segregation_of_duties"


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"account_code": "5100"}, 422, "not_balance_sheet_account"),
        ({"account_code": "9999"}, 404, "not_found"),
    ],
)
def test_prepare_is_refused_for_a_profit_and_loss_or_unknown_account(ctx, overrides, status, code):
    body = {
        "company_id": ctx["company"],
        "period_id": ctx["period"]["id"],
        "account_code": "1190",
        "supporting_balance_minor": 1,
        "explanation": "Trying it",
    }
    response = call(ctx, "james.holloway", "POST", BSR, {**body, **overrides})
    assert response.status_code == status, response.text
    assert response.json()["detail"]["code"] == code


def test_a_future_period_cannot_be_reconciled_and_an_unknown_period_is_404(ctx):
    body = {
        "company_id": ctx["company"],
        "period_id": ctx["future"]["id"],
        "account_code": "1190",
        "supporting_balance_minor": 1,
        "explanation": "Not started",
    }
    response = call(ctx, "james.holloway", "POST", BSR, body)
    assert (
        response.status_code == 409
        and response.json()["detail"]["code"] == "period_not_reconcilable"
    )
    future_rows = overview(ctx, period=ctx["future"])["rows"]
    assert all("prepare" not in r["allowed_actions"] for r in future_rows)
    assert (
        call(ctx, "james.holloway", "POST", BSR, {**body, "period_id": 999999}).status_code == 404
    )
    assert (
        call(
            ctx, "james.holloway", "GET", BSR, company_id=ctx["company"], period_id=999999
        ).status_code
        == 404
    )


def test_permissions_and_companies(ctx):
    params = {"company_id": ctx["company"], "period_id": ctx["period"]["id"]}
    for user in ("sophie.hartley", "emma.whitfield"):
        assert call(ctx, user, "GET", BSR, **params).status_code in (200, 403)
    assert call(ctx, "sophie.hartley", "GET", BSR, **params).status_code == 403
    page = ok(call(ctx, "an.auditor", "GET", BSR, **params))
    assert all(r["allowed_actions"] == [] for r in page["rows"])
    assert call(ctx, "mieg.fc", "GET", BSR, **params).status_code == 404
    body = {
        "company_id": ctx["company"],
        "period_id": ctx["period"]["id"],
        "account_code": "1190",
        "supporting_balance_minor": 1,
        "explanation": "Not allowed",
    }
    for user, status in (
        ("an.auditor", 403),
        ("mieg.fc", 404),
        ("sophie.hartley", 403),
    ):
        assert call(ctx, user, "POST", BSR, body).status_code == status, user
    assert call(ctx, "james.holloway", "POST", f"{BSR}/999999/review").status_code == 404
    record = prepare(ctx, "james.holloway", "1010")
    assert call(ctx, "mieg.fc", "POST", f"{BSR}/{record['id']}/review").status_code == 404
    assert (
        call(
            ctx, "james.holloway", "POST", f"{BSR}/{record['id']}/reject", {"reason": "Not mine"}
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"company_id": "1"},
        {"period_id": 0},
        {"account_code": "10"},
        {"account_code": 1010},
        {"supporting_balance_minor": 1.5},
        {"supporting_balance_minor": "10"},
        {"supporting_balance_minor": 10**14},
        {"explanation": ""},
        {"explanation": "x" * 1001},
        {"explanation": "bad\x07text"},
        {"surplus": True},
    ],
)
def test_malformed_prepare_bodies_are_422(ctx, overrides):
    body = {
        "company_id": ctx["company"],
        "period_id": ctx["period"]["id"],
        "account_code": "1190",
        "supporting_balance_minor": 1,
        "explanation": "Valid text",
    }
    response = call(ctx, "james.holloway", "POST", BSR, {**body, **overrides})
    assert response.status_code == 422, response.text


# --- the approvals queue for the other Day 4 documents ---------------------------------------


def test_the_queue_is_empty_for_the_closed_bar_reconciliation(ctx):
    for user in ("richard.ashworth", "alison.crowther", "harriet.lowe"):
        queue = api(ctx, user, "GET", "/approvals", company_id=ctx["company"])
        assert [
            i
            for i in queue["items"]
            if i["type"].startswith(("bank", "reconciliation", "suspense", "bsr", "opening"))
        ] == []
    assert bar_journeys.D["scenario_id"] == "D"
