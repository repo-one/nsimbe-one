"""Day 3 API cross-cutting checks: per-company permissions in /auth/me, the approvals queue,
exchange rates, auditor read-only, malformed input (no 500), audit rows for every write path and
the GL drill-down from a journal to its source document."""

import api_factories
import pytest
from api_factories import make_user
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
api = api_factories.api

ITEM_KEYS = {
    "type",
    "id",
    "number",
    "counterparty",
    "amount_minor",
    "currency_code",
    "submitted_at",
    "action",
}


# --- /auth/me permissions_by_company ----------------------------------------------------------


def test_permissions_by_company_is_the_union_of_group_and_company_grants(api):
    me = api.get("sophie.hartley", "/auth/me")
    assert set(me["permissions_by_company"]) == {str(api.mcuk)}
    mcuk = me["permissions_by_company"][str(api.mcuk)]
    assert "ap.invoices.prepare" in mcuk and "ap.invoices.approve" not in mcuk
    assert mcuk == sorted(mcuk) and set(mcuk) <= set(me["permissions"])

    group = api.get("nicholas.ashdown", "/auth/me")
    assert set(group["permissions_by_company"]) == {
        str(api.mcuk),
        str(api.mieg),
        str(api.env.company_ids["MPME"]),
    }
    assert len({tuple(v) for v in group["permissions_by_company"].values()}) == 1  # same everywhere
    assert "ap.payments.release" in group["permissions_by_company"][str(api.mieg)]

    make_user(api.env, "split.user", [("FC", "MIEG"), ("AP_OFFICER", "MCUK")])
    split = api.get("split.user", "/auth/me")
    by_company = split["permissions_by_company"]
    assert set(by_company) == {str(api.mcuk), str(api.mieg)}
    assert "ap.invoices.approve" in by_company[str(api.mieg)]
    assert "ap.invoices.prepare" not in by_company[str(api.mieg)]
    assert "ap.invoices.prepare" in by_company[str(api.mcuk)]
    assert "ap.invoices.approve" not in by_company[str(api.mcuk)]
    assert {"ap.invoices.approve", "ap.invoices.prepare"} <= set(split["permissions"])

    make_user(api.env, "treasury.ap", [("TREASURY_ANALYST", None), ("AP_OFFICER", "MCUK")])
    mixed = api.get("treasury.ap", "/auth/me")["permissions_by_company"]
    assert (
        "ap.payments.release" in mixed[str(api.mieg)]
        and "ap.invoices.prepare" not in mixed[str(api.mieg)]
    )
    assert {"ap.payments.release", "ap.invoices.prepare"} <= set(mixed[str(api.mcuk)])


def test_a_permission_held_in_another_company_does_not_count(api):
    make_user(api.env, "split.user", [("FC", "MIEG"), ("AP_OFFICER", "MCUK")])
    invoice = api.invoice(number="SPLIT-1", submit=True)
    assert (
        api.err("split.user", "POST", f"/supplier-invoices/{invoice['id']}/approve") == "forbidden"
    )
    assert api.get("split.user", f"/supplier-invoices/{invoice['id']}")["allowed_actions"] == []
    assert (
        api.call("split.user", "GET", "/supplier-invoices", company_id=api.mieg).status_code == 200
    )
    assert api.err("split.user", "POST", "/payment-batches/1/approve", None, 404) == "not_found"


# --- approvals queue --------------------------------------------------------------------------


def pending_everything(api):
    """One pending document of every kind, prepared by someone other than the deciders."""
    out = {"po": api.po(approve=False)}
    api.post("hannah.doyle", f"/purchase-orders/{out['po']['id']}/submit")
    out["invoice"] = api.invoice(number="Q-INV", amount=77000, submit=True)
    approved = api.invoice(number="Q-INV2", amount=90000, approve=True)
    note = api.ok(
        "sophie.hartley",
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": approved["id"],
            "credit_note_number": "Q-CN",
            "credit_note_date": "2026-10-12",
            "amount_minor": 1000,
            "reason": "returns",
        },
        201,
    )
    api.post("sophie.hartley", f"/supplier-credit-notes/{note['id']}/submit")
    out["note"] = note
    other = api.invoice(number="Q-INV3", supplier="SUP-UK-NORTH", amount=30000, approve=True)
    out["pending_batch"] = api.batch({"SUP-UK-NORTH": [other["id"]]}, stage="submitted")
    third = api.invoice(number="Q-INV4", supplier="SUP-UK-APEX", amount=40000, approve=True)
    out["approved_batch"] = api.batch({"SUP-UK-APEX": [third["id"]]}, stage="approved")
    assignment = api.get(
        "hannah.doyle", "/contractor-assignments", company_id=api.mcuk, search="031"
    )["items"][0]
    out["sheet"] = api.ok(
        "hannah.doyle",
        "POST",
        "/timesheets",
        {
            "company_id": api.mcuk,
            "assignment_id": assignment["id"],
            "period_start": "2026-10-05",
            "period_end": "2026-10-11",
            "submitted_date": "2026-10-12",
            "lines": [{"week_start": "2026-10-05", "hours": "40.00"}],
        },
        201,
    )
    out["customer_invoice"] = api.customer_invoice(amount=500000, approve=False)
    api.post("emma.whitfield", f"/customer-invoices/{out['customer_invoice']['id']}/submit")
    paid = api.customer_invoice(amount=300000, date="2026-10-10")
    out["receipt"] = api.receipt(paid, amount=100000, approve=False)
    api.post("emma.whitfield", f"/customer-receipts/{out['receipt']['id']}/submit")
    return out


