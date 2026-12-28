"""Expenses API (Day 7): claims, the two approval stages, posting, reimbursement batches and the
2240 balances, with the non-bar demo actors in an isolated seeded database.

Decision D4: claims are MCUK, November 2026, project MRD, reimbursed from BA-UK-GBP-02 (GL 1011);
nothing is posted to October, to MCUK 1010 or to project BTH. callum.reid (EMPLOYEE) claims,
michael.brennan (PM, his line manager) approves as manager, james.holloway (FM) approves as
finance, sophie.hartley (AP) prepares the batch and richard.ashworth (FC) approves it.
Amounts, limits and rates come from the seeded (illustrative) categories at run time.
"""

import api_factories
import pytest
from api_factories import add_role
from bar_journeys import api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
CLAIMANT = "callum.reid"
MANAGER = "michael.brennan"
FINANCE = "james.holloway"
PREPARER = "sophie.hartley"
BATCH_APPROVER = "richard.ashworth"
OTHER = "hannah.doyle"  # holds expenses.claim, not expenses.read, not callum's manager
AUDITOR = "samuel.fenwick"
NOV = "2026-11-10"
BANK = "BA-UK-GBP-02"
BANK_GL = "1011"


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


def categories(ctx) -> dict[str, dict]:
    page = api(ctx, CLAIMANT, "GET", "/expense-categories", company_id=ctx["company"])
    return {c["code"]: c for c in page["items"]}


def line(category: str, amount: int | None = None, **extra) -> dict:
    body = {
        "expense_date": NOV,
        "category_code": category,
        "description": f"{category.title()} (test)",
        "project_code": "MRD",
    }
    if amount is not None:
        body["amount_minor"] = amount
    body.update(extra)
    return body


def claim_body(ctx, lines=None, **extra) -> dict:
    body = {
        "company_id": ctx["company"],
        "purpose": "Site visit, Manchester",
        "claim_date": NOV,
        "lines": [line("TRAVEL", 12000), line("MILEAGE", miles_centi=5000)]
        if lines is None
        else lines,
    }
    body.update(extra)
    return body


def new_claim(ctx, user=CLAIMANT, lines=None, **extra) -> dict:
    return api(ctx, user, "POST", "/expense-claims", claim_body(ctx, lines, **extra), 201)


def url(claim: dict, tail: str = "") -> str:
    return f"/expense-claims/{claim['id']}{tail}"


def submitted(ctx, **kw) -> dict:
    claim = new_claim(ctx, **kw)
    return api(ctx, CLAIMANT, "POST", url(claim, "/submit"))


def manager_approved(ctx) -> dict:
    claim = submitted(ctx)
    return api(ctx, MANAGER, "POST", url(claim, "/manager-approve"))


def approved(ctx) -> dict:
    claim = manager_approved(ctx)
    return api(ctx, FINANCE, "POST", url(claim, "/finance-approve"))


def project_id(ctx, code="MRD") -> int:
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
    return next(p for p in projects if p["code"] == code)["id"]


def audit_actions(ctx, prefix="expense_") -> set[str]:
    with ctx["env"].session() as db:
        return set(db.scalars(select(AuditLog.action).where(AuditLog.action.like(f"{prefix}%"))))


def ledger(ctx, account: str, user="richard.ashworth") -> dict:
    return api(ctx, user, "GET", "/ledger", company_id=ctx["company"], account_code=account)


# --- the claim and its journal ---------------------------------------------------------------


