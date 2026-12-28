"""General ledger API: permissions per company, segregation of duties, periods, reversals, reads."""

import json
from datetime import date

import api_factories
import pytest
from sqlalchemy import select

from app.models import AuditLog, ChartOfAccount, JournalHeader, LedgerEntry

API = "/api/v1"
AMOUNT = 10_000_000

gl_template = api_factories.gl_template
gl_env = api_factories.gl_env


def body(env, *, company="MCUK", gl_date="2026-11-10", lines=None, **extra):
    project = {"MCUK": "BTH", "MIEG": "FLC"}[company]
    return {
        "company_id": env.company_ids[company],
        "journal_type": "accrual",
        "gl_date": gl_date,
        "description": "Test journal",
        "lines": [
            {"account_code": "5100", "side": "Dr", "amount_minor": AMOUNT, "project_code": project},
            {"account_code": "2160", "side": "Cr", "amount_minor": AMOUNT},
        ]
        if lines is None
        else lines,
        **extra,
    }


def create(env, client, **kwargs) -> dict:
    response = client.post(f"{API}/journals", json=body(env, **kwargs))
    assert response.status_code == 201, response.text
    return response.json()


def move(client, journal_id: int, action: str, expect: int = 200, **payload) -> dict:
    response = client.post(f"{API}/journals/{journal_id}/{action}", json=payload or None)
    assert response.status_code == expect, response.text
    return response.json()


def posted(env, preparer, approver, **kwargs) -> dict:
    """Create, submit, approve and post a journal; returns the posted Journal."""
    journal = create(env, preparer, **kwargs)
    move(preparer, journal["id"], "submit")
    move(approver, journal["id"], "approve")
    return move(approver, journal["id"], "post")


def code_of(response) -> str:
    return response.json()["detail"]["code"]


# --- segregation of duties ----------------------------------------------------------------


def test_preparer_cannot_approve_their_own_journal(gl_env):
    fc = gl_env.client("richard.ashworth")  # FC holds prepare AND approve
    journal = create(gl_env, fc)
    submitted = move(fc, journal["id"], "submit")
    assert not {"approve", "reject"} & set(submitted["allowed_actions"])
    for action, payload in (("approve", {}), ("reject", {"reason": "not mine to reject"})):
        response = fc.post(f"{API}/journals/{journal['id']}/{action}", json=payload or None)
        assert response.status_code == 403
        assert code_of(response) == "segregation_of_duties"
    assert fc.get(f"{API}/journals/{journal['id']}").json()["status"] == "pending_approval"
    other = gl_env.client("second.fc")
    view = other.get(f"{API}/journals/{journal['id']}").json()
    assert {"approve", "reject"} <= set(view["allowed_actions"])
    assert "edit" not in view["allowed_actions"] and "submit" not in view["allowed_actions"]
    assert (
        move(other, journal["id"], "approve")["approved_by"]["id"] == gl_env.user_ids["second.fc"]
    )


def test_preparer_without_approve_permission_is_forbidden(gl_env):
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah)
    assert set(journal["allowed_actions"]) == {"edit", "submit"}
    move(hannah, journal["id"], "submit")
    response = hannah.post(f"{API}/journals/{journal['id']}/approve")
    assert response.status_code == 403 and code_of(response) == "forbidden"


def test_only_the_preparer_can_edit_or_submit_a_draft(gl_env):
    hannah, james = gl_env.client("hannah.doyle"), gl_env.client("james.holloway")
    journal = create(gl_env, hannah)
    assert "edit" not in james.get(f"{API}/journals/{journal['id']}").json()["allowed_actions"]
    put = james.put(f"{API}/journals/{journal['id']}", json=body(gl_env))
    assert put.status_code == 403 and code_of(put) == "forbidden"
    submit = james.post(f"{API}/journals/{journal['id']}/submit")
    assert submit.status_code == 403 and code_of(submit) == "forbidden"
    assert hannah.get(f"{API}/journals/{journal['id']}").json()["status"] == "draft"