def queue(api, user, company=None):
    return api.get(user, "/approvals", company_id=company or api.mcuk)


def test_approvals_queue_lists_what_the_caller_can_decide_and_never_their_own(api):
    docs = pending_everything(api)
    james = queue(api, "james.holloway")
    assert james["company_id"] == api.mcuk and james["total"] == len(james["items"])
    assert {tuple(sorted(item)) for item in james["items"]} == {tuple(sorted(ITEM_KEYS))}
    kinds = {(i["type"], i["number"]): i for i in james["items"]}
    assert ("purchase_order", docs["po"]["po_number"]) in kinds
    assert ("supplier_invoice", "Q-INV") in kinds
    assert ("supplier_credit_note", "Q-CN") in kinds
    assert ("payment_batch", docs["pending_batch"]["batch_number"]) in kinds
    assert ("customer_invoice", docs["customer_invoice"]["invoice_number"]) in kinds
    assert ("customer_receipt", docs["receipt"]["receipt_number"]) in kinds
    assert not any(t == "timesheet" for t, _ in kinds)  # james is not the named approver
    assert not any(t == "payment_batch" and i["action"] == "release" for (t, _), i in kinds.items())
    invoice = kinds[("supplier_invoice", "Q-INV")]
    assert invoice["amount_minor"] == 77000 and invoice["currency_code"] == "GBP"
    assert invoice["counterparty"] == "Kestrel Scaffolding Ltd" and invoice["action"] == "approve"
    assert invoice["submitted_at"] is not None and invoice["id"] == docs["invoice"]["id"]
    receipt = kinds[("customer_receipt", docs["receipt"]["receipt_number"])]
    assert (
        receipt["amount_minor"] == 100000
        and receipt["counterparty"] == "Thameside Developments Ltd"
    )
    batch = kinds[("payment_batch", docs["pending_batch"]["batch_number"])]
    assert batch["counterparty"] == "1 payment" and batch["amount_minor"] == 30000

    michael = queue(api, "michael.brennan")
    assert [(i["type"], i["number"], i["action"]) for i in michael["items"]] == [
        ("timesheet", docs["sheet"]["timesheet_number"], "approve")
    ]
    assert (
        michael["items"][0]["amount_minor"] == 250000
        and michael["items"][0]["counterparty"] == "Okafor Site Services Ltd"
    )

    harriet = queue(api, "harriet.lowe")
    assert [(i["type"], i["number"], i["action"]) for i in harriet["items"]] == [
        ("payment_batch", docs["approved_batch"]["batch_number"], "release")
    ]
    for nobody in (
        "sophie.hartley",
        "emma.whitfield",
        "hannah.doyle",
        "samuel.fenwick",
        "callum.reid",
    ):
        assert queue(api, nobody)["items"] == []


def test_approvals_exclude_the_callers_own_documents_and_shrink_as_they_are_decided(api):
    own = api.ok(
        "james.holloway",
        "POST",
        "/purchase-orders",
        {
            "company_id": api.mcuk,
            "supplier_code": "SUP-UK-NORTH",
            "order_date": "2026-10-01",
            "lines": [
                {
                    "description": "plant",
                    "account_code": "5100",
                    "quantity_centi": 100,
                    "unit": "day",
                    "unit_price_minor": 5000,
                }
            ],
        },
        201,
    )
    api.post("james.holloway", f"/purchase-orders/{own['id']}/submit")
    assert queue(api, "james.holloway")["items"] == []
    assert [i["number"] for i in queue(api, "richard.ashworth")["items"]] == [own["po_number"]]
    assert [i["number"] for i in queue(api, "nicholas.ashdown")["items"]] == [own["po_number"]]
    api.post("richard.ashworth", f"/purchase-orders/{own['id']}/approve")
    assert queue(api, "richard.ashworth")["items"] == []


def test_approval_queue_follows_the_batch_stage_and_the_people_involved(api):
    invoice = api.invoice(number="QB-1", amount=5000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [invoice["id"]]}, stage="submitted")
    assert queue(api, "sophie.hartley")["items"] == []  # the creator
    assert [(i["type"], i["action"]) for i in queue(api, "richard.ashworth")["items"]] == [
        ("payment_batch", "approve")
    ]
    assert queue(api, "harriet.lowe")["items"] == []
    api.post("richard.ashworth", f"/payment-batches/{batch['id']}/approve")
    assert queue(api, "richard.ashworth")["items"] == []  # approver cannot release
    assert [(i["type"], i["action"]) for i in queue(api, "harriet.lowe")["items"]] == [
        ("payment_batch", "release")
    ]
    api.post("harriet.lowe", f"/payment-batches/{batch['id']}/release")
    assert queue(api, "harriet.lowe")["items"] == []