def test_the_claim_goes_through_both_approvals_and_posts_to_mrd_in_november(ctx):
    rates = categories(ctx)
    claim = new_claim(ctx)
    assert claim["claim_number"].startswith("EXP-UK-2026-")
    assert claim["status"] == "draft"
    assert claim["allowed_actions"] == ["edit", "submit"]
    mileage_rate = rates["MILEAGE"]["mileage_rate_minor"]
    assert claim["lines"][1]["amount_minor"] == (5000 * mileage_rate + 50) // 100
    assert claim["lines"][1]["miles_centi"] == 5000
    assert claim["total_minor"] == 12000 + claim["lines"][1]["amount_minor"]
    assert claim["claimant"]["full_name"] == "Callum Reid"
    assert claim["created_by"]["id"] == claim["claimant"]["id"]
    assert claim["line_manager"]["full_name"] == "Michael Brennan"
    assert claim["lines"][0]["project"]["code"] == "MRD"
    assert claim["lines"][0]["cost_centre"]["code"]  # the employee's cost centre by default
    assert "illustrative" in claim["policy_label"].lower()

    sent = api(ctx, CLAIMANT, "POST", url(claim, "/submit"))
    assert sent["status"] == "submitted" and sent["submitted_at"]
    assert sent["allowed_actions"] == []
    assert api(ctx, MANAGER, "GET", url(claim))["allowed_actions"] == ["manager_approve", "reject"]
    assert api(ctx, FINANCE, "GET", url(claim))["allowed_actions"] == []

    manager = api(ctx, MANAGER, "POST", url(claim, "/manager-approve"))
    assert manager["status"] == "manager_approved"
    assert manager["manager_approver"]["full_name"] == "Michael Brennan"
    assert manager["journal"] is None and manager["project_actual_lines"] == []
    assert ledger(ctx, "2240")["entries"] == []  # nothing posted before the finance approval
    assert api(ctx, FINANCE, "GET", url(claim))["allowed_actions"] == ["finance_approve", "reject"]

    done = api(ctx, FINANCE, "POST", url(claim, "/finance-approve"))
    assert done["status"] == "approved"
    assert done["finance_approver"]["full_name"] == "James Holloway"
    assert [a["stage"] for a in done["approvals"]] == ["manager", "finance"]
    journal = api(ctx, FINANCE, "GET", f"/journals/{done['journal']['id']}")
    assert journal["source"] == "expense_claim"
    assert journal["source_reference"] == claim["claim_number"]
    assert journal["source_document"] == {
        "type": "expense_claim",
        "id": claim["id"],
        "number": claim["claim_number"],
    }
    assert journal["gl_date"] == NOV and journal["status"] == "posted"
    assert journal["total_debit_minor"] == journal["total_credit_minor"] == claim["total_minor"]
    *debits, credit = journal["lines"]
    assert [d["account"]["code"] for d in debits] == ["6200", "6210"]
    assert all(d["project"]["code"] == "MRD" and d["cost_centre"] for d in debits)
    assert credit["account"]["code"] == "2240" and credit["side"] == "Cr"
    assert credit["counterparty_type"] == "employee"
    assert credit["counterparty_code"] == claim["employee"]["employee_number"]
    # The claim lines reach Day 6 project actuals through the ledger.
    lines = done["project_actual_lines"]
    assert [item["amount_minor"] for item in lines] == [
        d["functional_amount_minor"] for d in debits
    ]
    assert {item["project_code"] for item in lines} == {"MRD"}
    actuals = api(
        ctx, "hannah.doyle", "GET", f"/projects/{project_id(ctx)}/actual-costs", as_at="2026-11-30"
    )
    assert {item["journal_id"] for item in actuals["lines"]} == {journal["id"]}
    assert actuals["total_minor"] == claim["total_minor"]
    assert api(ctx, "hannah.doyle", "GET", f"/projects/{project_id(ctx, 'BTH')}/actual-costs",
               as_at="2026-11-30")["total_minor"] == 0  # fmt: skip
    assert ledger(ctx, "1010")["entries"] == []  # never MCUK 1010
    assert {
        "expense_claim.created",
        "expense_claim.submitted",
        "expense_claim.manager_approved",
        "expense_claim.finance_approved",
    } <= audit_actions(ctx)


def test_reimbursement_pays_the_employee_from_the_payroll_bank(ctx):
    claim = approved(ctx)
    bank = next(
        a
        for a in api(ctx, "harriet.lowe", "GET", "/bank-accounts", company_id=ctx["company"])[
            "items"
        ]
        if a["code"] == BANK
    )
    assert bank["gl_account"]["code"] == BANK_GL
    page = api(ctx, PREPARER, "GET", "/expense-reimbursements", company_id=ctx["company"])
    assert [c["id"] for c in page["unpaid_claims"]] == [claim["id"]]
    batch = api(
        ctx, PREPARER, "POST", "/expense-reimbursements",
        {"company_id": ctx["company"], "bank_account_code": BANK, "payment_date": "2026-11-20"},
        201,
    )  # fmt: skip
    assert batch["status"] == "pending_approval"
    assert batch["batch_number"].startswith("REB-UK-2026-")
    assert batch["bank_account"]["gl_account_code"] == BANK_GL
    assert batch["total_minor"] == claim["total_minor"]
    assert [c["claim_number"] for c in batch["claims"]] == [claim["claim_number"]]
    assert batch["allowed_actions"] == []  # sophie prepared it
    assert ledger(ctx, BANK_GL)["entries"] == []
    assert (
        api(ctx, PREPARER, "GET", "/expense-reimbursements", company_id=ctx["company"])[
            "unpaid_claims"
        ]
        == []
    )
    assert api(ctx, BATCH_APPROVER, "GET", f"/expense-reimbursements/{batch['id']}")[
        "allowed_actions"
    ] == ["approve", "reject"]

    paid = api(ctx, BATCH_APPROVER, "POST", f"/expense-reimbursements/{batch['id']}/approve")
    assert paid["status"] == "approved" and paid["journal"]["id"]
    assert api(ctx, CLAIMANT, "GET", url(claim))["status"] == "paid"
    journal = api(ctx, BATCH_APPROVER, "GET", f"/journals/{paid['journal']['id']}")
    assert journal["source"] == "expense_reimbursement"
    assert journal["source_document"]["type"] == "expense_reimbursement"
    assert journal["source_document"]["number"] == batch["batch_number"]
    assert journal["gl_date"] == "2026-11-20"
    debit, credit = journal["lines"]
    assert (debit["account"]["code"], debit["side"]) == ("2240", "Dr")
    assert debit["counterparty_type"] == "employee"
    assert (credit["account"]["code"], credit["side"]) == (BANK_GL, "Cr")
    assert ledger(ctx, "1010")["entries"] == []
    balances = api(
        ctx, PREPARER, "GET", "/expense-balances", company_id=ctx["company"], as_at="2026-11-30"
    )
    assert balances["subledger_total_minor"] == balances["ledger_total_minor"] == 0
    assert balances["difference_total_minor"] == 0
    assert "expense_reimbursement.approved" in audit_actions(ctx)


