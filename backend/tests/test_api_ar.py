"""Accounts receivable API: customers, invoices with retention, receipts, debtor ageing and
statements. Permissions per role, per-company isolation, SoD, status and validation errors,
allowed_actions per caller, pagination and search."""

import api_factories
import pytest
from api_factories import make_user

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
api = api_factories.api

CUSTOMER = {
    "code": "CUS-UK-TESTCO",
    "name": "Test Customer Ltd",
    "country_code": "GB",
    "currency_code": "GBP",
    "payment_terms_days": 30,
    "credit_limit_minor": 5000000,
}


# --- customers ------------------------------------------------------------------------------


def test_customer_list_search_filter_and_paging(api):
    page = api.get("emma.whitfield", "/customers", company_id=api.mcuk, limit=3)
    assert len(page["items"]) == 3 and page["total"] > 3
    assert (
        api.get("emma.whitfield", "/customers", company_id=api.mcuk, search="thameside")["total"]
        == 1
    )
    assert (
        api.get("emma.whitfield", "/customers", company_id=api.mcuk, search="CUS-NL-NOORD")[
            "items"
        ][0]["currency_code"]
        == "EUR"
    )
    inactive = api.get("emma.whitfield", "/customers", company_id=api.mcuk, status="inactive")
    assert not any(c["is_active"] for c in inactive["items"])
    assert (
        api.call("emma.whitfield", "GET", "/customers", company_id=api.mcuk, limit=500).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("emma.whitfield", 200),
        ("james.holloway", 200),
        ("hannah.doyle", 200),
        ("harriet.lowe", 200),
        ("samuel.fenwick", 200),
        ("sophie.hartley", 403),
        ("michael.brennan", 403),
        ("callum.reid", 403),
        ("daniel.pryor", 403),
    ],
)
def test_customer_reads_follow_ar_read(api, user, status):
    assert api.call(user, "GET", "/customers", company_id=api.mcuk).status_code == status


def test_customer_create_update_permissions_and_conflicts(api):
    body = {"company_id": api.mcuk, **CUSTOMER}
    for user in ("hannah.doyle", "samuel.fenwick", "sophie.hartley", "richard.ashworth"):
        assert api.err(user, "POST", "/customers", body) == "forbidden"
    created = api.ok("emma.whitfield", "POST", "/customers", body, 201)
    assert created["credit_limit_minor"] == 5000000 and created["allowed_actions"] == ["edit"]
    assert api.err("james.holloway", "POST", "/customers", body, 409) == "code_in_use"
    assert (
        api.err("james.holloway", "POST", "/customers", {**body, "code": "CUS-UK-OTHER"}, 409)
        == "name_in_use"
    )
    updated = api.ok(
        "james.holloway",
        "PUT",
        f"/customers/{created['id']}",
        {"payment_terms_days": 60, "credit_limit_minor": None},
    )
    assert updated["payment_terms_days"] == 60 and updated["credit_limit_minor"] is None
    assert (
        api.err("hannah.doyle", "PUT", f"/customers/{created['id']}", {"name": "X Ltd"})
        == "forbidden"
    )
    assert (
        api.err(
            "emma.whitfield", "PUT", f"/customers/{created['id']}", {"code": "CUS-UK-NEWCD"}, 422
        )
        == "immutable_field"
    )
    assert api.get("hannah.doyle", f"/customers/{created['id']}")["allowed_actions"] == []
    assert (
        api.err("jurgen.hoffmann", "PUT", f"/customers/{created['id']}", {"name": "Z Ltd"}, 404)
        == "not_found"
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"code": "CUS-UK-bad"},
        {"code": "SUP-UK-TESTCO"},
        {"country_code": "UK1"},
        {"payment_terms_days": -1},
        {"credit_limit_minor": -5},
        {"credit_limit_minor": 10**14},
        {"credit_limit_minor": 1.5},
        {"name": "ctl\x1fchar"},
        {"surprise": True},
    ],
)
def test_customer_create_validation_is_a_422(api, patch):
    body = {"company_id": api.mcuk, **CUSTOMER, **patch}
    assert api.call("emma.whitfield", "POST", "/customers", body).status_code == 422