def test_approvals_need_an_accessible_company(api):
    assert queue(api, "julia.neumann", api.mieg)["items"] == []
    assert (
        api.err("julia.neumann", "GET", "/approvals", None, 404, company_id=api.mcuk) == "not_found"
    )
    assert api.call("james.holloway", "GET", "/approvals").status_code == 422
    assert api.call("james.holloway", "GET", "/approvals", company_id=0).status_code == 422
    assert (
        api.err("james.holloway", "GET", "/approvals", None, 404, company_id=99999) == "not_found"
    )


# --- exchange rates ---------------------------------------------------------------------------


def test_exchange_rates_are_the_eight_synthetic_eurgbp_rows(api):
    # Day 5 seeds 496 synthetic demo rates on other pairs; EURGBP still has only the 8 bar rows
    page = api.get("sophie.hartley", "/exchange-rates", **{"from": "EUR", "to": "GBP"})
    assert page["total"] == 8
    assert [r["rate_date"] for r in page["items"]] == sorted(
        (r["rate_date"] for r in page["items"]), reverse=True
    )
    assert all(r["is_synthetic"] and r["source"] == "synthetic_bar" for r in page["items"])
    assert all(len(r["rate"].split(".")[1]) == 4 for r in page["items"])
    assert {(r["from_currency"], r["to_currency"]) for r in page["items"]} == {("EUR", "GBP")}
    by_date = {r["rate_date"]: r["rate"] for r in page["items"]}
    assert by_date["2026-10-05"] == "0.8650" and by_date["2026-10-26"] == "0.8700"
    ranged = api.get(
        "sophie.hartley",
        "/exchange-rates",
        **{"from": "EUR", "to": "GBP", "date_from": "2026-10-05", "date_to": "2026-10-26"},
    )
    assert [r["rate_date"] for r in ranged["items"]][-1] == "2026-10-05" and ranged["total"] == 4
    assert (
        api.get("sophie.hartley", "/exchange-rates", **{"from": "EUR", "to": "USD"})["total"] == 0
    )
    paged = api.get(
        "sophie.hartley", "/exchange-rates", limit=3, offset=6, **{"from": "EUR", "to": "GBP"}
    )
    assert len(paged["items"]) == 2


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("sophie.hartley", 200),
        ("emma.whitfield", 200),
        ("michael.brennan", 200),
        ("samuel.fenwick", 200),
        ("harriet.lowe", 200),
        ("lauren.nicholls", 200),
        ("callum.reid", 403),
        ("daniel.pryor", 403),
    ],
)
def test_exchange_rates_are_for_every_role_except_employee_and_sys_admin(api, user, status):
    assert api.call(user, "GET", "/exchange-rates").status_code == status


@pytest.mark.parametrize(
    "params",
    [
        {"from": "eur"},
        {"to": "GBPP"},
        {"date_from": "2026-13-01"},
        {"limit": 0},
        {"limit": 999},
        {"date_from": "2026-10-26", "date_to": "2026-10-05"},
        {"from": "\x00"},
    ],
)
def test_exchange_rate_filters_are_validated(api, params):
    assert api.call("sophie.hartley", "GET", "/exchange-rates", **params).status_code == 422


# --- auditor is read only ---------------------------------------------------------------------