def test_2240_reconciles_to_the_expense_sub_ledger_before_payment(ctx):
    claim = approved(ctx)
    balances = api(
        ctx,
        "james.holloway",
        "GET",
        "/expense-balances",
        company_id=ctx["company"],
        as_at="2026-11-30",
    )
    (row,) = balances["rows"]
    assert row["employee_number"] == claim["employee"]["employee_number"]
    assert row["employee_name"] == "Callum Reid"
    assert (
        row["claimed_minor"]
        == row["subledger_minor"]
        == row["ledger_minor"]
        == claim["total_minor"]
    )
    assert row["difference_minor"] == 0 and balances["difference_total_minor"] == 0
    early = api(
        ctx,
        "james.holloway",
        "GET",
        "/expense-balances",
        company_id=ctx["company"],
        as_at="2026-11-01",
    )
    assert early["rows"] == []
    assert (
        call(ctx, CLAIMANT, "GET", "/expense-balances", company_id=ctx["company"]).status_code
        == 403
    )


# --- lines and policy ------------------------------------------------------------------------


def test_a_line_over_the_illustrative_limit_needs_a_justification(ctx):
    limit = categories(ctx)["TRAVEL"]["policy_limit_minor"]
    over = line("TRAVEL", limit + 100)
    refused = call(ctx, CLAIMANT, "POST", "/expense-claims", claim_body(ctx, [over]))
    assert (refused.status_code, code(refused)) == (422, "justification_required")
    assert refused.json()["detail"]["lines"] == [1]
    claim = new_claim(ctx, lines=[{**over, "justification": "Taxi: last train cancelled"}])
    assert claim["lines"][0]["over_policy"] is True
    assert claim["lines"][0]["policy_limit_minor"] == limit
    summary = api(ctx, CLAIMANT, "GET", "/expense-claims", company_id=ctx["company"])["items"][0]
    assert summary["over_policy_lines"] == 1 and summary["line_count"] == 1


def test_the_daily_limit_counts_the_lines_of_the_same_day(ctx):
    limit = categories(ctx)["SUBSISTENCE"]["policy_limit_minor"]
    half = limit // 2 + 100
    lines = [line("SUBSISTENCE", half), line("SUBSISTENCE", half, justification="Team lunch")]
    claim = new_claim(ctx, lines=lines)
    assert [item["over_policy"] for item in claim["lines"]] == [False, True]


def test_mileage_lines_take_miles_not_amounts(ctx):
    both = call(
        ctx, CLAIMANT, "POST", "/expense-claims",
        claim_body(ctx, [line("MILEAGE", 9999, miles_centi=5000)]),
    )  # fmt: skip
    assert code(both) == "mileage_amount_mismatch"
    no_miles = call(ctx, CLAIMANT, "POST", "/expense-claims", claim_body(ctx, [line("MILEAGE")]))
    assert code(no_miles) == "miles_required"
    miles_on_travel = call(
        ctx,
        CLAIMANT,
        "POST",
        "/expense-claims",
        claim_body(ctx, [line("TRAVEL", 100, miles_centi=100)]),
    )
    assert code(miles_on_travel) == "miles_not_allowed"


def test_line_validation(ctx):
    def post(lines):
        return call(ctx, CLAIMANT, "POST", "/expense-claims", claim_body(ctx, lines))

    assert code(post([line("NOSUCH", 100)])) == "unknown_category"
    assert code(post([line("TRAVEL", 100, project_code="NOSUCH")])) == "unknown_project"
    assert code(post([line("TRAVEL", 100, project_code="TIU2")])) == "unknown_project"
    assert post([line("TRAVEL", 0)]).status_code == 422
    assert post([line("TRAVEL", -5)]).status_code == 422
    assert post([line("TRAVEL", 1.5)]).status_code == 422
    assert post([{**line("TRAVEL", 100), "expense_date": "10/11/2026"}]).status_code == 422
    assert post([{**line("TRAVEL", 100), "surprise": 1}]).status_code == 422
    assert post([{**line("TRAVEL", 100), "description": ""}]).status_code == 422
    assert (
        call(
            ctx, CLAIMANT, "POST", "/expense-claims", {**claim_body(ctx), "purpose": ""}
        ).status_code
        == 422
    )
    assert (
        call(
            ctx, CLAIMANT, "POST", "/expense-claims", {**claim_body(ctx), "company_id": 999999}
        ).status_code
        == 404
    )


