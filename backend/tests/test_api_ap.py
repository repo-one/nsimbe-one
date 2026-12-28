"""Accounts payable and procurement API: suppliers, purchase orders, goods receipts, invoices,
credit notes and payment batches. Permissions per role, per-company isolation, SoD, status and
validation errors, allowed_actions per caller, pagination and search."""

import api_factories
import pytest
from api_factories import make_user
from sqlalchemy import func, select

from app.models import JournalHeader

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
api = api_factories.api


# --- suppliers ------------------------------------------------------------------------------


def test_supplier_list_paginates_searches_and_filters(api):
    page = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, limit=5)
    assert len(page["items"]) == 5 and page["total"] > 5
    names = [s["name"] for s in page["items"]]
    assert names == sorted(names)
    tail = api.get(
        "sophie.hartley", "/suppliers", company_id=api.mcuk, limit=5, offset=page["total"]
    )
    assert tail["items"] == [] and tail["total"] == page["total"]
    found = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="rheinstahl")
    assert [s["code"] for s in found["items"]] == ["SUP-DE-RHEIN"]
    by_code = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="SUP-UK-KESTR")
    assert by_code["total"] == 1
    inactive = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, status="inactive")
    assert inactive["total"] > 0 and not any(s["is_active"] for s in inactive["items"])
    # the escape characters of LIKE are plain text
    assert api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="%")["total"] == 0


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"status": "bogus"}, {"limit": "x"}]
)
def test_supplier_list_rejects_bad_paging_and_filters(api, params):
    response = api.call("sophie.hartley", "GET", "/suppliers", company_id=api.mcuk, **params)
    assert response.status_code == 422


def test_supplier_list_requires_company_id(api):
    assert api.call("sophie.hartley", "GET", "/suppliers").status_code == 422


@pytest.mark.parametrize(
    ("user", "status"),
    [
        ("sophie.hartley", 200),
        ("hannah.doyle", 200),
        ("richard.ashworth", 200),
        ("harriet.lowe", 200),
        ("samuel.fenwick", 200),
        ("nicholas.ashdown", 200),
        ("michael.brennan", 403),
        ("callum.reid", 403),
        ("emma.whitfield", 403),
        ("daniel.pryor", 403),
    ],
)
def test_supplier_reads_follow_ap_read(api, user, status):
    assert api.call(user, "GET", "/suppliers", company_id=api.mcuk).status_code == status


def test_supplier_create_update_and_permissions(api):
    body = {
        "company_id": api.mcuk,
        "code": "SUP-UK-TESTCO",
        "name": "Test Company Ltd",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 45,
        "supplier_type": "services",
    }
    for user in ("hannah.doyle", "samuel.fenwick", "emma.whitfield", "michael.brennan"):
        assert api.err(user, "POST", "/suppliers", body) == "forbidden"
    created = api.ok("sophie.hartley", "POST", "/suppliers", body, 201)
    assert created["code"] == "SUP-UK-TESTCO" and created["is_active"] is True
    assert created["allowed_actions"] == ["edit"]
    assert created["open_documents"] == [] and created["balances"] == []
    assert api.err("james.holloway", "POST", "/suppliers", body, 409) == "duplicate_code"
    assert (
        api.err("james.holloway", "POST", "/suppliers", {**body, "code": "SUP-UK-OTHER"}, 409)
        == "duplicate_name"
    )
    updated = api.ok(
        "james.holloway",
        "PUT",
        f"/suppliers/{created['id']}",
        {"name": "Renamed Ltd", "is_active": False},
    )
    assert updated["name"] == "Renamed Ltd" and updated["is_active"] is False
    assert (
        api.err("hannah.doyle", "PUT", f"/suppliers/{created['id']}", {"name": "X Ltd"})
        == "forbidden"
    )
    code = api.err(
        "sophie.hartley", "PUT", f"/suppliers/{created['id']}", {"code": "SUP-UK-NEWCD"}, 422
    )
    assert code == "immutable_field"
    seen = api.get("hannah.doyle", f"/suppliers/{created['id']}")
    assert seen["allowed_actions"] == []  # read only for a project accountant


@pytest.mark.parametrize(
    "patch",
    [
        {"code": "SUP-uk-bad"},
        {"code": "CUS-UK-WRONG"},
        {"country_code": "gb"},
        {"payment_terms_days": 181},
        {"payment_terms_days": "30"},
        {"supplier_type": "magic"},
        {"name": ""},
        {"name": "Bad\x00Name"},
        {"name": "x" * 201},
        {"unknown_field": 1},
    ],
)
def test_supplier_create_validation_is_a_422(api, patch):
    body = {
        "company_id": api.mcuk,
        "code": "SUP-UK-TESTCO",
        "name": "Test Company Ltd",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 30,
    }
    assert api.call("sophie.hartley", "POST", "/suppliers", {**body, **patch}).status_code == 422


def test_supplier_unknown_currency_is_422_and_currency_locks_once_used(api):
    body = {
        "company_id": api.mcuk,
        "code": "SUP-UK-TESTCO",
        "name": "Test Company Ltd",
        "country_code": "GB",
        "currency_code": "XXX",
        "payment_terms_days": 30,
    }
    assert api.err("sophie.hartley", "POST", "/suppliers", body, 422) == "unknown_currency"
    kestrel = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="SUP-UK-KESTR")[
        "items"
    ][0]
    api.invoice(number="LOCK-1")
    code = api.err(
        "sophie.hartley", "PUT", f"/suppliers/{kestrel['id']}", {"currency_code": "EUR"}, 409
    )
    assert code == "currency_locked"