def test_post_may_be_done_by_any_holder_of_the_permission(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    approved = move(richard, journal["id"], "approve")
    assert approved["allowed_actions"] == ["post"]  # richard holds post
    response = hannah.post(f"{API}/journals/{journal['id']}/post")
    assert response.status_code == 403  # a Project Accountant holds no post permission
    assert move(richard, journal["id"], "post")["status"] == "posted"


def test_approver_rejection_records_reason_and_who(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    short = richard.post(f"{API}/journals/{journal['id']}/reject", json={"reason": "no"})
    assert short.status_code == 422
    rejected = move(richard, journal["id"], "reject", reason="Wrong project for this accrual")
    assert rejected["status"] == "rejected"
    assert rejected["rejection_source"] == "approver"
    assert rejected["rejected_by"]["id"] == gl_env.user_ids["richard.ashworth"]
    assert rejected["rejection_reasons"][0]["message"] == "Wrong project for this accrual"
    assert rejected["allowed_actions"] == []
    again = richard.post(f"{API}/journals/{journal['id']}/approve")
    assert again.status_code == 409 and code_of(again) == "invalid_status"


def test_approval_revalidates_and_records_a_rejection(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    with gl_env.session() as db:
        db.scalars(
            select(ChartOfAccount).where(ChartOfAccount.code == "2160")
        ).one().is_active = False
        db.commit()
    response = richard.post(f"{API}/journals/{journal['id']}/approve")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert any(r["code"] == "account_inactive" for r in detail["reasons"])
    assert detail["journal"]["status"] == "rejected"
    assert richard.get(f"{API}/journals/{journal['id']}").json()["status"] == "rejected"


# --- per-company permissions --------------------------------------------------------------


def test_fc_of_another_company_cannot_see_or_approve_an_mcuk_journal(gl_env):
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    mieg_fc = gl_env.client("mieg.fc")
    mcuk = gl_env.company_ids["MCUK"]
    for method, url in (
        ("get", f"/journals/{journal['id']}"),
        ("post", f"/journals/{journal['id']}/approve"),
        ("post", f"/journals/{journal['id']}/post"),
        ("get", f"/journals?company_id={mcuk}"),
        ("get", f"/trial-balance?company_id={mcuk}"),
        ("get", f"/ledger?company_id={mcuk}&account_code=5100"),
        ("get", f"/projects?company_id={mcuk}"),
    ):
        response = getattr(mieg_fc, method)(API + url)
        assert response.status_code == 404, url
        assert code_of(response) == "not_found"
    create_there = mieg_fc.post(f"{API}/journals", json=body(gl_env))
    assert create_there.status_code == 404
    assert hannah.get(f"{API}/journals/{journal['id']}").json()["status"] == "pending_approval"


def test_permission_is_judged_in_the_target_company_not_as_a_union(gl_env):
    # split.user is FC (approve) in MIEG but only a Project Accountant in MCUK.
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    split = gl_env.client("split.user")
    response = split.post(f"{API}/journals/{journal['id']}/approve")
    assert response.status_code == 403 and code_of(response) == "forbidden"
    view = split.get(f"{API}/journals/{journal['id']}").json()
    assert "approve" not in view["allowed_actions"]
    # the same user can approve in MIEG
    mieg_pa = gl_env.client("mieg.pa")
    mieg_journal = create(gl_env, mieg_pa, company="MIEG")
    move(mieg_pa, mieg_journal["id"], "submit")
    assert move(split, mieg_journal["id"], "approve")["status"] == "approved"


def test_group_fd_acts_in_every_company(gl_env):
    group_fd = gl_env.client("group.fd")
    for company, preparer_name in (("MCUK", "hannah.doyle"), ("MIEG", "mieg.pa")):
        preparer = gl_env.client(preparer_name)
        journal = create(gl_env, preparer, company=company)
        move(preparer, journal["id"], "submit")
        assert set(group_fd.get(f"{API}/journals/{journal['id']}").json()["allowed_actions"]) == {
            "approve",
            "reject",
        }
        assert move(group_fd, journal["id"], "approve")["status"] == "approved"
        assert move(group_fd, journal["id"], "post")["status"] == "posted"
    assert len(group_fd.get(f"{API}/journals?company_id={gl_env.company_ids['MIEG']}").json()) == 1


def test_auditor_reads_everything_and_writes_nothing(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    done = posted(gl_env, hannah, richard)
    draft = create(gl_env, hannah)
    pending = create(gl_env, hannah)
    move(hannah, pending["id"], "submit")
    auditor = gl_env.client("the.auditor")
    mcuk = gl_env.company_ids["MCUK"]
    for url in (
        "/accounts",
        f"/projects?company_id={mcuk}",
        f"/journals?company_id={mcuk}",
        f"/journals/{done['id']}",
        f"/trial-balance?company_id={mcuk}",
        f"/ledger?company_id={mcuk}&account_code=5100",
    ):
        assert auditor.get(API + url).status_code == 200, url
    assert auditor.get(f"{API}/journals/{done['id']}").json()["allowed_actions"] == []
    assert auditor.get(f"{API}/journals/{pending['id']}").json()["allowed_actions"] == []
    writes = [
        ("post", "/journals", body(gl_env)),
        ("put", f"/journals/{draft['id']}", body(gl_env)),
        ("post", f"/journals/{draft['id']}/submit", None),
        ("post", f"/journals/{pending['id']}/approve", None),
        ("post", f"/journals/{pending['id']}/reject", {"reason": "because I said so"}),
        ("post", f"/journals/{done['id']}/post", None),
        ("post", f"/journals/{done['id']}/reverse", {"gl_date": "2026-11-12", "reason": "audit"}),
    ]
    for method, url, payload in writes:
        response = getattr(auditor, method)(API + url, json=payload)
        assert response.status_code == 403, (method, url)
        assert code_of(response) == "forbidden"


@pytest.mark.parametrize("username", ["an.employee", "sys.admin"])
def test_employee_and_sys_admin_have_no_gl_access(gl_env, username):
    client = gl_env.client(username)
    mcuk = gl_env.company_ids["MCUK"]
    for url in (
        "/accounts",
        f"/projects?company_id={mcuk}",
        f"/journals?company_id={mcuk}",
        "/journals/1",
        f"/trial-balance?company_id={mcuk}",
        f"/ledger?company_id={mcuk}&account_code=5100",
    ):
        response = client.get(API + url)
        assert response.status_code == 403, url
    assert client.post(f"{API}/journals", json=body(gl_env)).status_code == 403


def test_unauthenticated_requests_are_401(gl_env):
    anonymous = gl_env.client()
    mcuk = gl_env.company_ids["MCUK"]
    for method, url in (
        ("get", "/accounts"),
        ("get", f"/projects?company_id={mcuk}"),
        ("get", f"/journals?company_id={mcuk}"),
        ("get", "/journals/1"),
        ("post", "/journals"),
        ("put", "/journals/1"),
        ("post", "/journals/1/submit"),
        ("post", "/journals/1/approve"),
        ("post", "/journals/1/reject"),
        ("post", "/journals/1/post"),
        ("post", "/journals/1/reverse"),
        ("get", f"/ledger?company_id={mcuk}&account_code=5100"),
        ("get", f"/trial-balance?company_id={mcuk}"),
    ):
        response = getattr(anonymous, method)(API + url)
        assert response.status_code == 401, (method, url)
        assert code_of(response) == "not_authenticated"


def test_unknown_journal_is_404(gl_env):
    assert gl_env.client("richard.ashworth").get(f"{API}/journals/987654").status_code == 404


# --- period rules -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gl_date", "reason_code"),
    [("2026-09-15", "period_closed"), ("2026-12-05", "period_future")],
)
def test_closed_and_future_periods_reject_at_submit(gl_env, gl_date, reason_code):
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah, gl_date=gl_date)
    response = hannah.post(f"{API}/journals/{journal['id']}/submit")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert [r["code"] for r in detail["reasons"]] == [reason_code]
    assert detail["journal"]["status"] == "rejected"
    assert detail["imbalance_minor"] == 0


def test_period_closed_between_submit_and_approve_rejects(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    gl_env.set_period_status("MCUK", "Nov 2026", "closed")
    response = richard.post(f"{API}/journals/{journal['id']}/approve")
    assert response.status_code == 422
    assert [r["code"] for r in response.json()["detail"]["reasons"]] == ["period_closed"]
    assert richard.get(f"{API}/journals/{journal['id']}").json()["status"] == "rejected"


def test_period_closed_between_approve_and_post_is_409_and_stays_approved(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    journal = create(gl_env, hannah)
    move(hannah, journal["id"], "submit")
    move(richard, journal["id"], "approve")
    gl_env.set_period_status("MCUK", "Nov 2026", "closed")
    response = richard.post(f"{API}/journals/{journal['id']}/post")
    assert response.status_code == 409
    assert code_of(response) == "period_not_open"
    assert richard.get(f"{API}/journals/{journal['id']}").json()["status"] == "approved"
    with gl_env.session() as db:
        assert db.scalars(select(LedgerEntry)).first() is None
    gl_env.set_period_status("MCUK", "Nov 2026", "open")
    assert move(richard, journal["id"], "post")["status"] == "posted"


# --- reversals ----------------------------------------------------------------------------


def test_reversal_flow(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    original = posted(gl_env, hannah, richard)
    assert "reverse" in original["allowed_actions"]
    response = hannah.post(
        f"{API}/journals/{original['id']}/reverse",
        json={"gl_date": "2026-11-12", "reason": "Accrual no longer required"},
    )
    assert response.status_code == 201, response.text
    reversal = response.json()
    assert reversal["status"] == "pending_approval"
    assert reversal["journal_type"] == "reversal"
    assert reversal["journal_number"] == "MJ-UK-2026-11-0002"
    assert reversal["reverses"] == {
        "id": original["id"],
        "journal_number": original["journal_number"],
    }
    assert reversal["reversal_reason"] == "Accrual no longer required"
    assert [(line["account"]["code"], line["side"]) for line in reversal["lines"]] == [
        ("5100", "Cr"),
        ("2160", "Dr"),
    ]
    assert reversal["lines"][0]["project"]["code"] == "BTH"
    assert "reverse" not in reversal["allowed_actions"]
    seen = hannah.get(f"{API}/journals/{original['id']}").json()
    assert seen["status"] == "posted"
    assert seen["reversed_by"] == {
        "id": reversal["id"],
        "journal_number": reversal["journal_number"],
        "status": "pending_approval",
    }
    assert "reverse" not in seen["allowed_actions"]

    again = hannah.post(
        f"{API}/journals/{original['id']}/reverse",
        json={"gl_date": "2026-11-13", "reason": "twice"},
    )
    assert again.status_code == 409 and code_of(again) == "already_reversed"

    assert move(richard, reversal["id"], "approve")["status"] == "approved"
    done = move(richard, reversal["id"], "post")
    assert done["status"] == "posted"
    nested = richard.post(
        f"{API}/journals/{reversal['id']}/reverse", json={"gl_date": "2026-11-14", "reason": "nope"}
    )
    assert nested.status_code == 409 and code_of(nested) == "cannot_reverse_reversal"
    assert "reverse" not in done["allowed_actions"]

    mcuk = gl_env.company_ids["MCUK"]
    zero = richard.get(f"{API}/trial-balance?company_id={mcuk}&as_at=2026-11-12").json()
    assert zero["rows"] == [] and zero["is_balanced"] is True
    with_zero = richard.get(
        f"{API}/trial-balance?company_id={mcuk}&as_at=2026-11-12&include_zero=true"
    ).json()
    assert len(with_zero["rows"]) == len(richard.get(f"{API}/accounts").json())
    assert all(r["debit_minor"] == r["credit_minor"] == 0 for r in with_zero["rows"])
    before = richard.get(f"{API}/trial-balance?company_id={mcuk}&as_at=2026-11-11").json()
    assert before["total_debit_minor"] == AMOUNT


def test_reversal_in_a_closed_period_saves_nothing(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    original = posted(gl_env, hannah, richard)
    mcuk = gl_env.company_ids["MCUK"]
    response = hannah.post(
        f"{API}/journals/{original['id']}/reverse",
        json={"gl_date": "2026-09-30", "reason": "Back-dated reversal"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "journal_rejected"
    assert [r["code"] for r in detail["reasons"]] == ["period_closed"]
    assert detail["journal"] is None
    assert len(hannah.get(f"{API}/journals?company_id={mcuk}").json()) == 1
    assert hannah.get(f"{API}/journals/{original['id']}").json()["reversed_by"] is None


def test_unposted_journal_cannot_be_reversed_and_reason_is_required(gl_env):
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah)
    response = hannah.post(
        f"{API}/journals/{journal['id']}/reverse", json={"gl_date": "2026-11-12", "reason": "early"}
    )
    assert response.status_code == 409 and code_of(response) == "invalid_status"
    missing = hannah.post(f"{API}/journals/{journal['id']}/reverse", json={"gl_date": "2026-11-12"})
    assert missing.status_code == 422


# --- drafts, structural errors, audit -----------------------------------------------------


def test_draft_can_be_replaced_until_submitted(gl_env):
    hannah = gl_env.client("hannah.doyle")
    journal = create(gl_env, hannah)
    changed = body(gl_env, gl_date="2026-11-11", reference="REF-1")
    changed["description"] = "Edited"
    changed["lines"][0]["amount_minor"] = 12_345
    changed["lines"][1]["amount_minor"] = 12_345
    response = hannah.put(f"{API}/journals/{journal['id']}", json=changed)
    assert response.status_code == 200, response.text
    edited = response.json()
    assert (edited["description"], edited["gl_date"], edited["reference"]) == (
        "Edited",
        "2026-11-11",
        "REF-1",
    )
    assert edited["total_debit_minor"] == edited["total_credit_minor"] == 12_345
    assert len(edited["lines"]) == 2
    move(hannah, journal["id"], "submit")
    late = hannah.put(f"{API}/journals/{journal['id']}", json=changed)
    assert late.status_code == 409 and code_of(late) == "invalid_status"


def test_structural_errors_are_422_and_save_nothing(gl_env):
    hannah = gl_env.client("hannah.doyle")
    mcuk = gl_env.company_ids["MCUK"]
    base_lines = body(gl_env)["lines"]

    def with_line(**changes):
        lines = [dict(base_lines[0]), dict(base_lines[1])]
        lines[0].update(changes)
        return lines

    cases = {
        "unknown_account": with_line(account_code="9999"),
        "foreign_currency_not_supported": with_line(currency_code="USD"),
        "dimension_wrong_company": with_line(project_code="FLC"),
        "dimension_wrong_company ": with_line(cost_centre_code="CC-MIEG"),
        "unknown_project": with_line(project_code="NOPE"),
    }
    for expected, lines in cases.items():
        response = hannah.post(f"{API}/journals", json=body(gl_env, lines=lines))
        assert response.status_code == 422, expected
        assert code_of(response) == expected.strip()
    # schema-level refusals: floats, bool, zero, bad side, empty, over-long, reversal type
    for lines in (
        with_line(amount_minor=100.5),
        with_line(amount_minor=True),
        with_line(amount_minor=0),
        with_line(amount_minor=10**13 + 1),
        with_line(side="Debit"),
        with_line(account_code="51"),
        [],
    ):
        response = hannah.post(f"{API}/journals", json=body(gl_env, lines=lines))
        assert response.status_code == 422, lines
    for changes in ({"journal_type": "reversal"}, {"description": ""}, {"description": "x" * 501}):
        payload = {**body(gl_env), **changes}
        assert hannah.post(f"{API}/journals", json=payload).status_code == 422, changes
    no_period = hannah.post(f"{API}/journals", json=body(gl_env, gl_date="2031-01-01"))
    assert no_period.status_code == 422 and code_of(no_period) == "period_not_found"
    assert hannah.get(f"{API}/journals?company_id={mcuk}").json() == []
    with gl_env.session() as db:
        assert db.scalars(select(JournalHeader)).first() is None


def test_counterparty_is_required_on_control_accounts(gl_env):
    hannah = gl_env.client("hannah.doyle")
    lines = [
        {"account_code": "2100", "side": "Cr", "amount_minor": 500},
        {"account_code": "5100", "side": "Dr", "amount_minor": 500},
    ]
    journal = create(gl_env, hannah, lines=lines)
    response = hannah.post(f"{API}/journals/{journal['id']}/submit")
    assert response.status_code == 422
    assert [r["code"] for r in response.json()["detail"]["reasons"]] == ["counterparty_required"]


def test_every_workflow_step_writes_an_audit_row(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    updated = create(gl_env, hannah)
    hannah.put(f"{API}/journals/{updated['id']}", json=body(gl_env))
    original = posted(gl_env, hannah, richard)
    reversal = hannah.post(
        f"{API}/journals/{original['id']}/reverse",
        json={"gl_date": "2026-11-12", "reason": "Audit trail check"},
    ).json()
    unbalanced = [
        {"account_code": "5100", "side": "Dr", "amount_minor": 10},
        {"account_code": "2160", "side": "Cr", "amount_minor": 9},
    ]
    bad = create(gl_env, hannah, lines=unbalanced)
    assert hannah.post(f"{API}/journals/{bad['id']}/submit").status_code == 422
    refused = create(gl_env, hannah)
    move(hannah, refused["id"], "submit")
    move(richard, refused["id"], "reject", reason="Not supported by a GRN")
    with gl_env.session() as db:
        rows = db.scalars(select(AuditLog).where(AuditLog.entity_type == "journal")).all()
    actions = {(row.action, row.entity_id) for row in rows}
    expected = {
        ("journal.created", str(original["id"])),
        ("journal.updated", str(updated["id"])),
        ("journal.submitted", str(original["id"])),
        ("journal.approved", str(original["id"])),
        ("journal.posted", str(original["id"])),
        ("journal.reversal_created", str(reversal["id"])),
        ("journal.rejected", str(bad["id"])),
        ("journal.rejected", str(refused["id"])),
    }
    assert expected <= actions
    by_actor = {(row.action, row.entity_id): row.actor_user_id for row in rows}
    assert (
        by_actor[("journal.approved", str(original["id"]))] == gl_env.user_ids["richard.ashworth"]
    )
    assert by_actor[("journal.created", str(original["id"]))] == gl_env.user_ids["hannah.doyle"]
    detail = json.loads(
        next(
            r.detail_json
            for r in rows
            if r.action == "journal.posted" and r.entity_id == str(original["id"])
        )
    )
    assert detail["journal_number"] == original["journal_number"]
    assert detail["total_debit_minor"] == AMOUNT


# --- reads: accounts, projects, lists, ledger, trial balance ------------------------------


def test_accounts_and_projects(gl_env):
    richard = gl_env.client("richard.ashworth")
    accounts = richard.get(f"{API}/accounts").json()
    assert [a["code"] for a in accounts] == sorted(a["code"] for a in accounts)
    assert {
        "id",
        "code",
        "name",
        "account_type",
        "normal_side",
        "is_contra",
        "control_type",
        "description",
        "is_active",
    } == set(accounts[0])
    with gl_env.session() as db:
        db.scalars(
            select(ChartOfAccount).where(ChartOfAccount.code == "5100")
        ).one().is_active = False
        db.commit()
    active = richard.get(f"{API}/accounts").json()
    everything = richard.get(f"{API}/accounts?include_inactive=true").json()
    assert len(everything) == len(active) + 1
    assert "5100" not in {a["code"] for a in active}
    assert richard.get(f"{API}/accounts?include_inactive=maybe").status_code == 422

    mcuk = gl_env.company_ids["MCUK"]
    projects = richard.get(f"{API}/projects?company_id={mcuk}").json()
    assert [p["code"] for p in projects] == ["BTH", "CBE", "LCT", "MRD", "TIU"]
    assert all(p["company_id"] == mcuk for p in projects)
    assert set(projects[0]) == {
        "id",
        "code",
        "name",
        "company_id",
        "location",
        "project_type",
        "currency_code",
        "status",
        # Day 6 (AC1), added by a Day 6 piece: the project record fields
        "start_on",
        "planned_completion_on",
        "client",
        "project_manager",
        "description",
    }
    assert (
        gl_env.client("group.fd")
        .get(f"{API}/projects?company_id={gl_env.company_ids['MPME']}")
        .status_code
        == 200
    )


def test_journal_list_filters_order_and_display_number(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    mcuk = gl_env.company_ids["MCUK"]
    first = posted(gl_env, hannah, richard, gl_date="2026-11-05")
    draft = create(gl_env, hannah, gl_date="2026-11-10")
    october = create(gl_env, hannah, gl_date="2026-10-20")
    older = create(gl_env, hannah, gl_date="2026-11-05")
    rows = richard.get(f"{API}/journals?company_id={mcuk}").json()
    assert [r["id"] for r in rows] == [draft["id"], older["id"], first["id"], october["id"]]
    assert rows[0]["display_number"] == f"Draft D-{draft['id']}"
    assert rows[0]["journal_number"] is None
    assert rows[2]["display_number"] == first["journal_number"]
    assert "lines" not in rows[0] and "allowed_actions" not in rows[0]
    drafts = richard.get(f"{API}/journals?company_id={mcuk}&status=draft").json()
    assert {r["id"] for r in drafts} == {draft["id"], october["id"], older["id"]}
    assert [
        r["id"] for r in richard.get(f"{API}/journals?company_id={mcuk}&status=posted").json()
    ] == [first["id"]]
    assert len(richard.get(f"{API}/journals?company_id={mcuk}&fiscal_year=2026").json()) == 4
    assert richard.get(f"{API}/journals?company_id={mcuk}&fiscal_year=2025").json() == []
    mieg = gl_env.company_ids["MIEG"]
    assert gl_env.client("group.fd").get(f"{API}/journals?company_id={mieg}").json() == []


def test_ledger_opening_running_and_closing_balances(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    mcuk = gl_env.company_ids["MCUK"]

    def lines(amount):
        return [
            {"account_code": "5100", "side": "Dr", "amount_minor": amount, "project_code": "BTH"},
            {"account_code": "2160", "side": "Cr", "amount_minor": amount},
        ]

    posted(gl_env, hannah, richard, gl_date="2026-11-03", lines=lines(1_000))
    posted(gl_env, hannah, richard, gl_date="2026-11-10", lines=lines(2_500))
    credit_side = [
        {"account_code": "5100", "side": "Cr", "amount_minor": 400},
        {"account_code": "2160", "side": "Dr", "amount_minor": 400},
    ]
    posted(gl_env, hannah, richard, gl_date="2026-11-12", lines=credit_side)
    base = f"{API}/ledger?company_id={mcuk}&account_code=5100"
    full = richard.get(base).json()
    assert full["opening_balance_minor"] == 0
    assert [e["running_balance_minor"] for e in full["entries"]] == [1_000, 3_500, 3_100]
    assert [(e["debit_minor"], e["credit_minor"]) for e in full["entries"]] == [
        (1_000, 0),
        (2_500, 0),
        (0, 400),
    ]
    assert (full["total_debit_minor"], full["total_credit_minor"]) == (3_500, 400)
    assert full["closing_balance_minor"] == 3_100
    assert full["account"]["code"] == "5100" and full["currency_code"] == "GBP"
    assert full["entries"][0]["project_code"] == "BTH"
    assert full["date_from"] is None and full["date_to"] is None

    middle = richard.get(base + "&date_from=2026-11-05&date_to=2026-11-11").json()
    assert middle["opening_balance_minor"] == 1_000
    assert [e["running_balance_minor"] for e in middle["entries"]] == [3_500]
    assert middle["closing_balance_minor"] == 3_500
    assert middle["date_from"] == "2026-11-05"

    tail = richard.get(base + "&date_from=2026-11-12").json()
    assert tail["opening_balance_minor"] == 3_500 and tail["closing_balance_minor"] == 3_100
    empty = richard.get(base + "&date_from=2026-12-01").json()
    assert (
        empty["entries"] == []
        and empty["opening_balance_minor"] == empty["closing_balance_minor"] == 3_100
    )
    credit_account = richard.get(f"{API}/ledger?company_id={mcuk}&account_code=2160").json()
    assert credit_account["closing_balance_minor"] == -3_100
    assert credit_account["entries"][0]["journal_number"].startswith("MJ-UK-2026-11-")


def test_trial_balance_is_cumulative_and_defaults_to_the_demo_date(gl_env):
    hannah, richard = gl_env.client("hannah.doyle"), gl_env.client("richard.ashworth")
    mcuk = gl_env.company_ids["MCUK"]
    posted(gl_env, hannah, richard, gl_date="2026-11-10")
    create(gl_env, hannah)  # drafts never count
    pending = create(gl_env, hannah)
    move(hannah, pending["id"], "submit")
    assert (
        richard.get(f"{API}/trial-balance?company_id={mcuk}&as_at=2026-11-09").json()["rows"] == []
    )
    default = richard.get(f"{API}/trial-balance?company_id={mcuk}").json()
    assert default["as_at"] == "2026-11-16"
    assert default["total_debit_minor"] == default["total_credit_minor"] == AMOUNT
    assert len(default["rows"]) == 2
    assert {r["code"] for r in default["rows"]} == {"5100", "2160"}
    mieg = gl_env.company_ids["MIEG"]
    assert (
        gl_env.client("group.fd").get(f"{API}/trial-balance?company_id={mieg}").json()["rows"] == []
    )


@pytest.mark.parametrize(
    "url",
    [
        "/journals?company_id=0",
        "/journals?company_id=-1",
        "/journals?company_id=99999999999999999999",
        "/journals?company_id=abc",
        "/journals",
        "/journals?company_id={mcuk}&status=bogus",
        "/journals?company_id={mcuk}&fiscal_year=1",
        "/journals?company_id={mcuk}&fiscal_year=99999999999999999999",
        "/journals/0",
        "/journals/99999999999999999999",
        "/journals/abc",
        "/projects",
        "/projects?company_id=99999999999999999999",
        "/trial-balance?company_id={mcuk}&as_at=0001-01-01",
        "/trial-balance?company_id={mcuk}&as_at=9999-12-31",
        "/trial-balance?company_id={mcuk}&as_at=2026-02-30",
        "/trial-balance?company_id={mcuk}&as_at=yesterday",
        "/trial-balance?company_id={mcuk}&include_zero=perhaps",
        "/trial-balance?company_id=99999999999999999999",
        "/ledger?company_id={mcuk}",
        "/ledger?company_id={mcuk}&account_code=abc",
        "/ledger?company_id={mcuk}&account_code=51000",
        "/ledger?company_id={mcuk}&account_code=5100&date_from=0001-01-01",
        "/ledger?company_id={mcuk}&account_code=5100&date_from=2026-11-12&date_to=2026-11-01",
        "/ledger?company_id=99999999999999999999&account_code=5100",
    ],
)
def test_bad_query_values_are_422_never_500(gl_env, url):
    client = gl_env.client("group.fd")
    response = client.get(API + url.replace("{mcuk}", str(gl_env.company_ids["MCUK"])))
    assert response.status_code == 422, (url, response.text)


def test_bad_bodies_and_unknown_codes_are_clean_errors(gl_env):
    richard = gl_env.client("richard.ashworth")
    mcuk = gl_env.company_ids["MCUK"]
    assert richard.get(f"{API}/ledger?company_id={mcuk}&account_code=9999").status_code == 404
    huge = body(gl_env)
    huge["company_id"] = 10**30
    assert richard.post(f"{API}/journals", json=huge).status_code == 422
    assert richard.post(f"{API}/journals", json={"nonsense": 1}).status_code == 422
    assert richard.post(f"{API}/journals", content=b"not json").status_code == 422
    stray = body(gl_env, gl_date=date(2026, 11, 10).isoformat())
    stray["company_id"] = 987_654
    assert richard.post(f"{API}/journals", json=stray).status_code == 404