def test_the_auditor_reads_everything_and_writes_nothing(api):
    docs = pending_everything(api)
    auditor = "samuel.fenwick"
    for path in (
        "/suppliers",
        "/customers",
        "/contractors",
        "/contractor-assignments",
        "/timesheets",
        "/purchase-orders",
        "/goods-receipts",
        "/supplier-invoices",
        "/supplier-credit-notes",
        "/payment-batches",
        "/customer-invoices",
        "/customer-receipts",
        "/debtor-ageing",
    ):
        assert api.call(auditor, "GET", path, company_id=api.mcuk).status_code == 200, path
    assert api.call(auditor, "GET", "/exchange-rates").status_code == 200
    writes = [
        (
            "POST",
            "/suppliers",
            {
                "company_id": api.mcuk,
                "code": "SUP-UK-AUDIT",
                "name": "A Ltd",
                "country_code": "GB",
                "currency_code": "GBP",
                "payment_terms_days": 30,
            },
        ),
        ("PUT", f"/purchase-orders/{docs['po']['id']}", {"description": "x"}),
        ("POST", f"/purchase-orders/{docs['po']['id']}/submit", None),
        ("POST", f"/purchase-orders/{docs['po']['id']}/approve", None),
        ("POST", f"/purchase-orders/{docs['po']['id']}/reject", {"reason": "nope"}),
        (
            "POST",
            f"/purchase-orders/{docs['po']['id']}/goods-receipts",
            {
                "receipt_date": "2026-10-03",
                "lines": [{"line_number": 1, "quantity_received_centi": 1}],
            },
        ),
        ("POST", "/supplier-invoices", api.invoice_body(number="AUD-1")),
        ("POST", f"/supplier-invoices/{docs['invoice']['id']}/approve", None),
        ("POST", f"/supplier-invoices/{docs['invoice']['id']}/reject", {"reason": "nope"}),
        ("POST", f"/supplier-credit-notes/{docs['note']['id']}/approve", None),
        (
            "POST",
            "/payment-batches",
            {
                "company_id": api.mcuk,
                "payment_date": "2026-10-26",
                "bank_account_code": "1010",
                "payments": [
                    {"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [docs["invoice"]["id"]]}
                ],
            },
        ),
        ("POST", f"/payment-batches/{docs['pending_batch']['id']}/approve", None),
        ("POST", f"/payment-batches/{docs['approved_batch']['id']}/release", None),
        ("POST", f"/payment-batches/{docs['approved_batch']['id']}/cancel", None),
        ("POST", "/customer-invoices", api.customer_invoice_body()),
        ("POST", f"/customer-invoices/{docs['customer_invoice']['id']}/approve", None),
        ("POST", f"/customer-receipts/{docs['receipt']['id']}/approve", None),
        ("POST", f"/timesheets/{docs['sheet']['id']}/reject", {"reason": "nope"}),
        ("POST", f"/timesheets/{docs['sheet']['id']}/self-bill", {"invoice_date": "2026-11-03"}),
        (
            "POST",
            "/contractors",
            {
                "company_id": api.mcuk,
                "code": "CON-UK-AUDIT",
                "name": "A Ltd",
                "engagement_type": "umbrella",
                "currency_code": "GBP",
                "payment_terms_days": 30,
            },
        ),
        (
            "POST",
            "/customers",
            {
                "company_id": api.mcuk,
                "code": "CUS-UK-AUDIT",
                "name": "A Ltd",
                "country_code": "GB",
                "currency_code": "GBP",
                "payment_terms_days": 30,
            },
        ),
    ]
    for method, path, body in writes:
        assert api.err(auditor, method, path, body) == "forbidden", (method, path)


# --- malformed input never gives a 500 --------------------------------------------------------

BIG = 10**30
PROBES = [
    ("GET", "/suppliers?company_id=abc", None),
    ("GET", "/suppliers?company_id=99999999999999999999999", None),
    ("GET", "/suppliers?company_id=-1", None),
    ("GET", "/suppliers?company_id={mcuk}&limit=NaN", None),
    ("GET", "/suppliers?company_id={mcuk}&offset=9999999999999999999999", None),
    ("GET", "/suppliers?company_id={mcuk}&search=%00", None),
    ("GET", "/suppliers?company_id={mcuk}&search=" + "a" * 101, None),
    ("GET", "/suppliers?company_id={mcuk}&search=%27%20OR%201%3D1%20--", None),
    ("GET", "/suppliers/0", None),
    ("GET", "/suppliers/99999999999999999999", None),
    ("GET", "/suppliers/abc", None),
    ("GET", "/supplier-invoices/-5", None),
    ("GET", "/purchase-orders/2147483648", None),
    (
        "GET",
        "/payment-batches/proposal?company_id={mcuk}&payment_date=2026-02-30&due_by=2026-12-31",
        None,
    ),
    (
        "GET",
        "/payment-batches/proposal?company_id={mcuk}&payment_date=9999-12-31&due_by=2026-12-31",
        None,
    ),
    ("GET", "/debtor-ageing?company_id={mcuk}&as_at=2026-02-30", None),
    ("GET", "/customers/1/statement?date_from=x", None),
    ("GET", "/exchange-rates?from=%00%00%00", None),
    ("POST", "/suppliers", "not json at all"),
    ("POST", "/suppliers", []),
    ("POST", "/suppliers", None),
    (
        "POST",
        "/suppliers",
        {
            "company_id": BIG,
            "code": "SUP-UK-X1",
            "name": "n",
            "country_code": "GB",
            "currency_code": "GBP",
            "payment_terms_days": 1,
        },
    ),
    ("POST", "/suppliers", {"company_id": "{mcuk}", "code": ["SUP-UK-X1"], "name": {"a": 1}}),
    (
        "POST",
        "/purchase-orders",
        {
            "company_id": "{mcuk}",
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": "2026-09-28",
            "lines": "none",
        },
    ),
    (
        "POST",
        "/purchase-orders",
        {
            "company_id": "{mcuk}",
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": "2026-09-28",
            "lines": [None],
        },
    ),
    (
        "POST",
        "/purchase-orders",
        {
            "company_id": "{mcuk}",
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": "2026-09-28",
            "lines": [
                {
                    "description": "x",
                    "account_code": "5100",
                    "quantity_centi": BIG,
                    "unit": "tonne",
                    "unit_price_minor": 1,
                }
            ],
        },
    ),
    (
        "POST",
        "/purchase-orders",
        {
            "company_id": "{mcuk}",
            "supplier_code": "SUP-DE-RHEIN",
            "order_date": "2026-09-28",
            "lines": [
                {
                    "description": "x",
                    "account_code": "9999",
                    "quantity_centi": 100,
                    "unit": "tonne",
                    "unit_price_minor": 1,
                }
            ],
        },
    ),
    (
        "POST",
        "/supplier-invoices",
        {
            "company_id": "{mcuk}",
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": "N",
            "invoice_date": "2026-10-05",
            "lines": [{"description": "x", "account_code": "5100", "amount_minor": 10**19}],
        },
    ),
    (
        "POST",
        "/supplier-invoices",
        {
            "company_id": "{mcuk}",
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": "N\u0007",
            "invoice_date": "2026-10-05",
            "lines": [{"description": "x", "account_code": "5100", "amount_minor": 1}],
        },
    ),
    (
        "POST",
        "/supplier-invoices",
        {
            "company_id": "{mcuk}",
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": "N",
            "invoice_date": "2026-10-05",
            "lines": [{"description": "x", "account_code": "5100", "quantity_centi": 5}],
        },
    ),
    (
        "POST",
        "/supplier-invoices",
        {
            "company_id": "{mcuk}",
            "counterparty_code": "SUP-UK-KESTR",
            "supplier_invoice_number": "N",
            "invoice_date": "2026-10-05",
            "purchase_order_id": BIG,
            "lines": [{"description": "x", "account_code": "5100", "amount_minor": 1}],
        },
    ),
    (
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": BIG,
            "credit_note_number": "x",
            "credit_note_date": "2026-10-05",
            "amount_minor": 1,
            "reason": "r",
        },
    ),
    (
        "POST",
        "/payment-batches",
        {
            "company_id": "{mcuk}",
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [0]}],
        },
    ),
    (
        "POST",
        "/payment-batches",
        {
            "company_id": "{mcuk}",
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [10**20]}],
        },
    ),
    (
        "POST",
        "/payment-batches",
        {
            "company_id": "{mcuk}",
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": ["1"]}],
        },
    ),
    (
        "POST",
        "/payment-batches",
        {
            "company_id": "{mcuk}",
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [999999]}],
        },
    ),
    (
        "POST",
        "/customer-invoices",
        {
            "company_id": "{mcuk}",
            "customer_code": "CUS-UK-THAMES",
            "invoice_date": "2026-10-09",
            "retention_rate": "5",
            "lines": [{"description": "x", "project_code": "TIU", "amount_minor": 10**13 + 1}],
        },
    ),
    (
        "POST",
        "/customer-receipts",
        {
            "company_id": "{mcuk}",
            "customer_code": "CUS-UK-THAMES",
            "receipt_date": "2026-10-30",
            "amount_minor": 5,
            "currency_code": "GBP",
            "payer_reference": "x",
            "allocations": None,
        },
    ),
    (
        "POST",
        "/customer-receipts",
        {
            "company_id": "{mcuk}",
            "customer_code": "CUS-UK-THAMES",
            "receipt_date": "2026-10-30",
            "amount_minor": 5,
            "currency_code": "GBP",
            "payer_reference": "x",
            "allocations": [{"invoice_id": BIG, "amount_minor": 5}],
        },
    ),
    (
        "POST",
        "/timesheets",
        {
            "company_id": "{mcuk}",
            "assignment_id": BIG,
            "period_start": "2026-10-05",
            "period_end": "2026-10-11",
            "submitted_date": "2026-10-12",
            "lines": [{"week_start": "2026-10-05", "hours": "1"}],
        },
    ),
    (
        "POST",
        "/timesheets/1/approve",
        {"lines": [{"line_id": 1, "hours_approved": "1"}], "dispute_reason": "bad\u0000reason"},
    ),
    ("POST", "/timesheets/1/reject", {"reason": "\n\n\n"}),
    (
        "POST",
        "/contractor-assignments",
        {
            "company_id": "{mcuk}",
            "contractor_code": "CON-UK-OKAFOR",
            "project_code": "TIU",
            "description": "d",
            "start_date": "2026-09-01",
            "end_date": "2026-12-18",
            "hourly_rate_minor": 5,
            "approver_user_id": BIG,
        },
    ),
    ("PUT", "/suppliers/1", {"payment_terms_days": None, "is_active": None, "name": None}),
    ("PUT", "/purchase-orders/1", {"lines": [{"unit": "bogus"}]}),
]


