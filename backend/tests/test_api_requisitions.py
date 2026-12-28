"""Purchase requisitions API (Day 7): raise, approve, convert into a Day 3 draft PO; security.

rachel.stanton (PM) raises, james.holloway (FM) approves, hannah.doyle (PA) converts. Demo data
only (MCUK, project MRD); a requisition posts nothing and is not a commitment.
"""

import api_factories
import bar_journeys
import pytest
from bar_journeys import api, call

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
REQUESTER = "rachel.stanton"
APPROVER = "james.holloway"
CONVERTER = "hannah.doyle"
AUDITOR = "samuel.fenwick"
SUPPLIER = "SUP-UK-KESTR"


def get(ctx, user, path, **params):
    """A GET that must succeed (`api` reserves `status` for the expected HTTP status)."""
    response = call(ctx, user, "GET", path, **params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def ctx(d3_env):
    return api_factories.d4_context(d3_env)


def code(response) -> str:
    return response.json()["detail"]["code"]


def line(**extra) -> dict:
    body = {
        "description": "Scaffold boards",
        "account_code": "5100",
        "project_code": "MRD",
        "quantity_centi": 1000,
        "unit": "each",
        "unit_price_minor": 2500,
        "suggested_supplier_code": SUPPLIER,
    }
    body.update(extra)
    return body


def body(ctx, lines=None, **extra) -> dict:
    return {
        "company_id": ctx["company"],
        "needed_by": "2026-12-01",
        "description": "Boards for MRD",
        "requisition_date": "2026-11-10",
        "lines": [line()] if lines is None else lines,
        **extra,
    }


def create(ctx, user=REQUESTER, **kw) -> dict:
    return api(ctx, user, "POST", "/purchase-requisitions", body(ctx, **kw), 201)


def url(req, tail="") -> str:
    return f"/purchase-requisitions/{req['id']}{tail}"


def approved(ctx) -> dict:
    req = create(ctx)
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    return api(ctx, APPROVER, "POST", url(req, "/approve"))


def test_raise_approve_convert_to_a_draft_po_posting_nothing(ctx):
    journals = bar_journeys.journal_count(ctx["env"])
    req = create(ctx)
    assert req["requisition_number"].startswith("REQ-UK-2026-")
    assert req["status"] == "draft" and req["total_minor"] == 25000
    assert req["allowed_actions"] == ["edit", "submit"]
    assert req["lines"][0]["quantity"] == "10.00"
    assert req["lines"][0]["suggested_supplier"]["code"] == SUPPLIER
    sent = api(ctx, REQUESTER, "POST", url(req, "/submit"))
    assert sent["status"] == "pending_approval" and sent["allowed_actions"] == []
    assert api(ctx, APPROVER, "GET", url(req))["allowed_actions"] == ["approve", "reject"]
    done = api(ctx, APPROVER, "POST", url(req, "/approve"))
    assert done["status"] == "approved" and done["approved_by"]["full_name"] == "James Holloway"
    assert api(ctx, CONVERTER, "GET", url(req))["allowed_actions"] == ["convert"]
    po = api(ctx, CONVERTER, "POST", url(req, "/convert"), {"order_date": "2026-11-11"}, 201)
    assert po["status"] == "draft" and po["total_minor"] == 25000
    after = api(ctx, CONVERTER, "GET", url(req))
    assert after["status"] == "converted"
    assert after["purchase_order"] == {"id": po["id"], "number": po["po_number"]}
    assert after["allowed_actions"] == []
    assert bar_journeys.journal_count(ctx["env"]) == journals
    again = call(ctx, CONVERTER, "POST", url(req, "/convert"))
    assert (again.status_code, code(again)) == (409, "invalid_status")
    # The PO follows the Day 3 workflow unchanged.
    api(ctx, CONVERTER, "POST", f"/purchase-orders/{po['id']}/submit")
    assert (
        api(ctx, APPROVER, "POST", f"/purchase-orders/{po['id']}/approve")["status"] == "approved"
    )


def test_conversion_needs_a_supplier_in_the_companys_currency(ctx):
    req = create(ctx, lines=[line(suggested_supplier_code=None)])
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    api(ctx, APPROVER, "POST", url(req, "/approve"))
    none = call(ctx, CONVERTER, "POST", url(req, "/convert"))
    assert (none.status_code, code(none)) == (422, "supplier_required")
    eur = call(ctx, CONVERTER, "POST", url(req, "/convert"), {"supplier_code": "SUP-DE-BAYRN"})
    assert code(eur) in ("currency_mismatch", "unknown_counterparty")
    ok = api(ctx, CONVERTER, "POST", url(req, "/convert"), {"supplier_code": SUPPLIER}, 201)
    assert ok["status"] == "draft"


def test_unapproved_or_rejected_requisitions_cannot_be_converted(ctx):
    req = create(ctx)
    early = call(ctx, CONVERTER, "POST", url(req, "/convert"))
    assert (early.status_code, code(early)) == (409, "invalid_status")
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    short = call(ctx, APPROVER, "POST", url(req, "/reject"), {"reason": "no"})
    assert short.status_code == 422
    rejected = api(ctx, APPROVER, "POST", url(req, "/reject"), {"reason": "Not in budget"})
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "Not in budget"
    assert call(ctx, CONVERTER, "POST", url(req, "/convert")).status_code == 409


def test_edit_only_while_draft_and_by_the_requester(ctx):
    req = create(ctx)
    edited = api(ctx, REQUESTER, "PUT", url(req), {"lines": [line(quantity_centi=2000)]})
    assert edited["total_minor"] == 50000
    assert call(ctx, APPROVER, "PUT", url(req), {"description": "x"}).status_code == 403
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    locked = call(ctx, REQUESTER, "PUT", url(req), {"description": "late"})
    assert (locked.status_code, code(locked)) == (409, "invalid_status")


def test_line_validation(ctx):
    def post(lines):
        return call(ctx, REQUESTER, "POST", "/purchase-requisitions", body(ctx, lines))

    assert code(post([line(unit="furlong")])) == "invalid_unit"
    assert post([line(quantity_centi=0)]).status_code == 422
    assert post([line(unit_price_minor=-1)]).status_code == 422
    assert post([line(unit_price_minor=1.5)]).status_code == 422
    assert code(post([])) == "invalid_lines"
    assert code(post([line(account_code="1010")])) == "invalid_account"
    assert code(post([line(project_code="NOSUCH")])) == "unknown_project"
    assert code(post([line(suggested_supplier_code="SUP-NOPE")])) == "unknown_counterparty"
    assert post([{**line(), "surprise": 1}]).status_code == 422
    assert (
        call(
            ctx, REQUESTER, "POST", "/purchase-requisitions", body(ctx, company_id=999999)
        ).status_code
        == 404
    )


def test_the_requester_cannot_approve_or_reject_their_own(ctx):
    req = create(ctx)
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    own = call(ctx, REQUESTER, "POST", url(req, "/approve"))
    assert (own.status_code, code(own)) == (403, "segregation_of_duties")
    own_reject = call(ctx, REQUESTER, "POST", url(req, "/reject"), {"reason": "Withdraw it"})
    assert (own_reject.status_code, code(own_reject)) == (403, "segregation_of_duties")
    assert api(ctx, REQUESTER, "GET", url(req))["allowed_actions"] == []


def test_visibility_and_the_queue(ctx):
    req = create(ctx)
    api(ctx, REQUESTER, "POST", url(req, "/submit"))
    assert call(ctx, "callum.reid", "GET", url(req)).status_code == 404
    assert (
        api(ctx, "callum.reid", "GET", "/purchase-requisitions", company_id=ctx["company"])["total"]
        == 0
    )
    for user in (APPROVER, CONVERTER, AUDITOR, REQUESTER):
        listed = api(ctx, user, "GET", "/purchase-requisitions", company_id=ctx["company"])
        assert [r["id"] for r in listed["items"]] == [req["id"]], user
    assert (
        api(ctx, APPROVER, "GET", "/purchase-requisitions", company_id=ctx["company"], mine=True)[
            "items"
        ]
        == []
    )
    items = [i for i in api(ctx, APPROVER, "GET", "/approvals", company_id=ctx["company"])["items"]
             if i["type"] == "purchase_requisition"]  # fmt: skip
    assert [(i["id"], i["number"]) for i in items] == [(req["id"], req["requisition_number"])]
    mine = api(ctx, REQUESTER, "GET", "/approvals", company_id=ctx["company"])["items"]
    assert [i for i in mine if i["type"] == "purchase_requisition"] == []
    api(ctx, APPROVER, "POST", url(req, "/approve"))
    after = api(ctx, APPROVER, "GET", "/approvals", company_id=ctx["company"])["items"]
    assert [i for i in after if i["type"] == "purchase_requisition"] == []
    only = get(ctx, APPROVER, "/purchase-requisitions", company_id=ctx["company"], status="draft")
    assert only["total"] == 0


def test_permissions_auditor_sys_admin_and_other_companies(ctx):
    req = approved(ctx)
    assert call(ctx, AUDITOR, "POST", "/purchase-requisitions", body(ctx)).status_code == 403
    assert call(ctx, AUDITOR, "POST", url(req, "/convert")).status_code == 403
    assert call(ctx, AUDITOR, "POST", url(req, "/approve")).status_code == 403
    assert call(ctx, "callum.reid", "POST", url(req, "/convert")).status_code == 404
    assert (
        call(
            ctx, "daniel.pryor", "GET", "/purchase-requisitions", company_id=ctx["company"]
        ).status_code
        == 403
    )
    assert call(ctx, "daniel.pryor", "POST", "/purchase-requisitions", body(ctx)).status_code == 403
    assert call(ctx, APPROVER, "POST", url(req, "/convert")).status_code in (201, 403)
    for method, path, payload in (
        ("GET", "/purchase-requisitions", None),
        ("GET", url(req), None),
        ("POST", url(req, "/approve"), None),
        ("POST", url(req, "/convert"), None),
        ("POST", "/purchase-requisitions", body(ctx)),
    ):
        params = (
            {"company_id": ctx["company"]}
            if path == "/purchase-requisitions" and method == "GET"
            else {}
        )
        assert call(ctx, "stefan.kruger", method, path, payload, **params).status_code == 404, path
    assert call(ctx, REQUESTER, "GET", "/purchase-requisitions/999999").status_code == 404
