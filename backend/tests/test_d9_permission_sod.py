"""Day 9 (AC8 part 2): for every approve route of Days 2-8 the PREPARER gets 403
`segregation_of_duties`, through the HTTP API.

Each case builds one document in a seeded world with the demo actors (the document is prepared and
submitted by its usual preparer), gives that preparer the approving roles of the company so that
only segregation of duties can stop them, and has them try every approve-type action on their own
document. The refusal must be 403 with `detail.code == "segregation_of_duties"` (never `forbidden`,
never the approval matrix) and nothing may change: the document reads back the same and no journal
or ledger row is added.

The approve-type routes are not listed here: they are the routes FLAGGED `sod=True` in the declared
route table (`d9_routes.ROUTE_PERMISSIONS`, the same table as the AC8 permission matrix).
`test_the_exercised_routes_are_exactly_the_flagged_routes` compares the routes exercised here (the
Day 9 ones are exercised in `test_d9_permission_matrix.py`) with the flags, and
`test_every_approval_like_route_is_flagged_or_explained` compares the flags with every route of the
OpenAPI schema whose last path segment is an approval-like verb: such a route is either flagged or
listed in `d9_routes.NOT_SOD` with its reason, so a new approve route fails until it is classified.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import api_factories
import bar_journeys
import pytest
import test_api_ap as t_ap
import test_api_bank_bsr as t_bsr
import test_api_bank_workflow as t_bw
import test_api_contractors as t_con
import test_api_expenses as t_exp
import test_api_fx as t_fx
import test_api_gl as t_gl
import test_api_projects as t_pr
import test_api_requisitions as t_req
import test_api_retention as t_ret
import test_api_treasury as t_tr
from api_factories import API, D3Api, D8Api, add_role, make_user
from bar_journeys import api as bj_api
from d9_routes import (
    APPROVAL_VERBS,
    NOT_SOD,
    PUBLIC,
    ROUTE_PERMISSIONS,
    Needs,
    sod_routes,
)
from sqlalchemy import func, select

from app.models import Company, JournalHeader, LedgerEntry, Role, User, UserRole

d3_template = api_factories.d3_template
d3_env = api_factories.d3_env
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d5_ledger_template = api_factories.d5_ledger_template
d6_ledger_template = api_factories.d6_ledger_template
d4_recon_env = api_factories.d4_recon_env
d4_adjusted_env = api_factories.d4_adjusted_env
d4_closed_env = api_factories.d4_closed_env
d5_ledger_env = api_factories.d5_ledger_env
d6_ledger_env = api_factories.d6_ledger_env

OPENAPI = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"
SOD = "segregation_of_duties"

FC = ("FC", "MCUK")
FD = ("FD", "MCUK")
FM = ("FM", "MCUK")
APPROVERS = [FC, FD, FM]
REASON = {"reason": "This is my own document"}


@dataclass
class Attempt:
    """One refused call: `route` is the OpenAPI path template (as `METHOD /path`)."""

    route: str
    user: str
    path: str
    body: dict | None = None
    view: Callable[[], object] | None = None  # reads the document back (before == after)


CASES: list[tuple[Callable, str, tuple[str, ...]]] = []


def case(world: str, *routes: str):
    """Register a builder: `world` is the environment fixture, `routes` the approve-type routes
    (OpenAPI templates, without the /api/v1 prefix) its attempts exercise."""

    def register(builder: Callable) -> Callable:
        CASES.append((builder, world, tuple(f"POST {route}" for route in routes)))
        return builder

    return register


# --- helpers ------------------------------------------------------------------------------


def client_of(env, user: str):
    clients = env.__dict__.setdefault("_sod_clients", {})
    if user not in clients:
        clients[user] = env.client(user)
    return clients[user]


def viewer(env, user: str, path: str) -> Callable[[], object]:
    def read():
        response = client_of(env, user).get(f"{API}{path}")
        assert response.status_code == 200, f"GET {path}: {response.text}"
        return response.json()

    return read


def grant(env, user: str, *roles: tuple[str, str | None]) -> None:
    """Give `user` the roles they do not hold yet (a test setup, not an API call)."""
    with env.session() as db:
        held = set(
            db.execute(
                select(Role.code, Company.code)
                .select_from(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .join(User, User.id == UserRole.user_id)
                .outerjoin(Company, Company.id == UserRole.company_id)
                .where(User.username == user)
            ).all()
        )
    for role in roles:
        if role not in held:
            add_role(env, user, *role)


def approve_and_reject(route: str, user: str, base: str, view) -> list[Attempt]:
    """The approve attempt and the optional reject attempt (same preparer guard)."""
    return [
        Attempt(f"POST {route}/approve", user, f"{base}/approve", None, view),
        Attempt(f"POST {route}/reject", user, f"{base}/reject", REASON, view),
    ]


def counts(env) -> tuple[int, int]:
    with env.session() as db:
        return (
            db.scalar(select(func.count()).select_from(JournalHeader)),
            db.scalar(select(func.count()).select_from(LedgerEntry)),
        )


# --- Day 2: journals ------------------------------------------------------------------------


@case("d3_env", "/journals/{journal_id}/approve", "/journals/{journal_id}/reject")
def journal(env):
    client = client_of(env, "richard.ashworth")
    created = t_gl.create(env, client)
    t_gl.move(client, created["id"], "submit")
    grant(env, "richard.ashworth", FD)
    base = f"/journals/{created['id']}"
    view = viewer(env, "richard.ashworth", base)
    return approve_and_reject("/journals/{journal_id}", "richard.ashworth", base, view)


# --- Day 3: accounts payable, accounts receivable -------------------------------------------


@case("d3_env", "/purchase-orders/{po_id}/approve", "/purchase-orders/{po_id}/reject")
def purchase_order(env):
    api = D3Api(env)
    po = api.po(approve=False)
    api.post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    grant(env, "hannah.doyle", *APPROVERS)
    base = f"/purchase-orders/{po['id']}"
    return approve_and_reject(
        "/purchase-orders/{po_id}", "hannah.doyle", base, viewer(env, "hannah.doyle", base)
    )


@case("d3_env", "/supplier-invoices/{invoice_id}/approve", "/supplier-invoices/{invoice_id}/reject")
def supplier_invoice(env):
    api = D3Api(env)
    invoice = api.invoice(number="SOD-INV", submit=True)
    grant(env, "sophie.hartley", *APPROVERS)
    base = f"/supplier-invoices/{invoice['id']}"
    return approve_and_reject(
        "/supplier-invoices/{invoice_id}",
        "sophie.hartley",
        base,
        viewer(env, "sophie.hartley", base),
    )


@case(
    "d3_env", "/supplier-credit-notes/{note_id}/approve", "/supplier-credit-notes/{note_id}/reject"
)
def supplier_credit_note(env):
    api = D3Api(env)
    invoice = api.invoice(number="SOD-CN", amount=100000, approve=True)
    note = t_ap.credit_note(api, invoice)
    api.post("sophie.hartley", f"/supplier-credit-notes/{note['id']}/submit")
    grant(env, "sophie.hartley", *APPROVERS)
    base = f"/supplier-credit-notes/{note['id']}"
    return approve_and_reject(
        "/supplier-credit-notes/{note_id}",
        "sophie.hartley",
        base,
        viewer(env, "sophie.hartley", base),
    )


@case("d3_env", "/payment-batches/{batch_id}/approve", "/payment-batches/{batch_id}/reject")
def payment_batch_approve(env):
    api = D3Api(env)
    invoice = api.invoice(number="SOD-PB1", amount=5000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [invoice["id"]]}, stage="submitted")
    grant(env, "sophie.hartley", *APPROVERS)
    base = f"/payment-batches/{batch['id']}"
    return approve_and_reject(
        "/payment-batches/{batch_id}", "sophie.hartley", base, viewer(env, "sophie.hartley", base)
    )


@case("d3_env", "/payment-batches/{batch_id}/release")
def payment_batch_release(env):
    """Created by sophie, approved by richard: neither of them may release it."""
    api = D3Api(env)
    invoice = api.invoice(number="SOD-PB2", amount=5000, approve=True)
    batch = api.batch({"SUP-UK-KESTR": [invoice["id"]]}, stage="approved")
    grant(env, "richard.ashworth", ("TREASURY_ANALYST", None))
    grant(env, "sophie.hartley", ("TREASURY_ANALYST", None))
    base = f"/payment-batches/{batch['id']}"
    return [
        Attempt(
            "POST /payment-batches/{batch_id}/release",
            user,
            f"{base}/release",
            None,
            viewer(env, user, base),
        )
        for user in ("richard.ashworth", "sophie.hartley")
    ]


@case("d3_env", "/customer-invoices/{invoice_id}/approve", "/customer-invoices/{invoice_id}/reject")
def customer_invoice(env):
    api = D3Api(env)
    invoice = api.customer_invoice(approve=False)
    api.post("emma.whitfield", f"/customer-invoices/{invoice['id']}/submit")
    grant(env, "emma.whitfield", *APPROVERS)
    base = f"/customer-invoices/{invoice['id']}"
    return approve_and_reject(
        "/customer-invoices/{invoice_id}",
        "emma.whitfield",
        base,
        viewer(env, "emma.whitfield", base),
    )


@case("d3_env", "/customer-receipts/{receipt_id}/approve", "/customer-receipts/{receipt_id}/reject")
def customer_receipt(env):
    api = D3Api(env)
    invoice = api.customer_invoice()
    receipt = api.receipt(invoice, approve=False)
    api.post("emma.whitfield", f"/customer-receipts/{receipt['id']}/submit")
    grant(env, "emma.whitfield", *APPROVERS)
    base = f"/customer-receipts/{receipt['id']}"
    return approve_and_reject(
        "/customer-receipts/{receipt_id}",
        "emma.whitfield",
        base,
        viewer(env, "emma.whitfield", base),
    )


@case("d3_env", "/timesheets/{timesheet_id}/approve", "/timesheets/{timesheet_id}/reject")
def timesheet(env):
    """The recorder is also the assignment's named approver."""
    api = D3Api(env)
    make_user(env, "dual.ts", [("PROJECT_MANAGER", "MCUK"), ("PROJECT_ACCOUNTANT", "MCUK")])
    grant(env, "dual.ts", FC, FD)
    assignment = api.ok(
        "hannah.doyle",
        "POST",
        "/contractor-assignments",
        t_con.assignment_body(api, approver_username="dual.ts"),
        201,
    )
    sheet = t_con.record(api, assignment, user="dual.ts")
    body = t_con.approve_body(sheet, [4000, 4000, 4000, 4000], reason=None)
    base = f"/timesheets/{sheet['id']}"
    view = viewer(env, "dual.ts", base)
    return [
        Attempt(
            "POST /timesheets/{timesheet_id}/approve", "dual.ts", f"{base}/approve", body, view
        ),
        Attempt(
            "POST /timesheets/{timesheet_id}/reject", "dual.ts", f"{base}/reject", REASON, view
        ),
    ]