def fill(value, api):
    """Replace the {mcuk} placeholder (the company id) anywhere in a path or body."""
    if value == "{mcuk}":
        return api.mcuk
    if isinstance(value, str):
        return value.replace("{mcuk}", str(api.mcuk))
    if isinstance(value, dict):
        return {k: fill(v, api) for k, v in value.items()}
    if isinstance(value, list):
        return [fill(v, api) for v in value]
    return value


@pytest.mark.parametrize("probe", range(len(PROBES)), ids=[f"{m} {p[:48]}" for m, p, _ in PROBES])
def test_malformed_input_is_a_4xx_never_a_500(api, probe):
    method, path, body = PROBES[probe]
    path = fill(path, api)
    client = api.c(
        "hannah.doyle" if "purchase-orders" in path or "timesheets" in path else "sophie.hartley"
    )
    if method == "GET":
        response = client.get(f"/api/v1{path}")
    elif isinstance(body, str):
        response = client.request(
            method, f"/api/v1{path}", content=body, headers={"content-type": "application/json"}
        )
    elif body is None:
        response = client.request(method, f"/api/v1{path}")
    else:
        response = client.request(method, f"/api/v1{path}", json=fill(body, api))
    assert response.status_code < 500, response.text
    assert response.status_code in (200, 201) or 400 <= response.status_code < 500
    if response.status_code >= 400:
        assert "detail" in response.json()