def test_supplier_detail_shows_open_documents_and_balance_per_currency(api):
    api.invoice(number="OPEN-1", amount=150000, approve=True)
    api.invoice(number="OPEN-2", amount=50000, approve=True)
    supplier = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="SUP-UK-KESTR")[
        "items"
    ][0]
    detail = api.get("sophie.hartley", f"/suppliers/{supplier['id']}")
    assert [d["number"] for d in detail["open_documents"]] == ["OPEN-1", "OPEN-2"]
    assert detail["balances"] == [
        {
            "currency_code": "GBP",
            "open_minor": 200000,
            "open_functional_minor": 200000,
            "retention_held_minor": 0,
        }
    ]


def test_other_company_users_get_404_and_group_users_see_everything(api):
    supplier = api.get("sophie.hartley", "/suppliers", company_id=api.mcuk, search="RHEIN")[
        "items"
    ][0]
    assert api.err("anna.becker", "GET", f"/suppliers/{supplier['id']}", expect=404) == "not_found"
    assert (
        api.err("anna.becker", "GET", "/suppliers", expect=404, company_id=api.mcuk) == "not_found"
    )
    assert (
        api.err("anna.becker", "PUT", f"/suppliers/{supplier['id']}", {"name": "Z Ltd"}, 404)
        == "not_found"
    )
    body = {
        "company_id": api.mcuk,
        "code": "SUP-UK-TESTCO",
        "name": "Test Company Ltd",
        "country_code": "GB",
        "currency_code": "GBP",
        "payment_terms_days": 30,
    }
    assert api.err("anna.becker", "POST", "/suppliers", body, 404) == "not_found"
    assert api.get("nicholas.ashdown", f"/suppliers/{supplier['id']}")["code"] == "SUP-DE-RHEIN"
    assert api.get("anna.becker", "/suppliers", company_id=api.mieg)["total"] > 0


# --- purchase orders and goods receipts -----------------------------------------------------