# --- Day 4: banking -------------------------------------------------------------------------


def propose_adjustments(env) -> tuple[dict, dict]:
    """harriet.lowe (treasury) confirms the proposals and proposes both adjustments; she is also
    given the controller's approving roles."""
    ctx = api_factories.d4_context(env)
    grant(env, "harriet.lowe", FC, FD)
    rec = api_factories._first_reconciliation(ctx)
    rec = bar_journeys.confirm_bar_proposals(ctx, rec)
    for kind in ("bank_charges", "suspense"):
        rec = bj_api(
            ctx,
            "harriet.lowe",
            "POST",
            f"/reconciliations/{rec['id']}/adjustments",
            {"kind": kind},
            201,
        )
    return ctx, rec


@case(
    "d4_recon_env",
    "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve",
    "/reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject",
)
def reconciliation_adjustment(env):
    _ctx, rec = propose_adjustments(env)
    base = f"/reconciliations/{rec['id']}"
    view = viewer(env, "harriet.lowe", base)
    attempts = []
    for adjustment in rec["adjustments"]:
        path = f"{base}/adjustments/{adjustment['id']}"
        attempts += [
            Attempt(
                "POST /reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/approve",
                "harriet.lowe",
                f"{path}/approve",
                None,
                view,
            ),
            Attempt(
                "POST /reconciliations/{reconciliation_id}/adjustments/{adjustment_id}/reject",
                "harriet.lowe",
                f"{path}/reject",
                REASON,
                view,
            ),
        ]
    return attempts