def test_customer_isolation_between_companies(api):
    thames = api.get("emma.whitfield", "/customers", company_id=api.mcuk, search="THAMES")["items"][
        0
    ]
    assert api.err("jurgen.hoffmann", "GET", f"/customers/{thames['id']}", None, 404) == "not_found"
    assert (
        api.err("jurgen.hoffmann", "GET", f"/customers/{thames['id']}/statement", None, 404)
        == "not_found"
    )
    assert (
        api.err("jurgen.hoffmann", "GET", "/customers", None, 404, company_id=api.mcuk)
        == "not_found"
    )
    assert (
        api.err("jurgen.hoffmann", "POST", "/customers", {"company_id": api.mcuk, **CUSTOMER}, 404)
        == "not_found"
    )
    assert api.get("nicholas.ashdown", f"/customers/{thames['id']}")["code"] == "CUS-UK-THAMES"


# --- customer invoices ----------------------------------------------------------------------


def test_invoice_retention_is_half_up_and_amount_due_is_gross_less_retention(api):
    invoice = api.customer_invoice(amount=1000010, retention="7.5", approve=False)
    assert invoice["gross_minor"] == 1000010
    assert invoice["retention_rate"] == "7.5"
    assert invoice["retention_minor"] == 75001  # 75000.75 rounds up
    assert invoice["amount_due_minor"] == 1000010 - 75001
    assert invoice["due_date"] == "2026-11-08" and invoice["exchange_rate"] == "1.0000"
    assert invoice["lines"][0]["account"]["code"] == "4000"
    assert (
        invoice["outstanding_minor"] == 0 and invoice["retention_held_minor"] == 0
    )  # not approved yet
    approved = api.customer_invoice(amount=1000010, retention="7.5", date="2026-10-10")
    assert approved["outstanding_minor"] == approved["amount_due_minor"]
    assert approved["retention_held_minor"] == 75001


