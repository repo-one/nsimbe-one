"""Day 9, plan row C6: after the close of October 2026 every journal-producing route refuses a GL
date in October (engine and existing routes, isolated close world after attempt 2), November still
accepts journals, a raw ledger insert into October is refused by the DB trigger.

`close_world.close_after_template` = the close world after the whole close sequence (attempt 1,
E-J1, H-J5, attempt 2). Dates, figures and company data come from the bar YAML or from that world;
the bodies below are the TESTS' own (non-bar) values. A refusal means: the documented 409
`period_not_open` / 422 `period_closed`, and NOTHING reaches the ledger (ledger entries and posted
journals are counted before and after). Where a route lets a draft be saved first (Day 2 saves a
rejected journal, Day 3 saves a draft invoice) the saved row is asserted not to be posted.

Routes whose subject cannot exist after the real close (the suspense item is cleared by H-J5, E-J1
is posted, the Day 4 reconciliation is signed off) are refused in worlds where October is flipped to
`closed` directly in the database, the way earlier days' tests set up `period_not_open`
(see the last tests of this file; the real close is the first block).
"""

from datetime import date

import api_factories
import bar_journeys
import close_world
import h_world
import pytest
from bar_journeys import C, H, api, call, journals_of
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from test_d9_bar_h import World

from app.database.base import utc_now
from app.engines.ar.invoices import create_and_post_retention_release_invoice
from app.engines.close import period_close
from app.engines.errors import DocumentError
from app.models import (
    Customer,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Project,
    WorkInProgress,
)

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d4_recon_template = api_factories.d4_recon_template
d4_adjusted_template = api_factories.d4_adjusted_template
d4_closed_template = api_factories.d4_closed_template
d6_matched_template = api_factories.d6_matched_template
d7_ledger_template = api_factories.d7_ledger_template
h_shared_template = h_world.h_shared_template
h_before_template = h_world.h_before_template
close_before_template = close_world.close_before_template
close_after_template = close_world.close_after_template

PERIOD = H["inputs"]["period"]
IN_OCTOBER = close_world.october_day(20)
LAST_DAY = PERIOD["end"]
NOVEMBER = close_world.day_after_period(4)
PAYROLL_PREPARER = bar_journeys.PAYROLL_PREPARER
H_J1_LINES = journals_of(H)["H-J1"]["lines"]  # accounts of the tests' own journals
BANK_GL = close_world.control_account("CC2")  # the GBP bank account's GL code (from the YAML)
OCTOBER_NAME = close_world.OPEN_PERIOD_NAME


@pytest.fixture(scope="module")
def aw(close_after_template, tmp_path_factory):
    world = World(close_after_template, tmp_path_factory.mktemp("close_after_env"))
    yield world
    world.close()


def counts(world: World) -> tuple[int, int, int]:
    """(ledger entries, posted journals, journal headers)."""
    world.refresh()
    return (
        world.db.scalar(select(func.count()).select_from(LedgerEntry)),
        world.db.scalar(
            select(func.count()).select_from(JournalHeader).where(JournalHeader.status == "posted")
        ),
        world.db.scalar(select(func.count()).select_from(JournalHeader)),
    )


def posted_unchanged(before: tuple, after: tuple) -> None:
    assert before[:2] == after[:2], "a journal reached the ledger"


def code_of(response) -> str:
    detail = response.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else detail


def refused(response, *codes: str, status: int = 409) -> None:
    assert response.status_code == status, response.text
    assert code_of(response) in codes, response.text


def request(world, user, method, path, body=None, **params):
    return call(world.ctx, user, method, path, body, **params)


def october_period_is_closed(world) -> None:
    assert world.period().status == "closed" and world.period().closed_at is not None


# --- the world itself -------------------------------------------------------------------------


def test_the_world_is_closed_with_two_attempts(aw):
    october_period_is_closed(aw)
    history = period_close.close_history(aw.db, aw.company, aw.p01)
    assert [a.attempt.result for a in history.attempts] == [
        H["expected"]["close_attempts"]["attempt_1"]["result"],
        H["expected"]["close_attempts"]["attempt_2"]["result"],
    ]
    assert [s.action for s in history.signoffs] == ["closed"]