def test_po_lifecycle_and_allowed_actions_per_caller(api):
    po = api.po(approve=False)
    assert po["status"] == "draft"
    assert po["po_number"].startswith("PO-UK-2026-")
    assert api.get("hannah.doyle", f"/purchase-orders/{po['id']}")["allowed_actions"] == [
        "edit",
        "submit",
        "cancel",
    ]
    assert api.get("james.holloway", f"/purchase-orders/{po['id']}")["allowed_actions"] == []
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    assert api.get("hannah.doyle", f"/purchase-orders/{po['id']}")["allowed_actions"] == ["cancel"]
    assert api.get("james.holloway", f"/purchase-orders/{po['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    approved = api.post("james.holloway", f"/purchase-orders/{po['id']}/approve")
    assert approved["status"] == "approved" and approved["approved_by"]["full_name"]
    assert api.get("michael.brennan", f"/purchase-orders/{po['id']}")["allowed_actions"] == [
        "record_goods_receipt"
    ]
    assert api.get("richard.ashworth", f"/purchase-orders/{po['id']}")["allowed_actions"] == []


def test_po_numbers_follow_the_series_and_reject_a_bad_format(api):
    first = api.po(approve=False)
    second = api.po(approve=False)
    assert int(second["po_number"][-4:]) == int(first["po_number"][-4:]) + 1
    assert (
        api.err(
            "hannah.doyle",
            "POST",
            "/purchase-orders",
            {
                "company_id": api.mcuk,
                "supplier_code": "SUP-DE-RHEIN",
                "order_date": "2026-09-28",
                "number": "PO-123",
                "lines": [
                    {
                        "description": "x",
                        "account_code": "5100",
                        "quantity_centi": 100,
                        "unit": "tonne",
                        "unit_price_minor": 100,
                    }
                ],
            },
            422,
        )
        == "invalid_number"
    )


def test_po_update_is_for_the_preparer_and_a_draft_only(api):
    po = api.po(approve=False)
    changed = api.ok(
        "hannah.doyle", "PUT", f"/purchase-orders/{po['id']}", {"description": "new text"}
    )
    assert changed["description"] == "new text"
    assert (
        api.err("james.holloway", "PUT", f"/purchase-orders/{po['id']}", {"description": "x"})
        == "forbidden"
    )
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    assert (
        api.err("hannah.doyle", "PUT", f"/purchase-orders/{po['id']}", {"description": "x"}, 409)
        == "invalid_status"
    )
    assert api.err("james.holloway", "POST", f"/purchase-orders/{po['id']}/submit") == "forbidden"


def test_po_status_errors_and_reject_cancel(api):
    po = api.po(approve=False)
    assert (
        api.err("james.holloway", "POST", f"/purchase-orders/{po['id']}/approve", None, 409)
        == "invalid_status"
    )
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    rejected = api.ok(
        "james.holloway", "POST", f"/purchase-orders/{po['id']}/reject", {"reason": "wrong price"}
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "wrong price"
    other = api.po(approve=False)
    assert (
        api.post("hannah.doyle", f"/purchase-orders/{other['id']}/cancel")["status"] == "cancelled"
    )
    approved = api.po()
    api.receive(approved, qty=100)
    assert (
        api.err("hannah.doyle", "POST", f"/purchase-orders/{approved['id']}/cancel", None, 409)
        == "po_in_use"
    )
    short = api.call(
        "james.holloway", "POST", f"/purchase-orders/{other['id']}/reject", {"reason": "ab"}
    )
    assert short.status_code == 422  # a reason needs at least 3 characters


def test_po_segregation_of_duties_for_a_user_who_can_prepare_and_approve(api):
    po = api.po(approve=False)
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/cancel")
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
    assert api.get("james.holloway", f"/purchase-orders/{own['id']}")["allowed_actions"] == [
        "cancel"
    ]
    assert (
        api.err("james.holloway", "POST", f"/purchase-orders/{own['id']}/approve")
        == "segregation_of_duties"
    )
    code = api.err(
        "james.holloway", "POST", f"/purchase-orders/{own['id']}/reject", {"reason": "mine"}
    )
    assert code == "segregation_of_duties"


def test_goods_receipts_cannot_exceed_the_order_and_move_the_position(api):
    po = api.po()
    first = api.receive(po, qty=12000)
    assert first["lines"][0]["quantity_received"] == "120.00"
    over = api.call(
        "michael.brennan",
        "POST",
        f"/purchase-orders/{po['id']}/goods-receipts",
        {
            "receipt_date": "2026-10-03",
            "lines": [{"line_number": 1, "quantity_received_centi": 9000}],
        },
    )
    assert over.status_code == 422 and over.json()["detail"]["code"] == "over_receipt"
    assert over.json()["detail"]["lines"][0]["already_received_centi"] == 12000
    api.receive(po, qty=8000, date="2026-10-03")
    line = api.get("michael.brennan", f"/purchase-orders/{po['id']}")["lines"][0]
    assert (line["ordered_centi"], line["received_centi"], line["invoiced_centi"]) == (
        20000,
        20000,
        0,
    )
    assert line["open_minor"] == line["ordered_minor"] and line["received_quantity"] == "200.00"
    listed = api.get(
        "michael.brennan", "/goods-receipts", company_id=api.mcuk, purchase_order_id=po["id"]
    )
    assert listed["total"] == 2
    assert api.get("sophie.hartley", "/goods-receipts", company_id=api.mcuk)["total"] >= 2


def test_goods_receipt_permissions_and_status(api):
    draft = api.po(approve=False)
    body = {
        "receipt_date": "2026-10-03",
        "lines": [{"line_number": 1, "quantity_received_centi": 100}],
    }
    assert (
        api.err(
            "michael.brennan", "POST", f"/purchase-orders/{draft['id']}/goods-receipts", body, 409
        )
        == "invalid_status"
    )
    approved = api.po()
    for user in ("richard.ashworth", "emma.whitfield", "samuel.fenwick", "callum.reid"):
        assert (
            api.err(user, "POST", f"/purchase-orders/{approved['id']}/goods-receipts", body)
            == "forbidden"
        )
    assert (
        api.err(
            "anna.becker", "POST", f"/purchase-orders/{approved['id']}/goods-receipts", body, 404
        )
        == "not_found"
    )
    bad = {
        "receipt_date": "2026-10-03",
        "lines": [{"line_number": 9, "quantity_received_centi": 100}],
    }
    assert (
        api.err(
            "michael.brennan", "POST", f"/purchase-orders/{approved['id']}/goods-receipts", bad, 422
        )
        == "unknown_po_line"
    )


def test_po_reads_accept_ap_read_or_grn_record_and_nothing_else(api):
    po = api.po()
    for user in ("sophie.hartley", "hannah.doyle", "michael.brennan", "samuel.fenwick"):
        assert api.call(user, "GET", f"/purchase-orders/{po['id']}").status_code == 200
        assert api.call(user, "GET", "/purchase-orders", company_id=api.mcuk).status_code == 200
    for user in ("emma.whitfield", "callum.reid", "daniel.pryor", "lauren.nicholls"):
        assert api.call(user, "GET", f"/purchase-orders/{po['id']}").status_code == 403
    assert api.call("anna.becker", "GET", f"/purchase-orders/{po['id']}").status_code == 404


def test_po_list_filters_by_status_and_searches_supplier(api):
    api.po(approve=False)
    api.po(supplier="SUP-UK-NORTH", price=5000, qty=100)
    approved = api.get("sophie.hartley", "/purchase-orders", company_id=api.mcuk, status="approved")
    assert approved["total"] == 1 and approved["items"][0]["supplier"]["code"] == "SUP-UK-NORTH"
    by_supplier = api.get(
        "sophie.hartley", "/purchase-orders", company_id=api.mcuk, search="rheinstahl"
    )
    assert by_supplier["total"] == 1 and by_supplier["items"][0]["status"] == "draft"
    assert (
        api.get("sophie.hartley", "/purchase-orders", company_id=api.mcuk, limit=1)[
            "items"
        ].__len__()
        == 1
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"lines": []},
        {"supplier_code": "SUP-UK-NOSUCH"},
        {"order_date": "28/09/2026"},
        {"order_date": 20260928},
        {"order_date": "1999-01-01"},
        {"description": "bad\x07text"},
        {"company_id": 0},
    ],
)
def test_po_create_validation_is_a_422_not_a_500(api, patch):
    body = {
        "company_id": api.mcuk,
        "supplier_code": "SUP-DE-RHEIN",
        "order_date": "2026-09-28",
        "lines": [
            {
                "description": "x",
                "account_code": "5100",
                "quantity_centi": 100,
                "unit": "tonne",
                "unit_price_minor": 100,
            }
        ],
    }
    status = api.call("hannah.doyle", "POST", "/purchase-orders", {**body, **patch}).status_code
    assert status in (404, 422)


# --- supplier invoices ----------------------------------------------------------------------