@case(
    "d4_recon_env",
    "/reconciliations/{reconciliation_id}/sign-off",
    "/reconciliations/{reconciliation_id}/reject-signoff",
)
def reconciliation_sign_off(env):
    """harriet submits the reconciliation, so she cannot sign it off."""
    ctx, rec = propose_adjustments(env)
    rid = rec["id"]
    for adjustment in rec["adjustments"]:
        bj_api(
            ctx,
            "richard.ashworth",
            "POST",
            f"/reconciliations/{rid}/adjustments/{adjustment['id']}/approve",
        )
    bj_api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/submit")
    base = f"/reconciliations/{rid}"
    view = viewer(env, "harriet.lowe", base)
    return [
        Attempt(
            "POST /reconciliations/{reconciliation_id}/sign-off",
            "harriet.lowe",
            f"{base}/sign-off",
            None,
            view,
        ),
        Attempt(
            "POST /reconciliations/{reconciliation_id}/reject-signoff",
            "harriet.lowe",
            f"{base}/reject-signoff",
            REASON,
            view,
        ),
    ]


@case(
    "d4_adjusted_env",
    "/suspense-items/{item_id}/clearance/approve",
    "/suspense-items/{item_id}/clearance/reject",
)
def suspense_clearance(env):
    ctx = api_factories.d4_context(env)
    grant(env, "harriet.lowe", FC, FD)
    item = t_bw.item_of(ctx)
    base = f"/suspense-items/{item['id']}"
    bj_api(ctx, "harriet.lowe", "POST", f"{base}/clearance", t_bw.clearance_body())
    view = viewer(env, "harriet.lowe", base)
    return [
        Attempt(
            "POST /suspense-items/{item_id}/clearance/approve",
            "harriet.lowe",
            f"{base}/clearance/approve",
            None,
            view,
        ),
        Attempt(
            "POST /suspense-items/{item_id}/clearance/reject",
            "harriet.lowe",
            f"{base}/clearance/reject",
            REASON,
            view,
        ),
    ]