def test_a_claim_in_another_companys_project_is_refused(ctx):
    mieg_projects = api(
        ctx, "stefan.kruger", "GET", "/projects", company_id=ctx["env"].company_ids["MIEG"]
    )
    foreign = mieg_projects[0]["code"]
    refused = call(
        ctx,
        CLAIMANT,
        "POST",
        "/expense-claims",
        claim_body(ctx, [line("TRAVEL", 100, project_code=foreign)]),
    )
    assert code(refused) == "project_wrong_company"


def test_categories(ctx):
    page = api(ctx, CLAIMANT, "GET", "/expense-categories", company_id=ctx["company"])
    assert page["total"] == 6
    assert "illustrative" in page["policy_label"].lower()
    assert all(c["is_illustrative"] for c in page["items"])
    by_code = {c["code"]: c for c in page["items"]}
    assert by_code["MILEAGE"]["per"] == "mile" and by_code["MILEAGE"]["account_code"] == "6210"
    assert by_code["TRAVEL"]["account_code"] == "6200"
    assert (
        call(
            ctx, "daniel.pryor", "GET", "/expense-categories", company_id=ctx["company"]
        ).status_code
        == 403
    )


# --- draft, edit, submit ---------------------------------------------------------------------


def test_a_draft_can_be_edited_until_it_is_submitted(ctx):
    claim = new_claim(ctx)
    edited = api(
        ctx, CLAIMANT, "PUT", url(claim),
        {"purpose": "Site visit, Salford", "lines": [line("PARKING", 800)]},
    )  # fmt: skip
    assert edited["purpose"] == "Site visit, Salford"
    assert [item["amount_minor"] for item in edited["lines"]] == [800]
    assert edited["total_minor"] == 800
    api(ctx, CLAIMANT, "POST", url(claim, "/submit"))
    locked = call(ctx, CLAIMANT, "PUT", url(claim), {"purpose": "Too late"})
    assert (locked.status_code, code(locked)) == (409, "invalid_status")
    twice = call(ctx, CLAIMANT, "POST", url(claim, "/submit"))
    assert (twice.status_code, code(twice)) == (409, "invalid_status")


def test_an_empty_claim_cannot_be_submitted(ctx):
    claim = new_claim(ctx, lines=[])
    refused = call(ctx, CLAIMANT, "POST", url(claim, "/submit"))
    assert (refused.status_code, code(refused)) == (422, "empty_document")


def test_only_the_claimant_edits_and_submits_a_draft(ctx):
    claim = new_claim(ctx)
    for user in (FINANCE, BATCH_APPROVER):
        refused = call(ctx, user, "POST", url(claim, "/submit"))
        assert refused.status_code == 403, user
        assert call(ctx, user, "PUT", url(claim), {"purpose": "Hijack"}).status_code == 403
    assert call(ctx, OTHER, "POST", url(claim, "/submit")).status_code == 404


# --- reject and reopen -----------------------------------------------------------------------


def test_the_manager_rejects_and_the_claimant_corrects_and_resubmits(ctx):
    claim = submitted(ctx)
    short = call(ctx, MANAGER, "POST", url(claim, "/reject"), {"stage": "manager", "reason": "no"})
    assert short.status_code == 422
    rejected = api(
        ctx,
        MANAGER,
        "POST",
        url(claim, "/reject"),
        {"stage": "manager", "reason": "Missing receipts"},
    )
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Missing receipts"
    assert rejected["rejected_by"]["full_name"] == "Michael Brennan"
    assert rejected["approvals"][-1]["decision"] == "rejected"
    assert rejected["allowed_actions"] == []  # callum sees it as his own: edit reopens it
    assert api(ctx, CLAIMANT, "GET", url(claim))["allowed_actions"] == ["edit"]
    assert ledger(ctx, "2240")["entries"] == []
    reopened = api(ctx, CLAIMANT, "PUT", url(claim), {"purpose": "Site visit, with receipts"})
    assert reopened["status"] == "draft" and reopened["rejection_reason"] is None
    again = api(ctx, CLAIMANT, "POST", url(claim, "/submit"))
    assert again["status"] == "submitted"


def test_finance_rejects_a_manager_approved_claim(ctx):
    claim = manager_approved(ctx)
    wrong_stage = call(
        ctx, FINANCE, "POST", url(claim, "/reject"), {"stage": "manager", "reason": "Not you"}
    )
    assert wrong_stage.status_code in (403, 409)
    done = api(
        ctx,
        FINANCE,
        "POST",
        url(claim, "/reject"),
        {"stage": "finance", "reason": "Not business use"},
    )
    assert done["status"] == "rejected"
    assert ledger(ctx, "2240")["entries"] == []
    bad = call(
        ctx,
        FINANCE,
        "POST",
        url(claim, "/reject"),
        {"stage": "nonsense", "reason": "Not business use"},
    )
    assert bad.status_code == 422


def test_a_stage_that_does_not_match_the_status_is_409(ctx):
    claim = submitted(ctx)
    early = call(ctx, FINANCE, "POST", url(claim, "/finance-approve"))
    assert (early.status_code, code(early)) == (409, "invalid_status")
    early_reject = call(
        ctx, FINANCE, "POST", url(claim, "/reject"), {"stage": "finance", "reason": "Too early"}
    )
    assert (early_reject.status_code, code(early_reject)) == (409, "invalid_status")
    approved_claim = approved(ctx)
    again = call(ctx, MANAGER, "POST", url(approved_claim, "/manager-approve"))
    assert (again.status_code, code(again)) == (409, "invalid_status")