# --- manual journals (Day 2: saved as a draft, rejected on submit with `period_closed`) -------


def manual_body(world, gl_date: str, reference: str) -> dict:
    return {
        "company_id": world.company,
        "journal_type": "standard",
        "gl_date": gl_date,
        "description": "Test journal after the close (not a bar journal)",
        "reference": reference,
        "lines": [
            {"account_code": H_J1_LINES[0]["account"], "side": "Dr", "amount_minor": 1000},
            {"account_code": H_J1_LINES[1]["account"], "side": "Cr", "amount_minor": 1000},
        ],
    }


def test_a_manual_journal_in_october_is_rejected_on_submit_and_never_posts(aw):
    before = counts(aw)
    draft = api(
        aw.ctx, "james.holloway", "POST", "/journals", manual_body(aw, IN_OCTOBER, "D9-1"), 201
    )
    assert draft["status"] == "draft" and draft["period"]["status"] == "closed"
    submitted = request(aw, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    assert submitted.status_code == 422
    detail = submitted.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert [reason["code"] for reason in detail["reasons"]] == ["period_closed"]
    assert api(aw.ctx, "james.holloway", "GET", f"/journals/{draft['id']}")["status"] == "rejected"
    refused(
        request(aw, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve"),
        "invalid_status",
    )
    refused(
        request(aw, "richard.ashworth", "POST", f"/journals/{draft['id']}/post"), "invalid_status"
    )
    posted_unchanged(before, counts(aw))


def test_a_manual_journal_in_november_is_still_accepted(aw):
    before = counts(aw)
    draft = api(
        aw.ctx, "james.holloway", "POST", "/journals", manual_body(aw, NOVEMBER, "D9-NOV"), 201
    )
    api(aw.ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    api(aw.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    posted = api(aw.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/post")
    assert posted["status"] == "posted" and posted["period"]["status"] == "open"
    after = counts(aw)
    assert after[0] == before[0] + 2 and after[1] == before[1] + 1


# --- AP ---------------------------------------------------------------------------------------


def test_an_ap_invoice_dated_in_october_cannot_be_submitted_or_approved(aw):
    before = counts(aw)
    api_driver = api_factories.D3Api(aw.env)
    body = api_driver.invoice_body(number="D9-AP-OCT", date=IN_OCTOBER)
    invoice = api(aw.ctx, "sophie.hartley", "POST", "/supplier-invoices", body, 201)
    assert invoice["status"] == "draft"
    refused(
        request(aw, "sophie.hartley", "POST", f"/supplier-invoices/{invoice['id']}/submit"),
        "period_not_open",
    )
    # a draft cannot be approved at all (status first); the period refusal is the submit above
    refused(
        request(aw, "james.holloway", "POST", f"/supplier-invoices/{invoice['id']}/approve"),
        "invalid_status",
    )
    assert api(aw.ctx, "sophie.hartley", "GET", f"/supplier-invoices/{invoice['id']}")[
        "status"
    ] == ("draft")
    posted_unchanged(before, counts(aw))


def approved_invoices(world) -> list[dict]:
    page = api(world.ctx, "sophie.hartley", "GET", "/supplier-invoices", company_id=world.company)
    return [
        i for i in (page["items"] if isinstance(page, dict) else page) if i["status"] == "approved"
    ]


def test_an_ap_payment_dated_in_october_cannot_be_submitted_or_released(aw):
    before = counts(aw)
    invoice = next(i for i in approved_invoices(aw) if i["currency_code"] == "GBP")
    body = {
        "company_id": aw.company,
        "payment_date": LAST_DAY,
        "bank_account_code": BANK_GL,
        "payments": [
            {"counterparty_code": invoice["counterparty"]["code"], "invoice_ids": [invoice["id"]]}
        ],
    }
    created = request(aw, "sophie.hartley", "POST", "/payment-batches", body)
    if created.status_code != 201:  # the engine may refuse at once; either way nothing posts
        refused(created, "period_not_open")
    else:
        batch = created.json()
        refused(
            request(aw, "sophie.hartley", "POST", f"/payment-batches/{batch['id']}/submit"),
            "period_not_open",
        )
        refused(
            request(aw, "richard.ashworth", "POST", f"/payment-batches/{batch['id']}/approve"),
            "invalid_status",
        )
        refused(
            request(aw, "harriet.lowe", "POST", f"/payment-batches/{batch['id']}/release"),
            "invalid_status",
        )
    posted_unchanged(before, counts(aw))


# --- AR ---------------------------------------------------------------------------------------


def test_an_ar_invoice_dated_in_october_cannot_be_submitted(aw):
    before = counts(aw)
    api_driver = api_factories.D3Api(aw.env)
    body = api_driver.customer_invoice_body(date=IN_OCTOBER)
    invoice = api(aw.ctx, "emma.whitfield", "POST", "/customer-invoices", body, 201)
    refused(
        request(aw, "emma.whitfield", "POST", f"/customer-invoices/{invoice['id']}/submit"),
        "period_not_open",
    )
    posted_unchanged(before, counts(aw))


def test_an_ar_receipt_dated_in_october_cannot_be_submitted(aw):
    before = counts(aw)
    page = api(aw.ctx, "emma.whitfield", "GET", "/customer-invoices", company_id=aw.company)
    items = page["items"] if isinstance(page, dict) else page
    invoice = next(
        i
        for i in items
        if i["status"] == "approved" and i["currency_code"] == "EUR" and i["outstanding_minor"] > 0
    )
    body = {
        "company_id": aw.company,
        "customer_code": invoice["customer"]["code"],
        "receipt_date": LAST_DAY,
        "amount_minor": 100000,
        "currency_code": "EUR",
        "payer_reference": "TEST PAYER (not a bar receipt)",
        "allocations": [{"invoice_id": invoice["id"], "amount_minor": 100000}],
    }
    receipt = api(aw.ctx, "emma.whitfield", "POST", "/customer-receipts", body, 201)
    refused(
        request(aw, "emma.whitfield", "POST", f"/customer-receipts/{receipt['id']}/submit"),
        "period_not_open",
    )
    refused(
        request(aw, "richard.ashworth", "POST", f"/customer-receipts/{receipt['id']}/approve"),
        "invalid_status",
    )
    posted_unchanged(before, counts(aw))


# --- FX, payroll, expenses, projects ----------------------------------------------------------


def test_an_fx_revaluation_for_october_cannot_be_previewed_or_prepared(aw):
    before = counts(aw)
    body = {"company_id": aw.company, "period_id": aw.p01}
    refused(
        request(aw, "harriet.lowe", "POST", "/fx-revaluations/preview", body), "period_not_open"
    )
    refused(request(aw, "harriet.lowe", "POST", "/fx-revaluations", body), "period_not_open")
    posted_unchanged(before, counts(aw))
    assert counts(aw)[2] == before[2], "no journal header was saved either"


def test_a_payroll_run_with_a_gl_date_in_october_cannot_be_created(aw):
    before = counts(aw)
    runs_before = api(aw.ctx, PAYROLL_PREPARER, "GET", "/payroll-runs", company_id=aw.company)
    body = bar_journeys.g_run_body(aw.ctx, run_number="D9-PR-OCT", gl_date=LAST_DAY)
    refused(request(aw, PAYROLL_PREPARER, "POST", "/payroll-runs", body), "period_not_open")
    runs_after = api(aw.ctx, PAYROLL_PREPARER, "GET", "/payroll-runs", company_id=aw.company)
    assert runs_after["total"] == runs_before["total"], "nothing saved"
    assert counts(aw) == before


def test_an_expense_claim_cannot_be_finance_approved_into_october(aw):
    before = counts(aw)
    claim_body = {
        "company_id": aw.company,
        "purpose": "Site visit (test claim, not a bar journal)",
        "claim_date": NOVEMBER,
        "lines": [
            {
                "expense_date": NOVEMBER,
                "category_code": "TRAVEL",
                "description": "Train",
                "project_code": "MRD",
                "amount_minor": 1200,
            }
        ],
    }
    claim = api(aw.ctx, "callum.reid", "POST", "/expense-claims", claim_body, 201)
    api(aw.ctx, "callum.reid", "POST", f"/expense-claims/{claim['id']}/submit")
    api(aw.ctx, "michael.brennan", "POST", f"/expense-claims/{claim['id']}/manager-approve")
    response = request(
        aw,
        "james.holloway",
        "POST",
        f"/expense-claims/{claim['id']}/finance-approve",
        {"gl_date": IN_OCTOBER},
    )
    refused(response, "period_not_open")
    status = api(aw.ctx, "james.holloway", "GET", f"/expense-claims/{claim['id']}")["status"]
    assert status == "manager_approved", "nothing saved"
    assert counts(aw) == before


def test_a_retention_release_invoice_dated_in_october_cannot_be_posted(aw):
    """The Day 6 retention release posts its release invoice (Dr 1100 / Cr 1110) through the AR
    engine's internal poster; H has no October-dated release (practical completion is in
    November), so the poster itself is called with an October date."""
    before = counts(aw)
    project = aw.db.scalars(
        select(Project).where(
            Project.company_id == aw.company, Project.code == C["inputs"]["project"]["code"]
        )
    ).one()
    customer = aw.db.scalars(
        select(Customer).where(
            Customer.company_id == aw.company, Customer.code == C["inputs"]["customer"]["code"]
        )
    ).one()
    headers = aw.db.scalar(select(func.count()).select_from(JournalHeader))
    with pytest.raises(DocumentError) as error:
        create_and_post_retention_release_invoice(
            aw.db,
            company_id=aw.company,
            customer_id=customer.id,
            project_id=project.id,
            invoice_number="INV-UK-9101",
            invoice_date=date.fromisoformat(IN_OCTOBER),
            amount_minor=1000,
            prepared_by_user_id=aw.user("emma.whitfield"),
            approved_by_user_id=aw.user("james.holloway"),
            description="Test release (not a bar journal)",
        )
    assert error.value.code == "period_not_open" and error.value.http_status == 409
    aw.db.rollback()
    assert aw.db.scalar(select(func.count()).select_from(JournalHeader)) == headers
    assert counts(aw) == before


def test_a_wip_valuation_posts_no_journal_so_a_closed_period_does_not_change_that(aw):
    """Day 6's WIP valuation is a record, not a journal (H-J4 is a manual journal): preparing
    one for the closed period is allowed and nothing reaches the ledger."""
    before = counts(aw)
    projects = api(aw.ctx, "hannah.doyle", "GET", "/projects", company_id=aw.company)
    projects = projects["items"] if isinstance(projects, dict) else projects
    project = next(p for p in projects if p["code"] == "LCT")
    response = request(
        aw, "hannah.doyle", "POST", f"/projects/{project['id']}/wip", {"period_id": aw.p01}
    )
    assert response.status_code == 201, response.text
    assert counts(aw) == before
    aw.refresh()
    assert aw.db.scalars(
        select(WorkInProgress).where(WorkInProgress.id == response.json()["id"])
    ).one()


# --- the DB trigger ---------------------------------------------------------------------------


def stray_entry(world: World, line: JournalLine, period_id: int, gl_date: date) -> LedgerEntry:
    return LedgerEntry(
        company_id=world.company,
        journal_id=line.journal_id,
        journal_line_id=line.id,
        account_id=line.account_id,
        period_id=period_id,
        gl_date=gl_date,
        debit_minor=1000,
        credit_minor=0,
        currency_code="GBP",
        transaction_currency_code="GBP",
        transaction_amount_minor=1000,
        posted_at=utc_now(),
    )


def test_a_raw_ledger_insert_into_closed_october_is_refused_by_the_trigger(aw):
    """An APPROVED journal (so Day 2's own trigger lets an entry in) whose entry is placed in
    October: only the Day 9 period trigger can stop it. The same entry in November is accepted."""
    draft = api(
        aw.ctx, "james.holloway", "POST", "/journals", manual_body(aw, NOVEMBER, "D9-RAW"), 201
    )
    api(aw.ctx, "james.holloway", "POST", f"/journals/{draft['id']}/submit")
    approved = api(aw.ctx, "richard.ashworth", "POST", f"/journals/{draft['id']}/approve")
    assert approved["status"] == "approved"
    aw.refresh()
    line = aw.db.scalars(
        select(JournalLine).where(JournalLine.journal_id == draft["id"]).order_by(JournalLine.id)
    ).first()
    before = counts(aw)
    aw.db.add(stray_entry(aw, line, aw.p01, date.fromisoformat(IN_OCTOBER)))
    with pytest.raises(DBAPIError) as error:
        aw.db.flush()
    aw.db.rollback()
    assert "period is not open" in str(error.value)
    assert counts(aw) == before
    november = aw.db.execute(
        text(
            "SELECT id FROM financial_periods WHERE company_id = :c "
            "AND start_date <= :d AND end_date >= :d"
        ),
        {"c": aw.company, "d": NOVEMBER},
    ).scalar()
    savepoint = aw.db.begin_nested()
    aw.db.add(stray_entry(aw, line, november, date.fromisoformat(NOVEMBER)))
    aw.db.flush()  # accepted: the trigger refuses October only
    savepoint.rollback()
    aw.db.rollback()
    assert counts(aw) == before


# --- engine-level refusals of the close itself ------------------------------------------------


def test_a_second_close_is_refused_and_stores_nothing(aw):
    from app.models import PeriodCloseAttempt

    attempts = aw.count(PeriodCloseAttempt)
    with pytest.raises(DocumentError) as error:
        period_close.attempt_close(aw.db, aw.user(close_world.CLOSER), aw.company, aw.p01)
    assert error.value.code == "period_already_closed" and error.value.http_status == 409
    aw.db.rollback()
    assert aw.count(PeriodCloseAttempt) == attempts


# --- routes whose subject cannot exist after the real close: October flipped to closed --------


@pytest.fixture
def flipped(close_before_template, tmp_path):
    """close_before world with October set to `closed` directly in the database (precedent: the
    Day 4 and Day 5 period tests); E-J1 is still proposed and BT-1004 still open."""
    world = World(close_before_template, tmp_path)
    world.env.set_period_status("MCUK", OCTOBER_NAME, "closed")
    yield world
    world.close()


def test_e_j1_cannot_be_approved_once_october_is_closed(flipped):
    before = counts(flipped)
    revaluation = close_world.e_j1_revaluation(flipped.ctx)
    response = request(
        flipped, close_world.E_J1_APPROVER, "POST", f"/fx-revaluations/{revaluation['id']}/approve"
    )
    refused(response, "period_not_open")
    assert counts(flipped) == before
    detail = api(
        flipped.ctx, close_world.E_J1_APPROVER, "GET", f"/fx-revaluations/{revaluation['id']}"
    )
    assert detail["status"] == "proposed"


def test_a_suspense_clearance_cannot_be_prepared_into_a_closed_october(flipped):
    before = counts(flipped)
    spec = h_world.H_JOURNALS["H-J5"]
    target = next(line for line in spec["lines"] if line["side"] == "Cr")
    items = api(
        flipped.ctx, close_world.H_J5_PREPARER, "GET", "/suspense-items", company_id=flipped.company
    )
    item = next(i for i in items["items"] if i["status"] == "open")
    body = {
        "account_code": target["account"],
        "gl_date": spec["gl_date"],
        "reason": spec["description"],
    }
    response = request(
        flipped, close_world.H_J5_PREPARER, "POST", f"/suspense-items/{item['id']}/clearance", body
    )
    refused(response, "period_not_open")
    still = api(flipped.ctx, close_world.H_J5_PREPARER, "GET", f"/suspense-items/{item['id']}")
    assert still["status"] == "open"
    assert counts(flipped) == before


def test_a_bank_adjustment_cannot_be_prepared_into_a_closed_period(d4_recon_template, tmp_path):
    env = api_factories.open_env(d4_recon_template, tmp_path)
    try:
        ctx = api_factories.d4_context(env)
        rec = api_factories._first_reconciliation(ctx)
        rec = bar_journeys.confirm_bar_proposals(ctx, rec)
        env.set_period_status("MCUK", OCTOBER_NAME, "closed")
        with env.session() as db:
            before = db.scalar(select(func.count()).select_from(LedgerEntry))
        for kind in ("bank_charges", "suspense"):
            response = call(
                ctx,
                "harriet.lowe",
                "POST",
                f"/reconciliations/{rec['id']}/adjustments",
                {"kind": kind},
            )
            refused(response, "period_not_open")
        with env.session() as db:
            assert db.scalar(select(func.count()).select_from(LedgerEntry)) == before
    finally:
        api_factories.close_env(env)


# --- approve / release AFTER the close (documents prepared while October was open) ------------


@pytest.fixture
def staged(close_before_template, tmp_path):
    """A close-world copy in which E-J1 and H-J5 are done (so the close would pass) and an AP
    payment batch (submitted and approved) and an AR receipt (submitted), both dated in October,
    wait for their next step while October is still open."""
    world = World(close_before_template, tmp_path)
    close_world.approve_e_j1(world.ctx)
    close_world.post_h_j5(world.ctx)
    invoice = next(
        i for i in approved_invoices(world) if i["currency_code"] == "GBP" and i["open_minor"] > 0
    )
    batch = api(
        world.ctx,
        "sophie.hartley",
        "POST",
        "/payment-batches",
        {
            "company_id": world.company,
            "payment_date": LAST_DAY,
            "bank_account_code": BANK_GL,
            "payments": [
                {
                    "counterparty_code": invoice["counterparty"]["code"],
                    "invoice_ids": [invoice["id"]],
                }
            ],
        },
        201,
    )
    api(world.ctx, "sophie.hartley", "POST", f"/payment-batches/{batch['id']}/submit")
    batch = api(world.ctx, "richard.ashworth", "POST", f"/payment-batches/{batch['id']}/approve")
    page = api(world.ctx, "emma.whitfield", "GET", "/customer-invoices", company_id=world.company)
    items = page["items"] if isinstance(page, dict) else page
    customer_invoice = next(
        i
        for i in items
        if i["status"] == "approved" and i["currency_code"] == "EUR" and i["outstanding_minor"] > 0
    )
    receipt = api(
        world.ctx,
        "emma.whitfield",
        "POST",
        "/customer-receipts",
        {
            "company_id": world.company,
            "customer_code": customer_invoice["customer"]["code"],
            "receipt_date": LAST_DAY,
            "amount_minor": 100000,
            "currency_code": "EUR",
            "payer_reference": "TEST PAYER (not a bar receipt)",
            "allocations": [{"invoice_id": customer_invoice["id"], "amount_minor": 100000}],
        },
        201,
    )
    api(world.ctx, "emma.whitfield", "POST", f"/customer-receipts/{receipt['id']}/submit")
    world.staged = {"batch": batch["id"], "receipt": receipt["id"]}
    yield world
    world.close()


def test_an_approved_ap_batch_cannot_be_released_after_the_close(staged):
    batch = staged.staged["batch"]
    assert api(staged.ctx, "harriet.lowe", "GET", f"/payment-batches/{batch}")["status"] == (
        "approved"
    )
    attempt = close_world.attempt_close(staged.ctx, staged.db)
    assert attempt.result == H["expected"]["close_attempts"]["attempt_2"]["result"]
    october_period_is_closed(staged)
    before = counts(staged)
    refused(
        request(staged, "harriet.lowe", "POST", f"/payment-batches/{batch}/release"),
        "period_not_open",
    )
    posted_unchanged(before, counts(staged))
    assert (
        api(staged.ctx, "harriet.lowe", "GET", f"/payment-batches/{batch}")["status"] == "approved"
    )


def test_a_submitted_ar_receipt_cannot_be_approved_after_the_close(staged):
    receipt = staged.staged["receipt"]
    assert api(staged.ctx, "emma.whitfield", "GET", f"/customer-receipts/{receipt}")["status"] == (
        "pending_approval"
    )
    close_world.attempt_close(staged.ctx, staged.db)
    october_period_is_closed(staged)
    before = counts(staged)
    refused(
        request(staged, "richard.ashworth", "POST", f"/customer-receipts/{receipt}/approve"),
        "period_not_open",
    )
    posted_unchanged(before, counts(staged))
    assert api(staged.ctx, "emma.whitfield", "GET", f"/customer-receipts/{receipt}")["status"] == (
        "pending_approval"
    )