@case(
    "d4_closed_env",
    "/balance-sheet-reconciliations/{record_id}/review",
    "/balance-sheet-reconciliations/{record_id}/reject",
)
def balance_sheet_reconciliation(env):
    ctx = api_factories.d4_context(env)
    periods = bj_api(
        ctx, "richard.ashworth", "GET", "/financial-periods", company_id=ctx["company"]
    )
    ctx["period"] = next(p for p in periods if p["name"] == "Oct 2026")
    grant(env, "james.holloway", FC, FD)
    record = t_bsr.prepare(ctx, "james.holloway", "1010")
    base = f"{t_bsr.BSR}/{record['id']}"

    def view():
        return t_bsr.overview(ctx, "james.holloway")

    return [
        Attempt(
            "POST /balance-sheet-reconciliations/{record_id}/review",
            "james.holloway",
            f"{base}/review",
            None,
            view,
        ),
        Attempt(
            "POST /balance-sheet-reconciliations/{record_id}/reject",
            "james.holloway",
            f"{base}/reject",
            REASON,
            view,
        ),
    ]


# --- Day 5: treasury ------------------------------------------------------------------------


@case(
    "d5_ledger_env",
    "/fx-revaluations/{revaluation_id}/approve",
    "/fx-revaluations/{revaluation_id}/reject",
)
def fx_revaluation(env):
    ctx = t_fx.new_ctx(env)
    created = bj_api(ctx, "richard.ashworth", "POST", "/fx-revaluations", t_fx.reval_body(ctx), 201)
    grant(env, "richard.ashworth", FD)
    base = f"/fx-revaluations/{created['id']}"
    return approve_and_reject(
        "/fx-revaluations/{revaluation_id}",
        "richard.ashworth",
        base,
        viewer(env, "richard.ashworth", base),
    )