# --- period -----------------------------------------------------------------------------------


def test_finance_approval_needs_an_open_period_and_leaves_the_claim_unchanged(ctx):
    claim = manager_approved(ctx)
    ctx["env"].set_period_status("MCUK", "Nov 2026", "closed")
    refused = call(ctx, FINANCE, "POST", url(claim, "/finance-approve"))
    assert (refused.status_code, code(refused)) == (409, "period_not_open")
    assert api(ctx, FINANCE, "GET", url(claim))["status"] == "manager_approved"
    ctx["env"].set_period_status("MCUK", "Nov 2026", "open")
    ok = api(ctx, FINANCE, "POST", url(claim, "/finance-approve"), {"gl_date": "2026-11-12"})
    assert ok["status"] == "approved"
    journal = api(ctx, FINANCE, "GET", f"/journals/{ok['journal']['id']}")
    assert journal["gl_date"] == "2026-11-12"


def test_an_explicit_gl_date_must_be_a_plain_date(ctx):
    claim = manager_approved(ctx)
    assert (
        call(
            ctx, FINANCE, "POST", url(claim, "/finance-approve"), {"gl_date": "12/11/2026"}
        ).status_code
        == 422
    )
    assert (
        call(ctx, FINANCE, "POST", url(claim, "/finance-approve"), {"nonsense": 1}).status_code
        == 422
    )


# --- visibility: an employee sees only their own claims --------------------------------------


def test_employees_see_only_their_own_claims(ctx):
    mine = new_claim(ctx)
    theirs = new_claim(ctx, user=OTHER)
    own_list = api(ctx, CLAIMANT, "GET", "/expense-claims", company_id=ctx["company"])
    assert [c["id"] for c in own_list["items"]] == [mine["id"]] and own_list["total"] == 1
    assert call(ctx, CLAIMANT, "GET", url(theirs)).status_code == 404
    assert call(ctx, OTHER, "GET", url(mine)).status_code == 404
    assert call(ctx, CLAIMANT, "POST", url(theirs, "/submit")).status_code == 404
    assert call(ctx, CLAIMANT, "PUT", url(theirs), {"purpose": "x"}).status_code == 404
    assert (
        api(ctx, "megan.price", "GET", "/expense-claims", company_id=ctx["company"])["total"] == 0
    )


def test_holders_of_expenses_read_see_every_claim_and_mine_narrows_it(ctx):
    mine = new_claim(ctx)
    theirs = new_claim(ctx, user=OTHER)
    for user in (FINANCE, PREPARER, "lauren.nicholls", AUDITOR, "richard.ashworth"):
        ids = {
            c["id"]
            for c in api(ctx, user, "GET", "/expense-claims", company_id=ctx["company"])["items"]
        }
        assert {mine["id"], theirs["id"]} <= ids, user
        assert api(ctx, user, "GET", url(mine))["id"] == mine["id"]
    only_mine = api(ctx, OTHER, "GET", "/expense-claims", company_id=ctx["company"], mine=True)
    assert [c["id"] for c in only_mine["items"]] == [theirs["id"]]
    narrowed = api(ctx, FINANCE, "GET", "/expense-claims", company_id=ctx["company"], mine=True)
    assert narrowed["items"] == []


def test_the_line_manager_sees_the_claims_of_the_people_they_manage(ctx):
    mine = new_claim(ctx)
    theirs = new_claim(ctx, user=OTHER)
    ids = {
        c["id"]
        for c in api(ctx, MANAGER, "GET", "/expense-claims", company_id=ctx["company"])["items"]
    }
    assert mine["id"] in ids and theirs["id"] not in ids
    assert call(ctx, MANAGER, "GET", url(theirs)).status_code == 404


def test_status_filter_and_paging(ctx):
    new_claim(ctx)
    submitted(ctx)
    listed = api(ctx, FINANCE, "GET", "/expense-claims", company_id=ctx["company"])
    assert listed["total"] == 2
    only = get(ctx, FINANCE, "/expense-claims", company_id=ctx["company"], status="submitted")
    assert only["total"] == 1 and only["items"][0]["status"] == "submitted"
    paged = api(
        ctx, FINANCE, "GET", "/expense-claims", company_id=ctx["company"], limit=1, offset=1
    )
    assert len(paged["items"]) == 1 and paged["total"] == 2
    assert (
        call(
            ctx, FINANCE, "GET", "/expense-claims", company_id=ctx["company"], status="x"
        ).status_code
        == 422
    )
    assert (
        call(ctx, FINANCE, "GET", "/expense-claims", company_id=ctx["company"], limit=0).status_code
        == 422
    )