def test_emoji_and_accents_are_fine_but_control_characters_are_refused(api):
    body = {
        "company_id": api.mcuk,
        "code": "SUP-UK-EMOJI",
        "name": "Zoë Café 🚧 Ltd",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 30,
    }
    created = api.ok("sophie.hartley", "POST", "/suppliers", body, 201)
    assert created["name"] == "Zoë Café 🚧 Ltd"
    for bad in ("tab\there", "new\nline", "nul\x00", "bell\x07", "del\x7f", "csi\x9b"):
        response = api.call(
            "sophie.hartley", "POST", "/suppliers", {**body, "code": "SUP-UK-EMOJ2", "name": bad}
        )
        assert response.status_code == 422, repr(bad)
    padded = api.ok(
        "sophie.hartley",
        "POST",
        "/suppliers",
        {**body, "code": "SUP-UK-EMOJ3", "name": "  Trim Me Ltd  "},
        201,
    )
    assert padded["name"] == "Trim Me Ltd"


# --- audit rows -------------------------------------------------------------------------------


def audit_rows(env):
    with env.session() as db:
        return [
            (r.entity_type, int(r.entity_id), r.action)
            for r in db.scalars(
                select(AuditLog).where(AuditLog.entity_type != "user").order_by(AuditLog.id)
            )
        ]


def assert_audit(env, entity_type, entity_id, *verbs):
    """Exactly one audit row per verb for this document, in order, and nothing else."""
    rows = [
        action
        for (kind, row_id, action) in audit_rows(env)
        if kind == entity_type and row_id == entity_id
    ]
    assert rows == [f"{entity_type}.{verb}" for verb in verbs], (entity_type, entity_id, rows)