@case(
    "d5_ledger_env",
    "/fx-transactions/{transaction_id}/approve",
    "/fx-transactions/{transaction_id}/reject",
)
def fx_transaction(env):
    ctx = t_tr.new_ctx(env)
    created = bj_api(ctx, "harriet.lowe", "POST", "/fx-transactions", t_tr.tx_body(ctx), 201)
    grant(env, "harriet.lowe", FC, FD)
    base = f"/fx-transactions/{created['id']}"
    return approve_and_reject(
        "/fx-transactions/{transaction_id}",
        "harriet.lowe",
        base,
        viewer(env, "harriet.lowe", base),
    )


@case(
    "d5_ledger_env",
    "/intercompany-transactions/{record_id}/approve",
    "/intercompany-transactions/{record_id}/reject",
)
def intercompany_transaction(env):
    ctx = t_tr.new_ctx(env)
    created = bj_api(
        ctx, "harriet.lowe", "POST", "/intercompany-transactions", t_tr.ic_body(ctx), 201
    )
    grant(env, "harriet.lowe", ("GROUP_FD", None), FC, FD)
    base = f"/intercompany-transactions/{created['id']}"
    return approve_and_reject(
        "/intercompany-transactions/{record_id}",
        "harriet.lowe",
        base,
        viewer(env, "harriet.lowe", base),
    )


# --- Day 6: project finance and retention -------------------------------------------------------

PROJECT_ROUTES = {
    "budget": "/project-budgets/{budget_id}",
    "take-on": "/project-take-ons/{take_on_id}",
    "forecast": "/project-forecasts/{forecast_id}",
    "variation": "/project-variations/{variation_id}",
    "wip": "/work-in-progress/{wip_id}",
}


@case(
    "d6_ledger_env",
    "/project-budgets/{budget_id}/approve",
    "/project-take-ons/{take_on_id}/approve",
    "/project-forecasts/{forecast_id}/approve",
    "/project-variations/{variation_id}/approve",
    "/work-in-progress/{wip_id}/approve",
    "/project-budgets/{budget_id}/reject",
    "/project-take-ons/{take_on_id}/reject",
    "/project-forecasts/{forecast_id}/reject",
    "/project-variations/{variation_id}/reject",
    "/work-in-progress/{wip_id}/reject",
)
def project_records(env):
    ctx = t_pr.setup(env)
    records = t_pr.prepare_all(ctx)
    attempts = []
    for name, template in PROJECT_ROUTES.items():
        user = t_pr.PREPARER[name]
        grant(env, user, FC, FD)
        record_id = records[name]["id"]
        base = t_pr.APPROVE_PATH[name].format(record_id)

        def view(name=name, user=user, record_id=record_id):
            return t_pr.listed(ctx, user, name, record_id)

        attempts += approve_and_reject(template, user, base, view)
    return attempts


@case(
    "d6_ledger_env",
    "/retention-releases/{release_id}/approve",
    "/retention-releases/{release_id}/reject",
)
def retention_release(env):
    ctx = t_ret.setup(env)
    release = t_ret.prepare_2(ctx)
    grant(env, "emma.whitfield", FC, FD)
    base = f"/retention-releases/{release['id']}"
    return approve_and_reject(
        "/retention-releases/{release_id}",
        "emma.whitfield",
        base,
        viewer(env, "emma.whitfield", base),
    )


# --- Day 7: payroll, expenses, requisitions ---------------------------------------------------


@case("d3_env", "/payroll-runs/{run_id}/approve", "/payroll-runs/{run_id}/reject")
def payroll_run(env):
    ctx = api_factories.d4_context(env)
    grant(env, bar_journeys.PAYROLL_PREPARER, FC, FD)
    run = bar_journeys.prepare_g_run(ctx)
    user = bar_journeys.PAYROLL_PREPARER
    base = f"/payroll-runs/{run['id']}"
    return approve_and_reject("/payroll-runs/{run_id}", user, base, viewer(env, user, base))