def test_hr_creates_a_claim_on_behalf_of_an_employee(ctx):
    me = next(
        e
        for e in api(
            ctx, "lauren.nicholls", "GET", "/employees", company_id=ctx["company"], limit=200
        )["items"]
        if e["full_name"] == "Callum Reid"
    )
    body = claim_body(ctx, employee_id=me["id"])
    on_behalf = api(ctx, "lauren.nicholls", "POST", "/expense-claims", body, 201)
    assert on_behalf["claimant"]["full_name"] == "Callum Reid"
    assert on_behalf["created_by"]["full_name"] != "Callum Reid"
    assert api(ctx, CLAIMANT, "GET", url(on_behalf))["id"] == on_behalf["id"]
    assert call(ctx, OTHER, "POST", "/expense-claims", body).status_code == 403
    assert (
        call(
            ctx, "lauren.nicholls", "POST", "/expense-claims", claim_body(ctx, employee_id=999999)
        ).status_code
        == 404
    )


def test_a_user_with_no_employee_record_cannot_claim(ctx):
    api_factories.make_user(ctx["env"], "no.employee", [("PROJECT_MANAGER", "MCUK")])
    refused = call(ctx, "no.employee", "POST", "/expense-claims", claim_body(ctx))
    assert (refused.status_code, code(refused)) == (422, "no_linked_employee")


# --- approvals queue --------------------------------------------------------------------------


def queue(ctx, user) -> list[dict]:
    return api(ctx, user, "GET", "/approvals", company_id=ctx["company"])["items"]


def test_the_queue_offers_each_stage_to_the_right_person_and_never_the_callers_own(ctx):
    claim = submitted(ctx)
    manager_items = [i for i in queue(ctx, MANAGER) if i["type"] == "expense_claim"]
    assert [(i["id"], i["number"], i["action"]) for i in manager_items] == [
        (claim["id"], claim["claim_number"], "manager_approve")
    ]
    assert manager_items[0]["amount_minor"] == claim["total_minor"]
    assert manager_items[0]["counterparty"] == "Callum Reid"
    assert [i for i in queue(ctx, CLAIMANT) if i["type"] == "expense_claim"] == []
    assert [i for i in queue(ctx, FINANCE) if i["type"] == "expense_claim"] == []
    api(ctx, MANAGER, "POST", url(claim, "/manager-approve"))
    assert [i for i in queue(ctx, MANAGER) if i["type"] == "expense_claim"] == []
    finance_items = [i for i in queue(ctx, FINANCE) if i["type"] == "expense_claim"]
    assert [(i["id"], i["action"]) for i in finance_items] == [(claim["id"], "finance_approve")]
    assert [i for i in queue(ctx, CLAIMANT) if i["type"] == "expense_claim"] == []
    api(ctx, FINANCE, "POST", url(claim, "/finance-approve"))
    assert [i for i in queue(ctx, FINANCE) if i["type"] == "expense_claim"] == []
    assert [i for i in queue(ctx, AUDITOR) if i["type"] == "expense_claim"] == []


def test_the_queue_offers_a_batch_to_the_approver_not_the_preparer(ctx):
    claim = approved(ctx)
    batch = api(
        ctx, PREPARER, "POST", "/expense-reimbursements",
        {"company_id": ctx["company"], "bank_account_code": BANK, "payment_date": "2026-11-20"},
        201,
    )  # fmt: skip
    items = [i for i in queue(ctx, BATCH_APPROVER) if i["type"] == "expense_reimbursement"]
    assert [(i["id"], i["number"], i["action"], i["amount_minor"]) for i in items] == [
        (batch["id"], batch["batch_number"], "approve", claim["total_minor"])
    ]
    assert [i for i in queue(ctx, PREPARER) if i["type"] == "expense_reimbursement"] == []
    assert [i for i in queue(ctx, CLAIMANT) if i["type"] == "expense_reimbursement"] == []


# --- reimbursement batches: refusals ---------------------------------------------------------


def batch_body(ctx, **extra) -> dict:
    return {
        "company_id": ctx["company"],
        "bank_account_code": BANK,
        "payment_date": "2026-11-20",
        **extra,
    }


def test_a_batch_needs_approved_unpaid_claims_and_a_bank_account_of_the_company(ctx):
    nothing = call(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx))
    assert (nothing.status_code, code(nothing)) == (409, "nothing_to_pay")
    claim = approved(ctx)
    unknown = call(
        ctx,
        PREPARER,
        "POST",
        "/expense-reimbursements",
        batch_body(ctx, bank_account_code="BA-UK-GBP-99"),
    )
    assert (unknown.status_code, code(unknown)) == (422, "unknown_bank_account")
    neither = {k: v for k, v in batch_body(ctx).items() if k != "bank_account_code"}
    assert (
        code(call(ctx, PREPARER, "POST", "/expense-reimbursements", neither))
        == "bank_account_required"
    )
    unpayable = call(
        ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx, claim_ids=[999999])
    )
    assert (unpayable.status_code, code(unpayable)) == (409, "claim_not_payable")
    duplicate = call(
        ctx,
        PREPARER,
        "POST",
        "/expense-reimbursements",
        batch_body(ctx, claim_ids=[claim["id"]] * 2),
    )
    assert code(duplicate) == "duplicate_claim"
    chosen = api(
        ctx,
        PREPARER,
        "POST",
        "/expense-reimbursements",
        batch_body(ctx, claim_ids=[claim["id"]]),
        201,
    )
    assert chosen["claim_count"] == 1
    again = call(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx))
    assert (again.status_code, code(again)) == (409, "nothing_to_pay")  # already in a batch