def test_every_api_write_path_leaves_exactly_one_audit_row(api):
    env = api.env
    # masters
    supplier = api.ok(
        "sophie.hartley",
        "POST",
        "/suppliers",
        {
            "company_id": api.mcuk,
            "code": "SUP-UK-AUD01",
            "name": "Audit Supplier Ltd",
            "country_code": "GB",
            "currency_code": "GBP",
            "payment_terms_days": 30,
        },
        201,
    )
    api.ok("sophie.hartley", "PUT", f"/suppliers/{supplier['id']}", {"payment_terms_days": 45})
    assert_audit(env, "supplier", supplier["id"], "created", "updated")
    customer = api.ok(
        "emma.whitfield",
        "POST",
        "/customers",
        {
            "company_id": api.mcuk,
            "code": "CUS-UK-AUD01",
            "name": "Audit Customer Ltd",
            "country_code": "GB",
            "currency_code": "GBP",
            "payment_terms_days": 30,
        },
        201,
    )
    api.ok("emma.whitfield", "PUT", f"/customers/{customer['id']}", {"payment_terms_days": 45})
    assert_audit(env, "customer", customer["id"], "created", "updated")
    contractor = api.ok(
        "hannah.doyle",
        "POST",
        "/contractors",
        {
            "company_id": api.mcuk,
            "code": "CON-UK-AUD01",
            "name": "Audit Contractor",
            "engagement_type": "sole_trader",
            "currency_code": "GBP",
            "payment_terms_days": 30,
        },
        201,
    )
    api.ok("hannah.doyle", "PUT", f"/contractors/{contractor['id']}", {"payment_terms_days": 45})
    assert_audit(env, "contractor", contractor["id"], "created", "updated")
    assignment = api.ok(
        "hannah.doyle",
        "POST",
        "/contractor-assignments",
        {
            "company_id": api.mcuk,
            "contractor_code": "CON-UK-AUD01",
            "project_code": "LCT",
            "description": "d",
            "start_date": "2026-09-01",
            "end_date": "2026-12-18",
            "hourly_rate_minor": 5000,
            "approver_username": "michael.brennan",
        },
        201,
    )
    api.ok(
        "hannah.doyle",
        "PUT",
        f"/contractor-assignments/{assignment['id']}",
        {"description": "changed"},
    )
    assert_audit(env, "contractor_assignment", assignment["id"], "created", "updated")
    # purchase orders
    po = api.po(approve=False)
    api.ok("hannah.doyle", "PUT", f"/purchase-orders/{po['id']}", {"description": "edited"})
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    api.post("james.holloway", f"/purchase-orders/{po['id']}/approve")
    grn = api.receive(po, qty=5000)
    assert_audit(env, "purchase_order", po["id"], "created", "updated", "submitted", "approved")
    assert_audit(env, "goods_receipt", grn["id"], "created")
    po2 = api.po(approve=False)
    api.post("hannah.doyle", f"/purchase-orders/{po2['id']}/submit")
    api.ok("james.holloway", "POST", f"/purchase-orders/{po2['id']}/reject", {"reason": "no good"})
    assert_audit(env, "purchase_order", po2["id"], "created", "submitted", "rejected")
    po3 = api.po(approve=False)
    api.post("hannah.doyle", f"/purchase-orders/{po3['id']}/cancel")
    assert_audit(env, "purchase_order", po3["id"], "created", "cancelled")
    # supplier invoices, credit notes, batches
    invoice = api.invoice(number="AUD-1", amount=100000)
    api.ok(
        "sophie.hartley", "PUT", f"/supplier-invoices/{invoice['id']}", {"description": "edited"}
    )
    api.post("sophie.hartley", f"/supplier-invoices/{invoice['id']}/submit")
    api.post("james.holloway", f"/supplier-invoices/{invoice['id']}/approve")
    assert_audit(
        env, "supplier_invoice", invoice["id"], "created", "updated", "submitted", "approved"
    )
    rejected = api.invoice(number="AUD-2", amount=500, submit=True)
    api.ok(
        "james.holloway",
        "POST",
        f"/supplier-invoices/{rejected['id']}/reject",
        {"reason": "no good"},
    )
    api.post("sophie.hartley", f"/supplier-invoices/{rejected['id']}/cancel")
    assert_audit(
        env, "supplier_invoice", rejected["id"], "created", "submitted", "rejected", "cancelled"
    )
    note = api.ok(
        "sophie.hartley",
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": invoice["id"],
            "credit_note_number": "AUD-CN",
            "credit_note_date": "2026-10-12",
            "amount_minor": 1000,
            "reason": "r",
        },
        201,
    )
    api.ok("sophie.hartley", "PUT", f"/supplier-credit-notes/{note['id']}", {"amount_minor": 2000})
    api.post("sophie.hartley", f"/supplier-credit-notes/{note['id']}/submit")
    api.post("james.holloway", f"/supplier-credit-notes/{note['id']}/approve")
    assert_audit(
        env, "supplier_credit_note", note["id"], "created", "updated", "submitted", "approved"
    )
    note2 = api.ok(
        "sophie.hartley",
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": invoice["id"],
            "credit_note_number": "AUD-CN2",
            "credit_note_date": "2026-10-12",
            "amount_minor": 100,
            "reason": "r",
        },
        201,
    )
    api.post("sophie.hartley", f"/supplier-credit-notes/{note2['id']}/submit")
    api.ok(
        "james.holloway",
        "POST",
        f"/supplier-credit-notes/{note2['id']}/reject",
        {"reason": "no good"},
    )
    assert_audit(env, "supplier_credit_note", note2["id"], "created", "submitted", "rejected")
    batch = api.post(
        "sophie.hartley",
        "/payment-batches",
        {
            "company_id": api.mcuk,
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [
                {
                    "counterparty_code": "SUP-UK-KESTR",
                    "invoice_ids": [invoice["id"]],
                    "credit_note_ids": [note["id"]],
                }
            ],
        },
        201,
    )
    for user, step in (
        ("sophie.hartley", "submit"),
        ("richard.ashworth", "approve"),
        ("harriet.lowe", "release"),
    ):
        api.post(user, f"/payment-batches/{batch['id']}/{step}")
    assert_audit(env, "payment_batch", batch["id"], "created", "submitted", "approved", "released")
    more = api.invoice(number="AUD-3", supplier="SUP-UK-NORTH", amount=900, approve=True)
    cancelled = api.batch({"SUP-UK-NORTH": [more["id"]]}, stage="submitted")
    api.ok(
        "richard.ashworth",
        "POST",
        f"/payment-batches/{cancelled['id']}/reject",
        {"reason": "no good"},
    )
    assert_audit(env, "payment_batch", cancelled["id"], "created", "submitted", "rejected")
    again = api.batch({"SUP-UK-NORTH": [more["id"]]})
    api.post("sophie.hartley", f"/payment-batches/{again['id']}/cancel")
    assert_audit(env, "payment_batch", again["id"], "created", "cancelled")
    # customer invoices and receipts
    cust = api.customer_invoice(amount=800000, approve=False)
    api.ok(
        "emma.whitfield",
        "PUT",
        f"/customer-invoices/{cust['id']}",
        api.customer_invoice_body(amount=900000),
    )
    api.post("emma.whitfield", f"/customer-invoices/{cust['id']}/submit")
    api.post("james.holloway", f"/customer-invoices/{cust['id']}/approve")
    assert_audit(env, "customer_invoice", cust["id"], "created", "updated", "submitted", "approved")
    cust2 = api.customer_invoice(amount=800, approve=False)
    api.post("emma.whitfield", f"/customer-invoices/{cust2['id']}/submit")
    api.ok(
        "james.holloway", "POST", f"/customer-invoices/{cust2['id']}/reject", {"reason": "no good"}
    )
    api.post("emma.whitfield", f"/customer-invoices/{cust2['id']}/cancel")
    assert_audit(
        env, "customer_invoice", cust2["id"], "created", "submitted", "rejected", "cancelled"
    )
    approved_cust = api.get("emma.whitfield", f"/customer-invoices/{cust['id']}")
    receipt = api.receipt(approved_cust, amount=100000, approve=False)
    body = {
        "company_id": api.mcuk,
        "customer_code": "CUS-UK-THAMES",
        "receipt_date": "2026-10-30",
        "amount_minor": 200000,
        "currency_code": "GBP",
        "payer_reference": "R",
        "allocations": [{"invoice_id": cust["id"], "amount_minor": 200000}],
    }
    api.ok("emma.whitfield", "PUT", f"/customer-receipts/{receipt['id']}", body)
    api.post("emma.whitfield", f"/customer-receipts/{receipt['id']}/submit")
    api.post("richard.ashworth", f"/customer-receipts/{receipt['id']}/approve")
    assert_audit(
        env, "customer_receipt", receipt["id"], "created", "updated", "submitted", "approved"
    )
    receipt2 = api.receipt(
        api.get("emma.whitfield", f"/customer-invoices/{cust['id']}"), amount=1000, approve=False
    )
    api.post("emma.whitfield", f"/customer-receipts/{receipt2['id']}/submit")
    api.ok(
        "richard.ashworth",
        "POST",
        f"/customer-receipts/{receipt2['id']}/reject",
        {"reason": "no good"},
    )
    assert_audit(env, "customer_receipt", receipt2["id"], "created", "submitted", "rejected")
    # timesheets
    bar = api.get("hannah.doyle", "/contractor-assignments", company_id=api.mcuk, search="031")[
        "items"
    ][0]
    sheet = api.ok(
        "hannah.doyle",
        "POST",
        "/timesheets",
        {
            "company_id": api.mcuk,
            "assignment_id": bar["id"],
            "period_start": "2026-10-05",
            "period_end": "2026-10-11",
            "submitted_date": "2026-10-12",
            "lines": [{"week_start": "2026-10-05", "hours": "40.00"}],
        },
        201,
    )
    api.post(
        "michael.brennan",
        f"/timesheets/{sheet['id']}/approve",
        {"lines": [{"line_id": sheet["lines"][0]["id"], "hours_approved": "40.00"}]},
    )
    bill = api.post(
        "sophie.hartley",
        f"/timesheets/{sheet['id']}/self-bill",
        {"invoice_date": "2026-10-26"},
        201,
    )
    assert_audit(env, "timesheet", sheet["id"], "created", "approved", "self_billed")
    assert_audit(env, "supplier_invoice", bill["id"], "created")
    sheet2 = api.ok(
        "hannah.doyle",
        "POST",
        "/timesheets",
        {
            "company_id": api.mcuk,
            "assignment_id": bar["id"],
            "period_start": "2026-10-12",
            "period_end": "2026-10-18",
            "submitted_date": "2026-10-19",
            "lines": [{"week_start": "2026-10-12", "hours": "40.00"}],
        },
        201,
    )
    api.ok(
        "michael.brennan", "POST", f"/timesheets/{sheet2['id']}/reject", {"reason": "not worked"}
    )
    assert_audit(env, "timesheet", sheet2["id"], "created", "rejected")