@case("d3_env", "/payroll-runs/{run_id}/pay", "/payroll-runs/{run_id}/adopt-net-pay")
def payroll_run_approved(env):
    """An approved run: the preparer may neither pay it nor adopt a net pay journal for it."""
    ctx = api_factories.d4_context(env)
    user = bar_journeys.PAYROLL_PREPARER
    grant(env, user, FC, FD)
    run = bar_journeys.prepare_g_run(ctx)
    base = f"/payroll-runs/{run['id']}"
    bj_api(ctx, bar_journeys.PAYROLL_APPROVER, "POST", f"{base}/approve")
    view = viewer(env, user, base)
    return [
        Attempt("POST /payroll-runs/{run_id}/pay", user, f"{base}/pay", None, view),
        Attempt(
            "POST /payroll-runs/{run_id}/adopt-net-pay",
            user,
            f"{base}/adopt-net-pay",
            {"journal_id": 1},
            view,
        ),
    ]


@case(
    "d3_env",
    "/expense-claims/{claim_id}/manager-approve",
    "/expense-claims/{claim_id}/reject",
    "/expense-claims/{claim_id}/finance-approve",
    "/expense-reimbursements/{batch_id}/approve",
    "/expense-reimbursements/{batch_id}/reject",
)
def expenses(env):
    ctx = api_factories.d4_context(env)
    for user, roles in (
        (t_exp.CLAIMANT, [FC, FD, ("PROJECT_MANAGER", "MCUK")]),
        (t_exp.MANAGER, [FC, FD]),
        (t_exp.PREPARER, [FC, FD]),
    ):
        grant(env, user, *roles)
    attempts = []
    # manager stage: the claimant is the "preparer"
    claim = t_exp.submitted(ctx)
    base = t_exp.url(claim)
    view = viewer(env, t_exp.CLAIMANT, base)
    attempts.append(
        Attempt(
            "POST /expense-claims/{claim_id}/manager-approve",
            t_exp.CLAIMANT,
            f"{base}/manager-approve",
            None,
            view,
        )
    )
    attempts.append(
        Attempt(
            "POST /expense-claims/{claim_id}/reject",
            t_exp.CLAIMANT,
            f"{base}/reject",
            {"stage": "manager", "reason": "This is my own claim"},
            view,
        )
    )
    # finance stage: the claimant and the manager who already approved are both refused
    claim = t_exp.manager_approved(ctx)
    base = t_exp.url(claim)
    for user in (t_exp.CLAIMANT, t_exp.MANAGER):
        attempts.append(
            Attempt(
                "POST /expense-claims/{claim_id}/finance-approve",
                user,
                f"{base}/finance-approve",
                None,
                viewer(env, user, base),
            )
        )
    # reimbursement batch: its preparer
    t_exp.approved(ctx)
    batch = bj_api(
        ctx, t_exp.PREPARER, "POST", "/expense-reimbursements", t_exp.batch_body(ctx), 201
    )
    base = f"/expense-reimbursements/{batch['id']}"
    attempts += approve_and_reject(
        "/expense-reimbursements/{batch_id}",
        t_exp.PREPARER,
        base,
        viewer(env, t_exp.PREPARER, base),
    )
    return attempts


@case(
    "d3_env",
    "/purchase-requisitions/{requisition_id}/approve",
    "/purchase-requisitions/{requisition_id}/reject",
)
def purchase_requisition(env):
    ctx = api_factories.d4_context(env)
    requisition = t_req.create(ctx)
    bj_api(ctx, t_req.REQUESTER, "POST", t_req.url(requisition, "/submit"))
    grant(env, t_req.REQUESTER, *APPROVERS)
    base = t_req.url(requisition)
    return approve_and_reject(
        "/purchase-requisitions/{requisition_id}",
        t_req.REQUESTER,
        base,
        viewer(env, t_req.REQUESTER, base),
    )


# --- Day 8: budgets, forecasts, management accounts ---------------------------------------------


@case("d3_env", "/budgets/{budget_id}/approve", "/budgets/{budget_id}/reject")
def budget(env):
    d8 = D8Api(env)
    submitted = d8.budget("submitted")
    grant(env, api_factories.D8_PREPARER, FC, FD)
    base = f"/budgets/{submitted['id']}"
    user = api_factories.D8_PREPARER
    return approve_and_reject("/budgets/{budget_id}", user, base, viewer(env, user, base))