def test_a_batch_payment_date_must_be_in_an_open_period(ctx):
    approved(ctx)
    batch = api(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx), 201)
    ctx["env"].set_period_status("MCUK", "Nov 2026", "closed")
    refused = call(ctx, BATCH_APPROVER, "POST", f"/expense-reimbursements/{batch['id']}/approve")
    assert (refused.status_code, code(refused)) == (409, "period_not_open")
    assert (
        api(ctx, BATCH_APPROVER, "GET", f"/expense-reimbursements/{batch['id']}")["status"]
        == "pending_approval"
    )
    assert ledger(ctx, "2240")["closing_balance_minor"] != 0  # still owed


def test_a_rejected_batch_releases_its_claims(ctx):
    claim = approved(ctx)
    batch = api(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx), 201)
    short = call(
        ctx,
        BATCH_APPROVER,
        "POST",
        f"/expense-reimbursements/{batch['id']}/reject",
        {"reason": "no"},
    )
    assert short.status_code == 422
    rejected = api(
        ctx, BATCH_APPROVER, "POST", f"/expense-reimbursements/{batch['id']}/reject",
        {"reason": "Wrong bank account"},
    )  # fmt: skip
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "Wrong bank account"
    assert api(ctx, FINANCE, "GET", url(claim))["reimbursement_batch"] is None
    page = api(ctx, PREPARER, "GET", "/expense-reimbursements", company_id=ctx["company"])
    assert [c["id"] for c in page["unpaid_claims"]] == [claim["id"]]
    again = call(ctx, BATCH_APPROVER, "POST", f"/expense-reimbursements/{batch['id']}/approve")
    assert (again.status_code, code(again)) == (409, "invalid_status")
    only_rejected = get(
        ctx, PREPARER, "/expense-reimbursements", company_id=ctx["company"], status="rejected"
    )
    assert only_rejected["total"] == 1


# --- segregation of duties --------------------------------------------------------------------


def test_the_manager_approver_cannot_also_give_the_finance_approval(ctx):
    add_role(ctx["env"], MANAGER, "FC", "MCUK")
    claim = manager_approved(ctx)
    refused = call(ctx, MANAGER, "POST", url(claim, "/finance-approve"))
    assert (refused.status_code, code(refused)) == (403, "segregation_of_duties")
    assert api(ctx, MANAGER, "GET", url(claim))["allowed_actions"] == []
    reject = call(
        ctx, MANAGER, "POST", url(claim, "/reject"), {"stage": "finance", "reason": "Second go"}
    )
    assert (reject.status_code, code(reject)) == (403, "segregation_of_duties")
    assert ledger(ctx, "2240")["entries"] == []


def test_the_claimant_cannot_approve_their_own_claim_at_either_stage(ctx):
    add_role(ctx["env"], CLAIMANT, "FC", "MCUK")
    add_role(ctx["env"], CLAIMANT, "PROJECT_MANAGER", "MCUK")
    claim = submitted(ctx)
    manager_stage = call(ctx, CLAIMANT, "POST", url(claim, "/manager-approve"))
    assert manager_stage.status_code == 403
    assert code(manager_stage) in ("segregation_of_duties", "forbidden")
    api(ctx, MANAGER, "POST", url(claim, "/manager-approve"))
    finance_stage = call(ctx, CLAIMANT, "POST", url(claim, "/finance-approve"))
    assert (finance_stage.status_code, code(finance_stage)) == (403, "segregation_of_duties")
    assert api(ctx, CLAIMANT, "GET", url(claim))["allowed_actions"] == []
    reject = call(
        ctx, CLAIMANT, "POST", url(claim, "/reject"), {"stage": "finance", "reason": "Own claim"}
    )
    assert (reject.status_code, code(reject)) == (403, "segregation_of_duties")


def test_only_the_claimants_line_manager_gives_the_manager_approval(ctx):
    claim = submitted(ctx)
    other_pm = call(ctx, "rachel.stanton", "POST", url(claim, "/manager-approve"))
    assert other_pm.status_code == 404  # not visible to a PM who is not his manager
    api(ctx, FINANCE, "GET", url(claim))
    finance_as_manager = call(ctx, FINANCE, "POST", url(claim, "/manager-approve"))
    assert finance_as_manager.status_code == 403  # FM holds the permission but is not the manager
    assert code(finance_as_manager) == "forbidden"
    assert call(ctx, "richard.ashworth", "POST", url(claim, "/manager-approve")).status_code == 403