def test_failed_calls_leave_no_audit_rows_and_no_state_behind(api):
    invoice = api.invoice(number="NOAUD-1", amount=100, submit=True)
    old = api.invoice(number="NOAUD-2", date="2026-09-15")
    before = audit_rows(api.env)
    approve = f"/supplier-invoices/{invoice['id']}/approve"
    assert api.err("sophie.hartley", "POST", approve) == "forbidden"
    duplicate = api.invoice_body(number="NOAUD-1")
    assert api.err("sophie.hartley", "POST", "/supplier-invoices", duplicate, 409) == (
        "duplicate_invoice"
    )
    submit_old = f"/supplier-invoices/{old['id']}/submit"
    assert api.err("sophie.hartley", "POST", submit_old, None, 409) == "period_not_open"
    assert audit_rows(api.env) == before
    assert api.get("sophie.hartley", f"/supplier-invoices/{old['id']}")["status"] == "draft"
    assert api.get("sophie.hartley", f"/supplier-invoices/{invoice['id']}")["status"] == (
        "pending_approval"
    )


# --- GL drill-down ----------------------------------------------------------------------------


def test_journals_link_to_their_source_document_and_manual_journals_do_not(api):
    invoice = api.invoice(number="DRILL-1", amount=1234, approve=True)
    receipt_invoice = api.customer_invoice(amount=50000)
    receipt = api.receipt(receipt_invoice, amount=50000)
    listed = {j["id"]: j for j in api.get("richard.ashworth", "/journals", company_id=api.mcuk)}
    assert listed[invoice["journal"]["id"]]["source_document"] == {
        "type": "supplier_invoice",
        "id": invoice["id"],
        "number": "DRILL-1",
    }
    assert listed[receipt["journal"]["id"]]["source_document"]["type"] == "customer_receipt"
    assert (
        listed[receipt_invoice["journal"]["id"]]["source_document"]["number"]
        == receipt_invoice["invoice_number"]
    )
    manual = api.ok(
        "hannah.doyle",
        "POST",
        "/journals",
        {
            "company_id": api.mcuk,
            "journal_type": "standard",
            "gl_date": "2026-10-20",
            "description": "manual",
            "lines": [
                {"account_code": "5100", "side": "Dr", "amount_minor": 100, "project_code": "LCT"},
                {"account_code": "1010", "side": "Cr", "amount_minor": 100},
            ],
        },
        201,
    )
    assert manual["source"] == "manual" and manual["source_document"] is None
    assert api.get("hannah.doyle", f"/journals/{manual['id']}")["source_document"] is None