def test_invoice_lifecycle_posts_dr_1100_dr_1110_cr_4000(api):
    invoice = api.customer_invoice(
        amount=2000000, retention="5", approve=False, number="INV-UK-9001"
    )
    assert invoice["invoice_number"] == "INV-UK-9001"
    assert invoice["allowed_actions"] == ["edit", "submit", "cancel"]
    assert api.get("james.holloway", f"/customer-invoices/{invoice['id']}")["allowed_actions"] == []
    api.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/submit")
    assert api.get("emma.whitfield", f"/customer-invoices/{invoice['id']}")["allowed_actions"] == [
        "cancel"
    ]
    assert api.get("james.holloway", f"/customer-invoices/{invoice['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    approved = api.post("james.holloway", f"/customer-invoices/{invoice['id']}/approve")
    assert approved["status"] == "approved" and approved["allowed_actions"] == []
    journal = api.get("richard.ashworth", f"/journals/{approved['journal']['id']}")
    assert [
        (ln["account"]["code"], ln["side"], ln["functional_amount_minor"])
        for ln in journal["lines"]
    ] == [
        ("1100", "Dr", 1900000),
        ("1110", "Dr", 100000),
        ("4000", "Cr", 2000000),
    ]
    assert journal["source_document"] == {
        "type": "customer_invoice",
        "id": approved["id"],
        "number": "INV-UK-9001",
    }
    assert journal["lines"][1]["project"]["code"] == "TIU"


def test_invoice_numbers_follow_the_series_and_validate_a_manual_number(api):
    first = api.customer_invoice(approve=False)
    second = api.customer_invoice(approve=False)
    assert first["invoice_number"].startswith("INV-UK-")
    assert int(second["invoice_number"][-4:]) == int(first["invoice_number"][-4:]) + 1
    bad = api.customer_invoice_body(number="INV-1195")
    assert api.err("emma.whitfield", "POST", "/customer-invoices", bad, 422) == "invalid_number"
    taken = api.customer_invoice_body(number=first["invoice_number"])
    assert api.err("emma.whitfield", "POST", "/customer-invoices", taken, 409) == "number_in_use"


def test_invoice_update_reject_cancel_and_status_errors(api):
    invoice = api.customer_invoice(amount=500000, approve=False)
    body = api.customer_invoice_body(amount=700000, retention="10", description="changed")
    updated = api.ok("emma.whitfield", "PUT", f"/customer-invoices/{invoice['id']}", body)
    assert updated["gross_minor"] == 700000 and updated["retention_minor"] == 70000
    assert (
        api.err("hannah.doyle", "PUT", f"/customer-invoices/{invoice['id']}", body) == "forbidden"
    )
    assert (
        api.err("james.holloway", "POST", f"/customer-invoices/{invoice['id']}/approve", None, 409)
        == "invalid_status"
    )
    api.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/submit")
    assert (
        api.err("emma.whitfield", "PUT", f"/customer-invoices/{invoice['id']}", body, 409)
        == "invalid_status"
    )
    rejected = api.ok(
        "james.holloway",
        "POST",
        f"/customer-invoices/{invoice['id']}/reject",
        {"reason": "not certified"},
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "not certified"
    assert api.get("emma.whitfield", f"/customer-invoices/{invoice['id']}")["allowed_actions"] == [
        "cancel"
    ]
    assert (
        api.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/cancel")["status"]
        == "cancelled"
    )
    approved = api.customer_invoice()
    assert (
        api.err("emma.whitfield", "POST", f"/customer-invoices/{approved['id']}/cancel", None, 409)
        == "invalid_status"
    )


def test_invoice_validation_errors(api):
    base = api.customer_invoice_body(retention="5")
    assert (
        api.err("emma.whitfield", "POST", "/customer-invoices", {**base, "project_code": None}, 422)
        == "retention_needs_project"
    )
    assert (
        api.err(
            "emma.whitfield", "POST", "/customer-invoices", {**base, "retention_rate": "25"}, 422
        )
        == "invalid_retention_rate"
    )
    assert (
        api.err(
            "emma.whitfield",
            "POST",
            "/customer-invoices",
            {**base, "customer_code": "CUS-UK-NOSUCH"},
            422,
        )
        == "unknown_customer"
    )
    wrong_project = {
        **base,
        "lines": [{"description": "x", "project_code": "NOPE", "amount_minor": 100}],
    }
    assert (
        api.err("emma.whitfield", "POST", "/customer-invoices", wrong_project, 422)
        == "unknown_project"
    )
    eur = api.customer_invoice_body(customer="CUS-NL-NOORD", date="2026-10-12")
    detail = api.call("emma.whitfield", "POST", "/customer-invoices", eur).json()["detail"]
    assert detail["code"] == "rate_not_found" and detail["rate_date"] == "2026-10-12"
    for patch in (
        {"retention_rate": "5.555"},
        {"retention_rate": "abc"},
        {"retention_rate": 5},
        {"lines": []},
        {"lines": [{"description": "x", "project_code": "TIU", "amount_minor": 0}]},
        {"lines": [{"description": "x", "project_code": "TIU", "amount_minor": 1.5}]},
        {"invoice_date": "2026-13-45"},
        {"contract_reference": "x" * 51},
    ):
        assert (
            api.call("emma.whitfield", "POST", "/customer-invoices", {**base, **patch}).status_code
            == 422
        )
    old = api.customer_invoice(date="2026-09-15", approve=False)
    assert (
        api.err("emma.whitfield", "POST", f"/customer-invoices/{old['id']}/submit", None, 409)
        == "period_not_open"
    )


def test_invoice_permissions_sod_and_isolation(api):
    invoice = api.customer_invoice(approve=False)
    api.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/submit")
    for user in ("emma.whitfield", "hannah.doyle", "sophie.hartley", "samuel.fenwick"):
        assert api.err(user, "POST", f"/customer-invoices/{invoice['id']}/approve") == "forbidden"
    for user in ("sophie.hartley", "michael.brennan", "callum.reid"):
        assert api.call(user, "GET", f"/customer-invoices/{invoice['id']}").status_code == 403
    body = api.customer_invoice_body()
    for user in ("samuel.fenwick", "sophie.hartley", "richard.ashworth"):
        assert api.err(user, "POST", "/customer-invoices", body) == "forbidden"
    assert api.ok("hannah.doyle", "POST", "/customer-invoices", body, 201)["status"] == "draft"
    make_user(api.env, "dual.ar", [("AR_OFFICER", "MCUK"), ("FC", "MCUK")])
    own = api.ok("dual.ar", "POST", "/customer-invoices", body, 201)
    api.post("dual.ar", f"/customer-invoices/{own['id']}/submit")
    assert api.get("dual.ar", f"/customer-invoices/{own['id']}")["allowed_actions"] == ["cancel"]
    assert (
        api.err("dual.ar", "POST", f"/customer-invoices/{own['id']}/approve")
        == "segregation_of_duties"
    )
    assert (
        api.err("dual.ar", "POST", f"/customer-invoices/{own['id']}/reject", {"reason": "mine"})
        == "segregation_of_duties"
    )
    for method, path in (
        ("GET", f"/customer-invoices/{invoice['id']}"),
        ("POST", f"/customer-invoices/{invoice['id']}/approve"),
        ("POST", f"/customer-invoices/{invoice['id']}/submit"),
    ):
        assert api.err("jurgen.hoffmann", method, path, None, 404) == "not_found"
    assert (
        api.err("jurgen.hoffmann", "GET", "/customer-invoices", None, 404, company_id=api.mcuk)
        == "not_found"
    )
    assert api.err("jurgen.hoffmann", "POST", "/customer-invoices", body, 404) == "not_found"


def test_invoice_list_filters_searches_and_pages(api):
    api.customer_invoice(amount=100000)
    api.customer_invoice(amount=200000, customer="CUS-UK-HARBR", approve=False)
    assert api.get("emma.whitfield", "/customer-invoices", company_id=api.mcuk)["total"] == 2
    assert (
        api.get("emma.whitfield", "/customer-invoices", company_id=api.mcuk, status="draft")[
            "total"
        ]
        == 1
    )
    assert (
        api.get("emma.whitfield", "/customer-invoices", company_id=api.mcuk, search="harbour")[
            "total"
        ]
        == 1
    )
    assert (
        api.get(
            "emma.whitfield",
            "/customer-invoices",
            company_id=api.mcuk,
            customer_code="CUS-UK-THAMES",
        )["total"]
        == 1
    )
    page = api.get("emma.whitfield", "/customer-invoices", company_id=api.mcuk, limit=1, offset=1)
    assert len(page["items"]) == 1 and page["total"] == 2


# --- receipts -------------------------------------------------------------------------------


def test_receipt_lifecycle_partial_then_full_settlement(api):
    invoice = api.customer_invoice(amount=1000000)
    first = api.receipt(invoice, amount=400000, approve=False)
    assert (
        first["status"] == "draft"
        and first["allocations"][0]["invoice_number"] == invoice["invoice_number"]
    )
    assert first["receipt_number"].startswith("RCT-UK-") and first["allowed_actions"] == [
        "edit",
        "submit",
    ]
    assert api.get("richard.ashworth", f"/customer-receipts/{first['id']}")["allowed_actions"] == []
    api.post("emma.whitfield", f"/customer-receipts/{first['id']}/submit")
    assert api.get("richard.ashworth", f"/customer-receipts/{first['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    approved = api.post("richard.ashworth", f"/customer-receipts/{first['id']}/approve")
    assert approved["status"] == "approved" and approved["journal"]["journal_number"].startswith(
        "AR-UK-"
    )
    journal = api.get("richard.ashworth", f"/journals/{approved['journal']['id']}")
    assert [(ln["account"]["code"], ln["side"]) for ln in journal["lines"]] == [
        ("1010", "Dr"),
        ("1100", "Cr"),
    ]
    assert journal["source_document"]["type"] == "customer_receipt"
    after = api.get("emma.whitfield", f"/customer-invoices/{invoice['id']}")
    assert (after["received_minor"], after["outstanding_minor"]) == (400000, 600000)
    assert after["receipts"][0]["receipt_number"] == approved["receipt_number"]
    api.receipt(after, amount=600000)
    done = api.get("emma.whitfield", f"/customer-invoices/{invoice['id']}")
    assert done["outstanding_minor"] == 0 and len(done["receipts"]) == 2


def test_receipt_in_a_foreign_currency_books_realised_fx_to_7100(api):
    invoice = api.customer_invoice(customer="CUS-NL-NOORD", date="2026-10-05", amount=12500000)
    assert invoice["currency_code"] == "EUR" and invoice["exchange_rate"] == "0.8650"
    assert invoice["outstanding_functional_minor"] == 10812500
    receipt = api.receipt(invoice, date="2026-10-26", customer="CUS-NL-NOORD", currency="EUR")
    assert receipt["receipt_rate"] == "0.8700" and receipt["functional_amount_minor"] == 10875000
    assert receipt["realised_fx_minor"] == 62500 and receipt["realised_fx_direction"] == "gain"
    journal = api.get("richard.ashworth", f"/journals/{receipt['journal']['id']}")
    by_account = {ln["account"]["code"]: ln for ln in journal["lines"]}
    assert (
        by_account["7100"]["side"] == "Cr"
        and by_account["7100"]["functional_amount_minor"] == 62500
    )
    assert by_account["1010"]["functional_amount_minor"] == 10875000
    assert by_account["1100"]["transaction_amount_minor"] == 12500000
    assert (
        api.get("richard.ashworth", "/ledger", company_id=api.mcuk, account_code="1100")[
            "closing_balance_minor"
        ]
        == 0
    )


def test_receipt_validation_errors(api):
    invoice = api.customer_invoice(amount=1000000)
    base = {
        "company_id": api.mcuk,
        "customer_code": "CUS-UK-THAMES",
        "receipt_date": "2026-10-30",
        "amount_minor": 1000000,
        "currency_code": "GBP",
        "payer_reference": "REF",
        "allocations": [{"invoice_id": invoice["id"], "amount_minor": 1000000}],
    }
    over = {
        **base,
        "amount_minor": 1000001,
        "allocations": [{"invoice_id": invoice["id"], "amount_minor": 1000001}],
    }
    assert api.err("emma.whitfield", "POST", "/customer-receipts", over, 422) == "over_allocated"
    short = {**base, "allocations": [{"invoice_id": invoice["id"], "amount_minor": 900000}]}
    assert (
        api.err("emma.whitfield", "POST", "/customer-receipts", short, 422) == "allocation_mismatch"
    )
    other_customer = {**base, "customer_code": "CUS-UK-HARBR"}
    assert (
        api.err("emma.whitfield", "POST", "/customer-receipts", other_customer, 422)
        == "unknown_invoice"
    )
    wrong_currency = {**base, "currency_code": "EUR", "receipt_date": "2026-10-26"}
    assert (
        api.err("emma.whitfield", "POST", "/customer-receipts", wrong_currency, 422)
        == "currency_mismatch"
    )
    unknown = {**base, "allocations": [{"invoice_id": 999999, "amount_minor": 1000000}]}
    assert (
        api.err("emma.whitfield", "POST", "/customer-receipts", unknown, 422) == "unknown_invoice"
    )
    for patch in (
        {"allocations": []},
        {"payer_reference": ""},
        {"payer_reference": "x" * 51},
        {"amount_minor": "1000000"},
        {"currency_code": "gbp"},
        {"receipt_date": "30/10/2026"},
    ):
        assert (
            api.call("emma.whitfield", "POST", "/customer-receipts", {**base, **patch}).status_code
            == 422
        )
    draft = api.customer_invoice(approve=False)
    not_approved = {**base, "allocations": [{"invoice_id": draft["id"], "amount_minor": 1000000}]}
    assert (
        api.err("emma.whitfield", "POST", "/customer-receipts", not_approved, 422)
        == "invoice_not_approved"
    )


def test_receipt_update_reject_permissions_sod_and_isolation(api):
    invoice = api.customer_invoice(amount=1000000)
    receipt = api.receipt(invoice, amount=300000, approve=False)
    body = {
        "company_id": api.mcuk,
        "customer_code": "CUS-UK-THAMES",
        "receipt_date": "2026-10-30",
        "amount_minor": 350000,
        "currency_code": "GBP",
        "payer_reference": "NEW REF",
        "allocations": [{"invoice_id": invoice["id"], "amount_minor": 350000}],
    }
    updated = api.ok("emma.whitfield", "PUT", f"/customer-receipts/{receipt['id']}", body)
    assert updated["amount_minor"] == 350000 and updated["payer_reference"] == "NEW REF"
    assert (
        api.err("harriet.lowe", "PUT", f"/customer-receipts/{receipt['id']}", body) == "forbidden"
    )
    api.post("emma.whitfield", f"/customer-receipts/{receipt['id']}/submit")
    assert (
        api.err("emma.whitfield", "PUT", f"/customer-receipts/{receipt['id']}", body, 409)
        == "invalid_status"
    )
    for user in ("emma.whitfield", "harriet.lowe", "hannah.doyle", "samuel.fenwick"):
        assert api.err(user, "POST", f"/customer-receipts/{receipt['id']}/approve") == "forbidden"
    rejected = api.ok(
        "richard.ashworth",
        "POST",
        f"/customer-receipts/{receipt['id']}/reject",
        {"reason": "wrong payer"},
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "wrong payer"
    assert (
        api.get("richard.ashworth", f"/customer-invoices/{invoice['id']}")["outstanding_minor"]
        == 1000000
    )
    make_user(api.env, "dual.rec", [("AR_OFFICER", "MCUK"), ("FC", "MCUK")])
    own = api.ok(
        "dual.rec",
        "POST",
        "/customer-receipts",
        {
            **body,
            "amount_minor": 100000,
            "allocations": [{"invoice_id": invoice["id"], "amount_minor": 100000}],
        },
        201,
    )
    api.post("dual.rec", f"/customer-receipts/{own['id']}/submit")
    assert api.get("dual.rec", f"/customer-receipts/{own['id']}")["allowed_actions"] == []
    assert (
        api.err("dual.rec", "POST", f"/customer-receipts/{own['id']}/approve")
        == "segregation_of_duties"
    )
    assert (
        api.err("dual.rec", "POST", f"/customer-receipts/{own['id']}/reject", {"reason": "mine"})
        == "segregation_of_duties"
    )
    for method, path in (
        ("GET", f"/customer-receipts/{own['id']}"),
        ("POST", f"/customer-receipts/{own['id']}/approve"),
    ):
        assert api.err("jurgen.hoffmann", method, path, None, 404) == "not_found"
    assert api.err("jurgen.hoffmann", "POST", "/customer-receipts", body, 404) == "not_found"
    for user in ("sophie.hartley", "callum.reid"):
        assert api.call(user, "GET", f"/customer-receipts/{own['id']}").status_code == 403


def test_receipt_list_filters_and_searches(api):
    invoice = api.customer_invoice(amount=1000000)
    api.receipt(invoice, amount=100000)
    api.receipt(
        api.get("emma.whitfield", f"/customer-invoices/{invoice['id']}"),
        amount=200000,
        approve=False,
    )
    assert api.get("emma.whitfield", "/customer-receipts", company_id=api.mcuk)["total"] == 2
    assert (
        api.get("emma.whitfield", "/customer-receipts", company_id=api.mcuk, status="approved")[
            "total"
        ]
        == 1
    )
    assert (
        api.get("emma.whitfield", "/customer-receipts", company_id=api.mcuk, search="thameside")[
            "total"
        ]
        == 2
    )
    assert (
        api.get(
            "emma.whitfield",
            "/customer-receipts",
            company_id=api.mcuk,
            search="TEST PAYER",
            limit=1,
        )["total"]
        == 2
    )


# --- ageing and statements ------------------------------------------------------------------


def test_debtor_ageing_buckets_and_retention_held_separately(api):
    due_dates = {
        "not_due": "2026-12-31",
        "1_30": "2026-12-15",
        "31_60": "2026-11-30",
        "61_90": "2026-10-31",
        "over_90": "2026-10-01",
    }
    for index, (bucket, due) in enumerate(due_dates.items(), start=1):
        invoice = api.customer_invoice(
            amount=index * 100000,
            date="2026-10-01",
            due_date=due,
            retention="10" if bucket == "61_90" else "0",
        )
        assert invoice["due_date"] == due
    ageing = api.get("emma.whitfield", "/debtor-ageing", company_id=api.mcuk, as_at="2026-12-31")
    assert ageing["as_at"] == "2026-12-31" and ageing["functional_currency"] == "GBP"
    assert ageing["buckets"] == ["not_due", "1_30", "31_60", "61_90", "over_90"]
    totals = ageing["bucket_totals_functional_minor"]
    assert totals == {
        "not_due": 100000,
        "1_30": 200000,
        "31_60": 300000,
        "61_90": 360000,
        "over_90": 500000,
    }
    assert ageing["retention_held_functional_minor"] == 40000
    assert ageing["outstanding_functional_minor"] == sum(totals.values())
    customer = ageing["customers"][0]
    assert customer["customer_code"] == "CUS-UK-THAMES" and len(customer["rows"]) == 5
    assert {row["bucket"] for row in customer["rows"]} == set(due_dates)
    assert "retention" in ageing["retention_note"].lower()
    early = api.get("emma.whitfield", "/debtor-ageing", company_id=api.mcuk, as_at="2026-10-02")
    assert early["bucket_totals_functional_minor"]["over_90"] == 0
    assert api.get("emma.whitfield", "/debtor-ageing", company_id=api.mcuk)["as_at"] == "2026-11-16"


def test_ageing_nets_receipts_and_validates_inputs(api):
    invoice = api.customer_invoice(amount=1000000, due_date="2026-10-20")
    api.receipt(invoice, amount=1000000)
    ageing = api.get("emma.whitfield", "/debtor-ageing", company_id=api.mcuk, as_at="2026-11-16")
    assert ageing["outstanding_functional_minor"] == 0 and ageing["customers"][0]["rows"] == []
    for params in ({"as_at": "not-a-date"}, {"as_at": "1999-01-01"}, {"company_id": 0}):
        query = {"company_id": api.mcuk, **params}
        assert api.call("emma.whitfield", "GET", "/debtor-ageing", **query).status_code == 422
    assert (
        api.err("jurgen.hoffmann", "GET", "/debtor-ageing", None, 404, company_id=api.mcuk)
        == "not_found"
    )
    assert (
        api.err("sophie.hartley", "GET", "/debtor-ageing", None, 403, company_id=api.mcuk)
        == "forbidden"
    )


def test_customer_statement_opening_entries_and_closing_balance(api):
    thames = api.get("emma.whitfield", "/customers", company_id=api.mcuk, search="THAMES")["items"][
        0
    ]
    early = api.customer_invoice(amount=1000000, date="2026-10-02", retention="10")
    api.customer_invoice(amount=500000, date="2026-10-20")
    api.receipt(early, amount=400000, date="2026-10-25")
    statement = api.get(
        "emma.whitfield",
        f"/customers/{thames['id']}/statement",
        date_from="2026-10-10",
        date_to="2026-10-31",
    )
    assert statement["opening_balance_minor"] == 900000  # the first invoice's amount due
    assert [(e["kind"], e["debit_minor"], e["credit_minor"]) for e in statement["entries"]] == [
        ("invoice", 500000, 0),
        ("receipt", 0, 400000),
    ]
    assert [e["balance_minor"] for e in statement["entries"]] == [1400000, 1000000]
    assert statement["closing_balance_minor"] == 1000000
    assert statement["retention_held_minor"] == 100000 and statement["currency_code"] == "GBP"
    default = api.get("emma.whitfield", f"/customers/{thames['id']}/statement")
    assert default["date_to"] == "2026-11-16" and default["date_from"] == "2026-01-01"
    bad = api.err(
        "emma.whitfield",
        "GET",
        f"/customers/{thames['id']}/statement",
        None,
        422,
        date_from="2026-12-01",
        date_to="2026-01-01",
    )
    assert bad == "invalid_date_range"
    assert (
        api.err("sophie.hartley", "GET", f"/customers/{thames['id']}/statement", None, 403)
        == "forbidden"
    )