def test_the_batch_preparer_and_a_claimant_in_the_batch_cannot_approve_it(ctx):
    approved(ctx)
    add_role(ctx["env"], PREPARER, "FC", "MCUK")
    add_role(ctx["env"], CLAIMANT, "FC", "MCUK")
    batch = api(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx), 201)
    base = f"/expense-reimbursements/{batch['id']}"
    own = call(ctx, PREPARER, "POST", f"{base}/approve")
    assert (own.status_code, code(own)) == (403, "segregation_of_duties")
    own_reject = call(ctx, PREPARER, "POST", f"{base}/reject", {"reason": "Withdraw my batch"})
    assert (own_reject.status_code, code(own_reject)) == (403, "segregation_of_duties")
    claimant = call(ctx, CLAIMANT, "POST", f"{base}/approve")
    assert (claimant.status_code, code(claimant)) == (403, "segregation_of_duties")
    assert api(ctx, PREPARER, "GET", base)["allowed_actions"] == []
    assert api(ctx, CLAIMANT, "GET", base)["allowed_actions"] == ["reject"]
    assert api(ctx, BATCH_APPROVER, "GET", base)["allowed_actions"] == ["approve", "reject"]
    assert ledger(ctx, BANK_GL)["entries"] == []


# --- security: permissions, companies, auditor -------------------------------------------------


def test_the_auditor_reads_everything_and_changes_nothing(ctx):
    claim = approved(ctx)
    batch = api(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx), 201)
    assert api(ctx, AUDITOR, "GET", url(claim))["id"] == claim["id"]
    assert api(ctx, AUDITOR, "GET", f"/expense-reimbursements/{batch['id']}")["id"] == batch["id"]
    assert (
        api(ctx, AUDITOR, "GET", "/expense-balances", company_id=ctx["company"])["account"]
        == "2240"
    )
    assert api(ctx, AUDITOR, "GET", "/expense-categories", company_id=ctx["company"])["total"] == 6
    for method, path, body in (
        ("POST", "/expense-claims", claim_body(ctx)),
        ("PUT", url(claim), {"purpose": "Edit"}),
        ("POST", url(claim, "/submit"), None),
        ("POST", url(claim, "/manager-approve"), None),
        ("POST", url(claim, "/finance-approve"), None),
        ("POST", url(claim, "/reject"), {"stage": "manager", "reason": "Auditor says no"}),
        ("POST", "/expense-reimbursements", batch_body(ctx)),
        ("POST", f"/expense-reimbursements/{batch['id']}/approve", None),
        ("POST", f"/expense-reimbursements/{batch['id']}/reject", {"reason": "Auditor says no"}),
    ):
        assert call(ctx, AUDITOR, method, path, body).status_code == 403, (method, path)
    assert api(ctx, AUDITOR, "GET", url(claim))["allowed_actions"] == []


def test_the_sys_admin_has_no_expense_access(ctx):
    claim = new_claim(ctx)
    for method, path, params in (
        ("GET", "/expense-claims", {"company_id": ctx["company"]}),
        ("GET", "/expense-reimbursements", {"company_id": ctx["company"]}),
        ("GET", "/expense-balances", {"company_id": ctx["company"]}),
    ):
        assert call(ctx, "daniel.pryor", method, path, **params).status_code == 403
    assert call(ctx, "daniel.pryor", "GET", url(claim)).status_code == 404


def test_other_companies_cannot_see_or_touch_mcuk_expenses(ctx):
    claim = approved(ctx)
    batch = api(ctx, PREPARER, "POST", "/expense-reimbursements", batch_body(ctx), 201)
    foreign = "stefan.kruger"  # FC in MIEG
    assert (
        call(ctx, foreign, "GET", "/expense-claims", company_id=ctx["company"]).status_code == 404
    )
    assert (
        call(ctx, foreign, "GET", "/expense-reimbursements", company_id=ctx["company"]).status_code
        == 404
    )
    assert (
        call(ctx, foreign, "GET", "/expense-balances", company_id=ctx["company"]).status_code == 404
    )
    assert (
        call(ctx, foreign, "GET", "/expense-categories", company_id=ctx["company"]).status_code
        == 404
    )
    assert call(ctx, foreign, "GET", url(claim)).status_code == 404
    assert (
        call(
            ctx, foreign, "POST", url(claim, "/reject"), {"stage": "finance", "reason": "Foreign"}
        ).status_code
        == 404
    )
    assert call(ctx, foreign, "GET", f"/expense-reimbursements/{batch['id']}").status_code == 404
    assert (
        call(ctx, foreign, "POST", f"/expense-reimbursements/{batch['id']}/approve").status_code
        == 404
    )
    assert call(ctx, foreign, "POST", "/expense-claims", claim_body(ctx)).status_code == 404


def test_unknown_records_are_404_and_ids_are_bounded(ctx):
    for path in ("/expense-claims/999999", "/expense-reimbursements/999999"):
        assert call(ctx, FINANCE, "GET", path).status_code == 404
    assert call(ctx, FINANCE, "GET", "/expense-claims/0").status_code == 422
    assert call(ctx, FINANCE, "GET", "/expense-claims/99999999999").status_code == 422
    assert call(ctx, FINANCE, "GET", "/expense-claims/abc").status_code == 422
    assert call(ctx, FINANCE, "GET", "/expense-claims").status_code == 422  # company_id required