def test_invoice_draft_submit_approve_posts_a_journal_and_allowed_actions_follow(api):
    invoice = api.invoice(number="INV-A1", amount=123456)
    assert invoice["status"] == "draft" and invoice["journal"] is None
    assert invoice["due_date"] == "2026-11-04" and invoice["exchange_rate"] == "1.0000"
    assert invoice["allowed_actions"] == ["edit", "submit", "cancel"]
    assert api.get("james.holloway", f"/supplier-invoices/{invoice['id']}")["allowed_actions"] == []
    api.post("sophie.hartley", f"/supplier-invoices/{invoice['id']}/submit")
    assert api.get("james.holloway", f"/supplier-invoices/{invoice['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    assert api.get("thomas.bradley", f"/supplier-invoices/{invoice['id']}")["allowed_actions"] == []
    approved = api.post("james.holloway", f"/supplier-invoices/{invoice['id']}/approve")
    assert approved["status"] == "approved" and approved["payment_status"] == "unpaid"
    assert approved["open_minor"] == 123456 and approved["balance"]["open_carrying_minor"] == 123456
    assert approved["journal"]["journal_number"].startswith("AP-UK-2026-10-")
    assert api.get("sophie.hartley", f"/supplier-invoices/{approved['id']}")["allowed_actions"] == [
        "create_credit_note"
    ]
    assert approved["allowed_actions"] == []  # the approver cannot raise credit notes
    journal = api.get("richard.ashworth", f"/journals/{approved['journal']['id']}")
    assert journal["status"] == "posted" and journal["source"] == "ap_invoice"
    assert journal["source_document"] == {
        "type": "supplier_invoice",
        "id": approved["id"],
        "number": "INV-A1",
    }
    assert journal["posted_by"]["id"] == approved["approved_by"]["id"]
    listed = api.get("richard.ashworth", "/journals", company_id=api.mcuk)
    assert [j["source_document"] for j in listed if j["id"] == journal["id"]][0][
        "number"
    ] == "INV-A1"


def test_invoice_rejection_cancel_and_numbers_stay_used(api):
    invoice = api.invoice(number="INV-R1", submit=True)
    assert (
        api.err(
            "sophie.hartley",
            "POST",
            f"/supplier-invoices/{invoice['id']}/reject",
            {"reason": "no good"},
        )
        == "forbidden"
    )
    rejected = api.ok(
        "james.holloway",
        "POST",
        f"/supplier-invoices/{invoice['id']}/reject",
        {"reason": "wrong amount"},
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "wrong amount"
    assert rejected["rejected_by"] is not None
    assert api.get("sophie.hartley", f"/supplier-invoices/{invoice['id']}")["allowed_actions"] == [
        "cancel"
    ]
    assert (
        api.post("sophie.hartley", f"/supplier-invoices/{invoice['id']}/cancel")["status"]
        == "cancelled"
    )
    body = api.invoice_body(number="INV-R1")
    assert api.err("sophie.hartley", "POST", "/supplier-invoices", body, 409) == "number_in_use"


def test_invoice_update_is_the_preparers_and_a_draft_only(api):
    invoice = api.invoice(number="INV-U1", amount=1000)
    changed = api.ok(
        "sophie.hartley", "PUT", f"/supplier-invoices/{invoice['id']}", {"description": "edited"}
    )
    assert changed["description"] == "edited" and changed["total_minor"] == 1000
    moved = api.ok(
        "sophie.hartley",
        "PUT",
        f"/supplier-invoices/{invoice['id']}",
        {"invoice_date": "2026-10-10"},
    )
    assert moved["due_date"] == "2026-11-09"
    assert (
        api.err(
            "thomas.bradley", "PUT", f"/supplier-invoices/{invoice['id']}", {"description": "x"}
        )
        == "forbidden"
    )
    api.post("sophie.hartley", f"/supplier-invoices/{invoice['id']}/submit")
    assert (
        api.err(
            "sophie.hartley",
            "PUT",
            f"/supplier-invoices/{invoice['id']}",
            {"description": "x"},
            409,
        )
        == "invalid_status"
    )


def test_exact_duplicate_is_refused_and_same_amount_and_date_is_flagged(api):
    first = api.invoice(number="INV 77/A", amount=5000)
    detail = api.ok(
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        api.invoice_body(number="INV-77-B", amount=5000),
        201,
    )
    assert detail["possible_duplicate_of"] == {
        "id": first["id"],
        "number": "INV 77/A",
        "status": "draft",
    }
    response = api.call(
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        api.invoice_body(number="inv-77-a", amount=9999),
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "duplicate_invoice"
    assert response.json()["detail"]["existing_invoice_id"] == first["id"]


def test_three_way_match_blocks_submission_with_the_per_line_detail(api):
    po = api.po()
    api.receive(po, qty=20000)
    over_qty = api.invoice(number="V-QTY", supplier="SUP-DE-RHEIN", po=po, qty=25000)
    assert over_qty["match"]["status"] == "variance"
    response = api.call("sophie.hartley", "POST", f"/supplier-invoices/{over_qty['id']}/submit")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "match_variance"
    assert (
        detail["lines"][0]["quantity_variance_centi"] == 5000
        and detail["lines"][0]["variance"] is True
    )
    assert api.get("sophie.hartley", f"/supplier-invoices/{over_qty['id']}")["status"] == "draft"
    api.post("sophie.hartley", f"/supplier-invoices/{over_qty['id']}/cancel")
    over_price = api.invoice(number="V-PRICE", supplier="SUP-DE-RHEIN", po=po, price=70000)
    assert over_price["match"]["lines"][0]["price_variance_minor"] == 7500
    assert (
        api.err(
            "sophie.hartley", "POST", f"/supplier-invoices/{over_price['id']}/submit", None, 422
        )
        == "match_variance"
    )


def test_unreceived_goods_do_not_match_and_a_foreign_po_is_refused(api):
    po = api.po()
    unreceived = api.invoice(number="V-NOGRN", supplier="SUP-DE-RHEIN", po=po)
    assert unreceived["match"]["lines"][0]["quantity_variance_centi"] == 20000
    body = api.invoice_body(number="V-WRONGSUP", supplier="SUP-UK-KESTR", po=po)
    assert (
        api.err("sophie.hartley", "POST", "/supplier-invoices", body, 422) == "po_supplier_mismatch"
    )


def test_rate_not_found_and_closed_period_and_contractor_invoices(api):
    body = api.invoice_body(number="EUR-1", supplier="SUP-DE-RHEIN", date="2026-10-12", amount=1000)
    detail = api.call("sophie.hartley", "POST", "/supplier-invoices", body).json()["detail"]
    assert detail["code"] == "rate_not_found" and detail["rate_date"] == "2026-10-12"
    old = api.invoice(number="OLD-1", date="2026-09-15")
    assert (
        api.err("sophie.hartley", "POST", f"/supplier-invoices/{old['id']}/submit", None, 409)
        == "period_not_open"
    )
    assert api.get("sophie.hartley", f"/supplier-invoices/{old['id']}")["status"] == "draft"
    contractor = api.call(
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        {**api.invoice_body(number="C-1"), "counterparty_code": "CON-UK-OKAFOR"},
    )
    assert contractor.status_code == 422


def test_invoice_approval_needs_permission_and_a_second_user(api):
    invoice = api.invoice(number="INV-S1", submit=True)
    for user in (
        "sophie.hartley",
        "hannah.doyle",
        "emma.whitfield",
        "samuel.fenwick",
        "harriet.lowe",
    ):
        assert api.err(user, "POST", f"/supplier-invoices/{invoice['id']}/approve") == "forbidden"
    make_user(api.env, "dual.ap", [("AP_OFFICER", "MCUK"), ("FC", "MCUK")])
    own = api.ok("dual.ap", "POST", "/supplier-invoices", api.invoice_body(number="INV-S2"), 201)
    api.post("dual.ap", f"/supplier-invoices/{own['id']}/submit")
    assert api.get("dual.ap", f"/supplier-invoices/{own['id']}")["allowed_actions"] == []
    assert (
        api.err("dual.ap", "POST", f"/supplier-invoices/{own['id']}/approve")
        == "segregation_of_duties"
    )
    assert (
        api.err("dual.ap", "POST", f"/supplier-invoices/{own['id']}/reject", {"reason": "mine"})
        == "segregation_of_duties"
    )
    assert (
        api.post("richard.ashworth", f"/supplier-invoices/{own['id']}/approve")["status"]
        == "approved"
    )


def test_invoice_reads_and_company_isolation(api):
    invoice = api.invoice(number="INV-V1")
    for user in ("michael.brennan", "emma.whitfield", "callum.reid"):
        assert api.call(user, "GET", f"/supplier-invoices/{invoice['id']}").status_code == 403
    for user in (
        "sophie.hartley",
        "hannah.doyle",
        "samuel.fenwick",
        "harriet.lowe",
        "nicholas.ashdown",
    ):
        assert api.call(user, "GET", f"/supplier-invoices/{invoice['id']}").status_code == 200
    for method, path in (
        ("GET", f"/supplier-invoices/{invoice['id']}"),
        ("POST", f"/supplier-invoices/{invoice['id']}/submit"),
        ("POST", f"/supplier-invoices/{invoice['id']}/approve"),
        ("PUT", f"/supplier-invoices/{invoice['id']}"),
    ):
        assert (
            api.err("anna.becker", method, path, {} if method == "PUT" else None, 404)
            == "not_found"
        )
    assert (
        api.err("anna.becker", "GET", "/supplier-invoices", expect=404, company_id=api.mcuk)
        == "not_found"
    )


def test_invoice_list_filters_and_searches(api):
    api.invoice(number="LIST-1", amount=100)
    api.invoice(number="LIST-2", supplier="SUP-UK-NORTH", amount=200, submit=True)
    listed = api.get("sophie.hartley", "/supplier-invoices", company_id=api.mcuk)
    assert listed["total"] == 2
    assert (
        api.get(
            "sophie.hartley", "/supplier-invoices", company_id=api.mcuk, status="pending_approval"
        )["total"]
        == 1
    )
    assert (
        api.get("sophie.hartley", "/supplier-invoices", company_id=api.mcuk, search="northgate")[
            "total"
        ]
        == 1
    )
    assert (
        api.get("sophie.hartley", "/supplier-invoices", company_id=api.mcuk, search="LIST-1")[
            "items"
        ][0]["supplier_invoice_number"]
        == "LIST-1"
    )
    assert (
        api.get(
            "sophie.hartley",
            "/supplier-invoices",
            company_id=api.mcuk,
            counterparty_code="SUP-UK-NORTH",
        )["total"]
        == 1
    )
    page = api.get("sophie.hartley", "/supplier-invoices", company_id=api.mcuk, limit=1)
    assert len(page["items"]) == 1 and page["total"] == 2


# --- credit notes ---------------------------------------------------------------------------


def credit_note(api, invoice, number="CN-1", amount=30000):
    return api.ok(
        "sophie.hartley",
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": invoice["id"],
            "credit_note_number": number,
            "credit_note_date": "2026-10-12",
            "amount_minor": amount,
            "reason": "goods returned",
        },
        201,
    )


def test_credit_note_reduces_the_open_amount_and_posts(api):
    invoice = api.invoice(number="CN-INV", amount=100000, approve=True)
    note = credit_note(api, invoice)
    assert note["status"] == "draft" and note["supplier_invoice"]["number"] == "CN-INV"
    assert note["allowed_actions"] == ["edit", "submit"]
    api.post("sophie.hartley", f"/supplier-credit-notes/{note['id']}/submit")
    assert api.get("james.holloway", f"/supplier-credit-notes/{note['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    approved = api.post("james.holloway", f"/supplier-credit-notes/{note['id']}/approve")
    assert approved["status"] == "approved" and approved["journal"]["journal_number"].startswith(
        "AP-UK-"
    )
    journal = api.get("richard.ashworth", f"/journals/{approved['journal']['id']}")
    assert [(line["account"]["code"], line["side"]) for line in journal["lines"]] == [
        ("2100", "Dr"),
        ("5100", "Cr"),
    ]
    assert journal["source_document"]["type"] == "supplier_credit_note"
    after = api.get("sophie.hartley", f"/supplier-invoices/{invoice['id']}")
    assert after["open_minor"] == 70000 and after["balance"]["credited_minor"] == 30000
    assert [c["credit_note_number"] for c in after["credit_notes"]] == ["CN-1"]
    too_much = api.call(
        "sophie.hartley",
        "POST",
        "/supplier-credit-notes",
        {
            "supplier_invoice_id": invoice["id"],
            "credit_note_number": "CN-2",
            "credit_note_date": "2026-10-12",
            "amount_minor": 70001,
            "reason": "too much",
        },
    )
    assert too_much.status_code == 422 and too_much.json()["detail"]["open_minor"] == 70000
    listed = api.get("sophie.hartley", "/supplier-credit-notes", company_id=api.mcuk, search="CN-1")
    assert listed["total"] == 1


def test_credit_note_rules_sod_status_and_isolation(api):
    unapproved = api.invoice(number="CN-DRAFT")
    body = {
        "supplier_invoice_id": unapproved["id"],
        "credit_note_number": "CN-X",
        "credit_note_date": "2026-10-12",
        "amount_minor": 100,
        "reason": "r",
    }
    assert (
        api.err("sophie.hartley", "POST", "/supplier-credit-notes", body, 409) == "invalid_status"
    )
    invoice = api.invoice(number="CN-OK", approve=True)
    note = credit_note(api, invoice, "CN-S", 1000)
    assert (
        api.err("james.holloway", "PUT", f"/supplier-credit-notes/{note['id']}", {"reason": "x"})
        == "forbidden"
    )
    updated = api.ok(
        "sophie.hartley", "PUT", f"/supplier-credit-notes/{note['id']}", {"amount_minor": 2000}
    )
    assert updated["amount_minor"] == 2000
    assert (
        api.err("sophie.hartley", "POST", f"/supplier-credit-notes/{note['id']}/approve", None, 403)
        == "forbidden"
    )
    assert (
        api.err("james.holloway", "POST", f"/supplier-credit-notes/{note['id']}/approve", None, 409)
        == "invalid_status"
    )
    api.post("sophie.hartley", f"/supplier-credit-notes/{note['id']}/submit")
    rejected = api.ok(
        "james.holloway",
        "POST",
        f"/supplier-credit-notes/{note['id']}/reject",
        {"reason": "not agreed"},
    )
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "not agreed"
    for method, path in (
        ("GET", f"/supplier-credit-notes/{note['id']}"),
        ("POST", f"/supplier-credit-notes/{note['id']}/approve"),
    ):
        assert api.err("anna.becker", method, path, None, 404) == "not_found"
    body = {
        "supplier_invoice_id": invoice["id"],
        "credit_note_number": "CN-Y",
        "credit_note_date": "2026-10-12",
        "amount_minor": 100,
        "reason": "r",
    }
    assert api.err("anna.becker", "POST", "/supplier-credit-notes", body, 404) == "not_found"
    assert api.err("hannah.doyle", "POST", "/supplier-credit-notes", body) == "forbidden"
    body["supplier_invoice_id"] = 999999
    assert api.err("sophie.hartley", "POST", "/supplier-credit-notes", body, 404) == "not_found"


# --- payment batches ------------------------------------------------------------------------


def test_batch_proposal_lists_approved_unpaid_documents_with_realised_fx(api):
    po = api.po()
    api.receive(po)
    eur = api.invoice(number="P-EUR", supplier="SUP-DE-RHEIN", po=po, approve=True)
    gbp = api.invoice(number="P-GBP", amount=40000, approve=True)
    api.invoice(number="P-DRAFT", amount=500)  # not approved: not proposed
    proposal = api.get(
        "sophie.hartley",
        "/payment-batches/proposal",
        company_id=api.mcuk,
        payment_date="2026-10-26",
        due_by="2026-12-31",
    )
    by_party = {p["counterparty_code"]: p for p in proposal["payments"]}
    assert set(by_party) == {"SUP-DE-RHEIN", "SUP-UK-KESTR"}
    assert by_party["SUP-DE-RHEIN"]["payment_rate"] == "0.8700"
    assert by_party["SUP-DE-RHEIN"]["realised_fx_direction"] == "loss"
    assert by_party["SUP-DE-RHEIN"]["invoices"][0]["id"] == eur["id"]
    assert by_party["SUP-UK-KESTR"]["realised_fx_direction"] == "none"
    assert by_party["SUP-UK-KESTR"]["invoices"][0]["id"] == gbp["id"]
    assert proposal["functional_currency"] == "GBP"
    assert proposal["total_functional_minor"] == sum(
        p["functional_paid_minor"] for p in proposal["payments"]
    )
    earlier = api.get(
        "sophie.hartley",
        "/payment-batches/proposal",
        company_id=api.mcuk,
        payment_date="2026-10-26",
        due_by="2026-11-01",
    )
    assert earlier["payments"] == []
    missing_rate = api.err(
        "sophie.hartley",
        "GET",
        "/payment-batches/proposal",
        None,
        422,
        company_id=api.mcuk,
        payment_date="2026-10-12",
        due_by="2026-12-31",
    )
    assert missing_rate == "rate_not_found"  # the EUR invoice cannot be converted on 12 Oct
    assert (
        api.call(
            "hannah.doyle",
            "GET",
            "/payment-batches/proposal",
            company_id=api.mcuk,
            payment_date="2026-10-26",
            due_by="2026-12-31",
        ).status_code
        == 403
    )
    assert (
        api.call(
            "sophie.hartley", "GET", "/payment-batches/proposal", company_id=api.mcuk
        ).status_code
        == 422
    )


def test_batch_lifecycle_allowed_actions_and_release_posts_journals(api):
    one = api.invoice(number="B-1", amount=100000, approve=True)
    two = api.invoice(number="B-2", supplier="SUP-UK-NORTH", amount=250000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [one["id"]], "SUP-UK-NORTH": [two["id"]]})
    assert batch["status"] == "draft" and batch["payment_count"] == 2
    assert batch["total_functional_minor"] == 350000
    assert batch["batch_number"].startswith("PB-UK-2026-")
    assert [p["payment_number"][:7] for p in batch["payments"]] == ["PAY-UK-", "PAY-UK-"]
    assert batch["allowed_actions"] == ["submit", "cancel"]
    assert api.get("richard.ashworth", f"/payment-batches/{batch['id']}")["allowed_actions"] == []
    assert (
        api.get("sophie.hartley", f"/supplier-invoices/{one['id']}")["payment_status"] == "in_batch"
    )
    api.post("sophie.hartley", f"/payment-batches/{batch['id']}/submit")
    assert api.get("richard.ashworth", f"/payment-batches/{batch['id']}")["allowed_actions"] == [
        "approve",
        "reject",
    ]
    assert api.get("harriet.lowe", f"/payment-batches/{batch['id']}")["allowed_actions"] == []
    api.post("richard.ashworth", f"/payment-batches/{batch['id']}/approve")
    assert api.get("harriet.lowe", f"/payment-batches/{batch['id']}")["allowed_actions"] == [
        "release"
    ]
    assert api.get("richard.ashworth", f"/payment-batches/{batch['id']}")["allowed_actions"] == [
        "reject"
    ]
    released = api.post("harriet.lowe", f"/payment-batches/{batch['id']}/release")
    assert released["status"] == "released" and released["allowed_actions"] == []
    assert {p["journal"]["journal_number"][:8] for p in released["payments"]} == {"AP-UK-20"}
    assert (
        released["released_by"]["id"]
        != released["approved_by"]["id"]
        != released["created_by"]["id"]
    )
    paid = api.get("sophie.hartley", f"/supplier-invoices/{one['id']}")
    assert paid["payment_status"] == "paid" and paid["open_minor"] == 0
    assert paid["payments"][0]["payment_number"] == released["payments"][0]["payment_number"]
    assert (
        api.get("sophie.hartley", "/payment-batches", company_id=api.mcuk, status="released")[
            "total"
        ]
        == 1
    )
    assert (
        api.get(
            "sophie.hartley",
            "/payment-batches",
            company_id=api.mcuk,
            search=two["counterparty"]["name"][:6],
        )["total"]
        == 1
    )


def test_batch_segregation_of_duties_creator_approver_releaser_all_differ(api):
    make_user(api.env, "dual.batch", [("AP_OFFICER", "MCUK"), ("FC", "MCUK")])
    make_user(api.env, "fc.treasury", [("FC", "MCUK"), ("TREASURY_ANALYST", None)])
    invoice = api.invoice(number="SOD-1", amount=5000, approve=True)
    batch = api.ok(
        "dual.batch",
        "POST",
        "/payment-batches",
        {
            "company_id": api.mcuk,
            "payment_date": "2026-10-26",
            "bank_account_code": "1010",
            "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [invoice["id"]]}],
        },
        201,
    )
    api.post("dual.batch", f"/payment-batches/{batch['id']}/submit")
    assert api.get("dual.batch", f"/payment-batches/{batch['id']}")["allowed_actions"] == ["cancel"]
    assert (
        api.err("dual.batch", "POST", f"/payment-batches/{batch['id']}/approve")
        == "segregation_of_duties"
    )
    assert (
        api.err("dual.batch", "POST", f"/payment-batches/{batch['id']}/reject", {"reason": "mine"})
        == "segregation_of_duties"
    )
    api.post("fc.treasury", f"/payment-batches/{batch['id']}/approve")
    assert api.get("fc.treasury", f"/payment-batches/{batch['id']}")["allowed_actions"] == [
        "reject"
    ]
    assert (
        api.err("fc.treasury", "POST", f"/payment-batches/{batch['id']}/release")
        == "segregation_of_duties"
    )
    make_user(api.env, "dual.release", [("AP_OFFICER", "MCUK"), ("TREASURY_ANALYST", None)])
    assert api.err("dual.batch", "POST", f"/payment-batches/{batch['id']}/release") == "forbidden"
    assert (
        api.post("harriet.lowe", f"/payment-batches/{batch['id']}/release")["status"] == "released"
    )


def test_batch_validation_and_status_errors(api):
    invoice = api.invoice(number="BV-1", amount=1000, approve=True)
    body = {
        "company_id": api.mcuk,
        "payment_date": "2026-10-26",
        "bank_account_code": "1010",
        "payments": [{"counterparty_code": "SUP-UK-KESTR", "invoice_ids": [invoice["id"]]}],
    }
    # Day 5: a bank account is chosen, not a fixed GL code. GL 1020 is the EUR account: a GBP batch
    # may not pay from it; a GL code with no bank account is unknown.
    assert (
        api.err(
            "sophie.hartley", "POST", "/payment-batches", {**body, "bank_account_code": "1020"}, 422
        )
        == "bank_currency_mismatch"
    )
    assert (
        api.err(
            "sophie.hartley", "POST", "/payment-batches", {**body, "bank_account_code": "1099"}, 422
        )
        == "unknown_bank_account"
    )
    dup = {**body, "payments": body["payments"] * 2}
    assert (
        api.err("sophie.hartley", "POST", "/payment-batches", dup, 422) == "duplicate_counterparty"
    )
    wrong = {
        **body,
        "payments": [{"counterparty_code": "SUP-UK-NORTH", "invoice_ids": [invoice["id"]]}],
    }
    assert (
        api.err("sophie.hartley", "POST", "/payment-batches", wrong, 422)
        == "document_party_mismatch"
    )
    for user in ("richard.ashworth", "harriet.lowe", "hannah.doyle", "samuel.fenwick"):
        assert api.err(user, "POST", "/payment-batches", body) == "forbidden"
    assert api.err("anna.becker", "POST", "/payment-batches", body, 404) == "not_found"
    batch = api.post("sophie.hartley", "/payment-batches", body, 201)
    again = api.err("sophie.hartley", "POST", "/payment-batches", body, 409)
    assert again == "already_in_batch"
    assert (
        api.err("richard.ashworth", "POST", f"/payment-batches/{batch['id']}/approve", None, 409)
        == "invalid_status"
    )
    assert (
        api.err("harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release", None, 409)
        == "invalid_status"
    )
    assert (
        api.post("sophie.hartley", f"/payment-batches/{batch['id']}/cancel")["status"]
        == "cancelled"
    )
    assert (
        api.get("sophie.hartley", f"/supplier-invoices/{invoice['id']}")["payment_status"]
        == "unpaid"
    )
    assert (
        api.err("anna.becker", "GET", f"/payment-batches/{batch['id']}", None, 404) == "not_found"
    )
    for user in ("michael.brennan", "callum.reid"):
        assert api.call(user, "GET", f"/payment-batches/{batch['id']}").status_code == 403


def test_release_in_a_closed_period_fails_cleanly_and_releases_nothing(api):
    invoice = api.invoice(number="CLOSED-1", amount=5000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [invoice["id"]]}, stage="approved")
    api.env.set_period_status("MCUK", "Oct 2026", "closed")
    assert (
        api.err("harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release", None, 409)
        == "period_not_open"
    )
    api.env.set_period_status("MCUK", "Oct 2026", "open")
    after = api.get("harriet.lowe", f"/payment-batches/{batch['id']}")
    assert after["status"] == "approved" and after["payments"][0]["journal"] is None


def test_release_is_all_or_nothing_when_a_later_journal_fails(api, monkeypatch):
    from app.engines import ap
    from app.engines.ap import payments as payments_module
    from app.engines.errors import DocumentError

    one = api.invoice(number="AON-1", amount=5000, approve=True)
    two = api.invoice(number="AON-2", supplier="SUP-UK-NORTH", amount=7000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [one["id"]], "SUP-UK-NORTH": [two["id"]]}, stage="approved")
    real = payments_module.post_journal
    calls = []

    def flaky(session, **kwargs):
        calls.append(kwargs["source_reference"])
        if len(calls) == 2:
            raise DocumentError("journal_invalid", "forced failure", 422, {"reasons": ["test"]})
        return real(session, **kwargs)

    monkeypatch.setattr(payments_module, "post_journal", flaky)
    assert ap.release_payment_batch is payments_module.release_payment_batch
    response = api.call("harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release")
    assert response.status_code == 422 and response.json()["detail"]["code"] == "journal_invalid"
    assert len(calls) == 2
    monkeypatch.setattr(payments_module, "post_journal", real)
    after = api.get("harriet.lowe", f"/payment-batches/{batch['id']}")
    assert after["status"] == "approved"
    assert [p["journal"] for p in after["payments"]] == [None, None]
    with api.env.session() as db:
        sources = db.scalars(select(JournalHeader.source)).all()
        assert [s for s in sources if s == "ap_payment"] == []
    assert (
        api.get("sophie.hartley", f"/supplier-invoices/{one['id']}")["payment_status"] == "in_batch"
    )
    assert (
        api.post("harriet.lowe", f"/payment-batches/{batch['id']}/release")["status"] == "released"
    )


def test_subledger_journals_cannot_be_reversed_through_the_gl(api):
    invoice = api.invoice(number="REV-1", amount=1000, approve=True)
    code = api.err(
        "richard.ashworth",
        "POST",
        f"/journals/{invoice['journal']['id']}/reverse",
        {"gl_date": "2026-10-20", "reason": "oops"},
        409,
    )
    assert code == "subledger_journal"
    with api.env.session() as db:
        assert db.scalar(select(func.count()).select_from(JournalHeader)) == 1