@case("d3_env", "/forecasts/{version_id}/approve", "/forecasts/{version_id}/reject")
def forecast(env):
    d8 = D8Api(env)
    approved = d8.budget("approved")
    submitted = d8.forecast(approved, "submitted")
    user = api_factories.D8_PREPARER
    grant(env, user, FC, FD)
    base = f"/forecasts/{submitted['id']}"
    return approve_and_reject("/forecasts/{version_id}", user, base, viewer(env, user, base))


@case("d3_env", "/management-accounts/{pack_id}/issue")
def management_accounts_pack(env):
    d8 = D8Api(env)
    user = "richard.ashworth"
    pack = d8.pack(user=user)
    d8.post(user, f"/management-accounts/{pack['id']}/submit")
    grant(env, user, FD)
    base = f"/management-accounts/{pack['id']}"
    return [
        Attempt(
            "POST /management-accounts/{pack_id}/issue",
            user,
            f"{base}/issue",
            None,
            viewer(env, user, base),
        )
    ]


# --- the generic test -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("builder", "world", "routes"),
    [pytest.param(*entry, id=entry[0].__name__) for entry in CASES],
)
def test_the_preparer_is_refused_with_segregation_of_duties(request, builder, world, routes):
    env = request.getfixturevalue(world)
    attempts = builder(env)
    assert set(routes) <= {a.route for a in attempts}, "the builder skipped a declared route"
    for attempt in attempts:
        before_state = attempt.view() if attempt.view else None
        before_counts = counts(env)
        response = client_of(env, attempt.user).post(f"{API}{attempt.path}", json=attempt.body)
        assert response.status_code == 403, f"{attempt.route} {attempt.user}: {response.text}"
        detail = response.json()["detail"]
        assert isinstance(detail, dict) and detail["code"] == SOD, (attempt.route, response.text)
        assert counts(env) == before_counts, f"{attempt.route}: the ledger moved"
        if attempt.view:
            assert attempt.view() == before_state, f"{attempt.route}: the document changed"


def test_the_exercised_routes_are_exactly_the_flagged_routes():
    """Every approve-type route of Days 2-8 (flag `sod=True`) is exercised here, and no other."""
    exercised = {
        tuple(route.split(" ", 1)) for _builder, _world, routes in CASES for route in routes
    }
    flagged = {key for key in sod_routes() if key not in api_factories.DAY9_ROUTES}
    assert flagged == exercised, {
        "flagged routes nobody exercises": sorted(flagged - exercised),
        "exercised routes that are not flagged": sorted(exercised - flagged),
    }
    assert len(flagged) == 59, len(flagged)


def test_every_approval_like_route_is_flagged_or_explained():
    """No route whose last segment reads as an approval escapes the table: flagged, or NOT_SOD."""
    spec = json.loads(OPENAPI.read_text(encoding="utf-8"))
    like = {
        (method.upper(), path.removeprefix("/api/v1"))
        for path, operations in spec["paths"].items()
        if path.rstrip("/").rsplit("/", 1)[-1] in APPROVAL_VERBS
        for method in operations
        if method.upper() != "GET"
    }
    flagged = sod_routes()
    assert all(NOT_SOD.values()), "every NOT_SOD entry needs a reason"
    assert not flagged & set(NOT_SOD), "a route is both flagged and excused"
    assert like <= flagged | set(NOT_SOD), sorted(like - flagged - set(NOT_SOD))
    assert set(NOT_SOD) <= like, "NOT_SOD names a route that is not approval-like"
    assert set(NOT_SOD) <= set(ROUTE_PERMISSIONS)
    # a flagged route must be a real, permissioned route (never the public login)
    for route in flagged:
        need = ROUTE_PERMISSIONS[route]
        assert isinstance(need, Needs) and need != PUBLIC, route
    assert len(flagged) == 63 and len(NOT_SOD) == 2  # 59 of Days 2-8, 4 of Day 9
