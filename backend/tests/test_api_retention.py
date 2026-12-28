"""Retention API (Day 6): schedule and disclosure, releases on certificates, permissions per role
and company, segregation of duties, 404s, validation, `allowed_actions` and traceability links.

Built on the Day 6 shared journey (`d6_ledger_template`: TIU contract CT-UK-2025-004 with C-J3
posted). Read-only tests share one copy of it; tests that change state open their own copy. The
future periods stay future here, so a release dated 22 Nov 2027 is prepared but cannot be posted.
"""

import api_factories
import pytest
from bar_journeys import C, F, api, call
from sqlalchemy import select

from app.models import AuditLog

d3_template = api_factories.d3_template
d4_ledger_template = api_factories.d4_ledger_template
d5_ledger_template = api_factories.d5_ledger_template
d6_ledger_template = api_factories.d6_ledger_template
d6_ledger_env = api_factories.d6_ledger_env

FIGURES = C["expected"]["figures"]
SPEC_2 = C["inputs"]["retention_release_2"]
READERS = [
    "nicholas.ashdown",  # GROUP_FD
    "alison.crowther",  # FD
    "richard.ashworth",  # FC
    "james.holloway",  # FM
    "hannah.doyle",  # PROJECT_ACCOUNTANT
    "rachel.stanton",  # PROJECT_MANAGER
    "samuel.fenwick",  # AUDITOR
    "emma.whitfield",  # AR officer: retention.prepare
    "harriet.lowe",  # treasury analyst: contracts.read
]
NON_READERS = ["sophie.hartley", "daniel.pryor", "callum.reid"]


def setup(env) -> dict:
    ctx = api_factories.d4_context(env)
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
    ctx["tiu"] = next(p for p in projects if p["code"] == "TIU")
    ctx["bth"] = next(p for p in projects if p["code"] == "BTH")
    contracts = api(ctx, "hannah.doyle", "GET", "/contracts", company_id=ctx["company"])["items"]
    ctx["contracts"] = {c["contract_number"]: c for c in contracts}
    ctx["contract"] = ctx["contracts"][C["inputs"]["project"]["contract"]]
    schedule = api(ctx, "hannah.doyle", "GET", f"/contracts/{ctx['contract']['id']}/retention")
    ctx["release_1"] = schedule["releases"][0]
    return ctx


@pytest.fixture(scope="module")
def shared(d6_ledger_template, tmp_path_factory):
    env = api_factories.open_env(d6_ledger_template, tmp_path_factory.mktemp("d6ret"))
    yield setup(env)
    env.close()


@pytest.fixture
def fresh(d6_ledger_env):
    return setup(d6_ledger_env)


def release_2_body() -> dict:
    return {
        "certificate_type": "making_good_defects",
        "certificate_number": SPEC_2["certificate"],
        "certificate_date": SPEC_2["certificate_date"],
        "release_invoice_number": SPEC_2["release_invoice"],
    }


def prepare_2(ctx: dict, user: str = "emma.whitfield") -> dict:
    return api(
        ctx,
        user,
        "POST",
        f"/contracts/{ctx['contract']['id']}/retention-releases",
        release_2_body(),
        201,
    )


# --- permissions ----------------------------------------------------------------------------


def read_paths(ctx: dict) -> dict[str, tuple[str, dict]]:
    return {
        "schedule": (f"/contracts/{ctx['contract']['id']}/retention", {"as_at": "2026-10-31"}),
        "company": ("/retention", {"company_id": ctx["company"], "as_at": "2026-10-31"}),
        "release": (f"/retention-releases/{ctx['release_1']['id']}", {}),
    }


@pytest.mark.parametrize("name", ["schedule", "company", "release"])
def test_retention_reads_need_finance_read_retention_prepare_or_contracts_read(shared, name):
    path, params = read_paths(shared)[name]
    for user in READERS:
        assert call(shared, user, "GET", path, **params).status_code == 200, (user, name)
    for user in NON_READERS:
        response = call(shared, user, "GET", path, **params)
        assert response.status_code == 403, (user, name)
        assert response.json()["detail"]["code"] == "forbidden"
    for user in ("stefan.kruger", "florian.schafer", "jurgen.hoffmann"):  # MIEG
        response = call(shared, user, "GET", path, **params)
        assert response.status_code == 404, (user, name)
        assert response.json()["detail"]["code"] == "not_found"


def test_unknown_contract_and_release_are_404(shared):
    for path in ("/contracts/999999/retention", "/retention-releases/999999"):
        assert call(shared, "richard.ashworth", "GET", path).status_code == 404, path
    for path in ("/retention-releases/999999/approve", "/retention-releases/999999/reject"):
        assert (
            call(shared, "richard.ashworth", "POST", path, {"reason": "unknown"}).status_code == 404
        )
    response = call(
        shared, "emma.whitfield", "POST", "/contracts/999999/retention-releases", release_2_body()
    )
    assert response.status_code == 404


def test_only_the_retention_preparers_may_prepare_a_release(fresh):
    path = f"/contracts/{fresh['contract']['id']}/retention-releases"
    body = release_2_body()
    allowed = {"emma.whitfield", "hannah.doyle"}  # AR officer, Project Accountant
    for user in (u for u in READERS + NON_READERS if u not in allowed):
        response = call(fresh, user, "POST", path, body)
        assert response.status_code == 403, user
        assert response.json()["detail"]["code"] == "forbidden"
    for user in ("stefan.kruger", "florian.schafer"):
        assert call(fresh, user, "POST", path, body).status_code == 404, user
    release = api(fresh, "hannah.doyle", "POST", path, body, 201)
    assert release["status"] == "pending_approval"


def test_only_approvers_decide_a_release_never_the_preparer(fresh):
    release = prepare_2(fresh)
    path = f"/retention-releases/{release['id']}"
    # the preparer: segregation of duties (before the permission check)
    for action, body in (("approve", None), ("reject", {"reason": "my own work"})):
        response = call(fresh, "emma.whitfield", "POST", f"{path}/{action}", body)
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "segregation_of_duties"
    # no approve permission: forbidden
    for user in ("hannah.doyle", "rachel.stanton", "samuel.fenwick", "harriet.lowe"):
        response = call(fresh, user, "POST", f"{path}/approve")
        assert response.status_code == 403, user
        assert response.json()["detail"]["code"] == "forbidden"
    assert call(fresh, "stefan.kruger", "POST", f"{path}/approve").status_code == 404


def test_allowed_actions_on_the_release_and_the_schedule(fresh):
    release = prepare_2(fresh)
    assert release["allowed_actions"] == []  # the preparer's own response
    path = f"/retention-releases/{release['id']}"
    expected = {
        "james.holloway": ["approve", "reject"],
        "richard.ashworth": ["approve", "reject"],
        "alison.crowther": ["approve", "reject"],
        "nicholas.ashdown": ["approve", "reject"],
        "emma.whitfield": [],
        "hannah.doyle": [],
        "samuel.fenwick": [],
    }
    for user, actions in expected.items():
        assert api(fresh, user, "GET", path)["allowed_actions"] == actions, user
    # a decided release offers nothing
    contract = f"/contracts/{fresh['contract']['id']}/retention"
    rejected = api(
        fresh, "james.holloway", "POST", f"{path}/reject", {"reason": "Wrong certificate"}
    )
    assert rejected["status"] == "rejected" and rejected["allowed_actions"] == []
    # the schedule offers `prepare_release` to those who may prepare, while retention is held
    after = SPEC_2["certificate_date"]
    for user, actions in (
        ("emma.whitfield", ["prepare_release"]),
        ("hannah.doyle", ["prepare_release"]),
        ("richard.ashworth", []),
        ("samuel.fenwick", []),
    ):
        assert api(fresh, user, "GET", contract, as_at=after)["allowed_actions"] == actions, user
    # nothing held (before the first invoice was posted): nothing to prepare
    early = api(fresh, "emma.whitfield", "GET", contract, as_at="2026-09-30")
    assert early["held_minor"] == 0 and early["allowed_actions"] == []


# --- the release workflow -------------------------------------------------------------------


def test_a_release_in_a_future_period_is_prepared_but_cannot_be_posted(fresh):
    release = prepare_2(fresh)
    assert release["status"] == "pending_approval"
    assert release["certificate_type"] == "making_good_defects"
    assert release["held_before_minor"] == FIGURES["retention_held_after_release_1_minor"]
    assert release["release_minor"] == FIGURES["release_2_2027_11_22_minor"]
    assert release["held_after_minor"] == FIGURES["retention_held_after_release_2_minor"] == 0
    assert release["customer_invoice"] is None and release["journal"] is None
    assert release["receipt_status"] == "not_received" and release["receipts"] == []
    response = call(fresh, "james.holloway", "POST", f"/retention-releases/{release['id']}/approve")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "period_not_open"
    again = api(fresh, "james.holloway", "GET", f"/retention-releases/{release['id']}")
    assert again["status"] == "pending_approval" and again["journal"] is None


def test_rejection_frees_the_certificate_type_and_the_invoice_number(fresh):
    first = prepare_2(fresh)
    contract = f"/contracts/{fresh['contract']['id']}/retention-releases"
    duplicate = call(fresh, "emma.whitfield", "POST", contract, release_2_body())
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "retention_release_exists"
    short = call(
        fresh,
        "james.holloway",
        "POST",
        f"/retention-releases/{first['id']}/reject",
        {"reason": "no"},
    )
    assert short.status_code == 422
    rejected = api(
        fresh,
        "james.holloway",
        "POST",
        f"/retention-releases/{first['id']}/reject",
        {"reason": "Certificate not yet issued"},
    )
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Certificate not yet issued"
    assert rejected["rejected_by"]["full_name"] == "James Holloway"
    second = api(fresh, "emma.whitfield", "POST", contract, release_2_body(), 201)
    assert second["id"] != first["id"] and second["status"] == "pending_approval"
    gone = call(fresh, "james.holloway", "POST", f"/retention-releases/{first['id']}/approve")
    assert gone.status_code == 409 and gone.json()["detail"]["code"] == "invalid_status"


def test_release_validation_errors(fresh):
    path = f"/contracts/{fresh['contract']['id']}/retention-releases"
    body = release_2_body()

    def post(payload, status):
        response = call(fresh, "emma.whitfield", "POST", path, payload)
        assert response.status_code == status, (payload, response.text)
        return response.json()

    post(body | {"certificate_type": "final"}, 422)
    post({k: v for k, v in body.items() if k != "certificate_number"}, 422)
    post(body | {"certificate_number": " "}, 422)
    post(body | {"certificate_date": "22/11/2027"}, 422)
    post(body | {"certificate_date": "2027-11-22T00:00:00"}, 422)
    post(body | {"release_invoice_number": ""}, 422)
    post(body | {"release_invoice_number": "x" * 31}, 422)
    post(body | {"extra": 1}, 422)
    post(body | {"release_minor": 5}, 422)  # the amount is computed, never sent
    post(body | {"release_invoice_number": "BAD-1"}, 422)
    # the invoice number of release 1 is already used
    used = post(
        body | {"release_invoice_number": C["inputs"]["retention_release_1"]["release_invoice"]},
        409,
    )
    assert used["detail"]["code"] == "number_in_use"
    # a certificate dated before the posted practical completion one is refused
    early = post(body | {"certificate_date": "2026-09-01"}, 409)
    assert early["detail"]["code"] == "making_good_before_practical_completion"
    # the first certificate type was already released
    first = post(
        body
        | {
            "certificate_type": "practical_completion",
            "certificate_number": "PC-TIU-002",
            "release_invoice_number": "INV-UK-1499",
        },
        409,
    )
    assert first["detail"]["code"] == "retention_release_exists"


def test_a_contract_without_retention_has_nothing_to_release(fresh):
    bth = fresh["contracts"][F["inputs"]["project"]["contract"]]
    response = call(
        fresh,
        "hannah.doyle",
        "POST",
        f"/contracts/{bth['id']}/retention-releases",
        {
            "certificate_type": "practical_completion",
            "certificate_number": "PC-BTH-001",
            "certificate_date": "2026-11-18",
            "release_invoice_number": "INV-UK-1499",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "no_retention_held"
    schedule = api(
        fresh, "hannah.doyle", "GET", f"/contracts/{bth['id']}/retention", as_at="2026-11-18"
    )
    assert schedule["held_minor"] == 0 and schedule["retention_rate"] == "0.00"
    assert schedule["tranches"][0]["amount_minor"] == 0


def test_two_active_contracts_for_one_customer_and_project_are_ambiguous(fresh):
    contract = api(fresh, "hannah.doyle", "GET", f"/contracts/{fresh['contract']['id']}")
    second = api(
        fresh,
        "hannah.doyle",
        "POST",
        "/contracts",
        {
            "company_id": fresh["company"],
            "contract_number": "CT-UK-2026-095",
            "customer_id": contract["customer"]["id"],
            "project_id": contract["project"]["id"],
            "title": "Second contract, same customer and project",
            "currency_code": "GBP",
            "contract_value_minor": 100000,
            "signed_on": "2026-11-01",
            "billing_basis": "applications",
        },
        201,
    )
    for path in (
        f"/contracts/{contract['id']}/retention",
        f"/contracts/{second['id']}/retention",
    ):
        response = call(fresh, "emma.whitfield", "GET", path)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "retention_contract_ambiguous"
    release = call(
        fresh,
        "emma.whitfield",
        "POST",
        f"/contracts/{contract['id']}/retention-releases",
        release_2_body(),
    )
    assert release.status_code == 409
    assert release.json()["detail"]["code"] == "retention_contract_ambiguous"
    company = api(fresh, "emma.whitfield", "GET", "/retention", company_id=fresh["company"])
    assert {r["contract_number"] for r in company["items"] if r["ambiguous"]} == {
        contract["contract_number"],
        "CT-UK-2026-095",
    }
    assert company["held_minor"] == 0  # ambiguous contracts are left out of the totals


# --- schedule, disclosure, company view -----------------------------------------------------


def test_company_retention_totals_and_paging(shared):
    company = api(
        shared,
        "richard.ashworth",
        "GET",
        "/retention",
        company_id=shared["company"],
        as_at="2026-10-31",
    )
    assert company["currency_code"] == "GBP" and company["as_at"] == "2026-10-31"
    (row,) = [
        r for r in company["items"] if r["contract_number"] == shared["contract"]["contract_number"]
    ]
    assert (
        row["project_code"] == "TIU" and row["customer"]["code"] == C["inputs"]["customer"]["code"]
    )
    assert row["held_minor"] == FIGURES["retention_held_2026_10_31_minor"]
    assert row["due_after_one_year_minor"] == FIGURES["release_2_2027_11_22_minor"]
    assert row["next_expected_date"] == C["inputs"]["retention_release_1"]["certificate_date"]
    assert company["held_minor"] == sum(r["held_minor"] for r in company["items"])
    assert company["due_after_one_year_minor"] == sum(
        r["due_after_one_year_minor"] for r in company["items"]
    )
    assert company["total"] == len(company["items"])
    page = api(
        shared,
        "richard.ashworth",
        "GET",
        "/retention",
        company_id=shared["company"],
        limit=1,
        offset=1,
    )
    assert page["items"] == [] and page["total"] == company["total"]
    after = api(
        shared,
        "richard.ashworth",
        "GET",
        "/retention",
        company_id=shared["company"],
        as_at="2026-11-30",
    )
    assert after["held_minor"] == FIGURES["retention_held_after_release_1_minor"]
    default = api(shared, "richard.ashworth", "GET", "/retention", company_id=shared["company"])
    assert default["as_at"] == "2026-11-16"
    assert (
        default["held_minor"] == FIGURES["retention_held_2026_10_31_minor"]
    )  # release dated 20 Nov


def test_schedule_validation(shared):
    path = f"/contracts/{shared['contract']['id']}/retention"
    assert call(shared, "emma.whitfield", "GET", path, as_at="soon").status_code == 422
    assert call(shared, "emma.whitfield", "GET", path, as_at="1999-12-31").status_code == 422
    assert call(shared, "emma.whitfield", "GET", "/retention").status_code == 422
    assert call(shared, "emma.whitfield", "GET", "/retention", company_id=0).status_code == 422
    assert call(shared, "emma.whitfield", "GET", "/retention-releases/0").status_code == 422


# --- traceability ---------------------------------------------------------------------------


def test_release_traces_to_its_invoice_journal_and_project(shared):
    release = api(
        shared, "emma.whitfield", "GET", f"/retention-releases/{shared['release_1']['id']}"
    )
    assert (
        release["customer_invoice"]["invoice_number"]
        == (C["inputs"]["retention_release_1"]["release_invoice"])
    )
    invoice = api(
        shared, "emma.whitfield", "GET", f"/customer-invoices/{release['customer_invoice']['id']}"
    )
    assert invoice["journal"]["id"] == release["journal"]["id"]
    assert invoice["lines"][0]["account"]["code"] == "1110"
    assert invoice["lines"][0]["project"]["code"] == "TIU"
    journal = api(shared, "richard.ashworth", "GET", f"/journals/{release['journal']['id']}")
    assert journal["source"] == "ar_invoice"
    assert [line["account"]["code"] for line in journal["lines"]] == ["1100", "1110"]
    assert journal["lines"][1]["project"]["code"] == "TIU"
    assert release["project_id"] == shared["tiu"]["id"] and release["project_code"] == "TIU"
    assert release["contract_number"] == shared["contract"]["contract_number"]
    assert release["customer"]["code"] == C["inputs"]["customer"]["code"]
    assert release["prepared_by"]["full_name"] == "Emma Whitfield"
    assert release["approved_by"]["full_name"] == "James Holloway"
    assert release["currency_code"] == "GBP"


def test_the_schedule_links_every_1110_entry_and_release_to_its_journal(shared):
    schedule = api(
        shared,
        "emma.whitfield",
        "GET",
        f"/contracts/{shared['contract']['id']}/retention",
        as_at="2026-12-31",
    )
    assert schedule["held_minor"] == sum(e["amount_minor"] for e in schedule["held_entries"])
    sources = []
    for entry in schedule["held_entries"]:
        journal = api(shared, "richard.ashworth", "GET", f"/journals/{entry['journal']['id']}")
        assert journal["journal_number"] == entry["journal"]["journal_number"]
        assert entry["journal_source"] == journal["source"]
        sources.append(entry["journal_source"])
        assert any(
            line["account"]["code"] == "1110" and line["project"]["code"] == "TIU"
            for line in journal["lines"]
        )
    assert sources == ["ar_invoice", "ar_invoice"]  # C-J1, then the release C-J3
    (row,) = schedule["releases"]
    assert row["customer_invoice"]["id"] and row["journal"]["id"]
    assert row["status"] == "posted" and row["receipt_status"] == "not_received"
    assert schedule["customer"]["code"] == C["inputs"]["customer"]["code"]
    assert schedule["retention_rate"] == "5.00" and schedule["release_1_share"] == "50.00"
    assert schedule["defects_period_months"] == 12
    assert (
        schedule["expected_completion_on"] == C["inputs"]["retention_release_1"]["certificate_date"]
    )


def test_the_release_invoice_leaves_the_queue_and_the_audit_trail_is_written(fresh):
    release = prepare_2(fresh)
    fresh["env"].set_period_status("MCUK", "Nov 2027", "open")
    done = api(fresh, "james.holloway", "POST", f"/retention-releases/{release['id']}/approve")
    assert done["status"] == "posted" and done["journal"]["journal_number"]
    assert done["customer_invoice"]["invoice_number"] == SPEC_2["release_invoice"]
    assert done["held_after_minor"] == 0
    queue = api(fresh, "richard.ashworth", "GET", "/approvals", company_id=fresh["company"])
    assert "retention_release" not in {i["type"] for i in queue["items"]}
    # the release invoice is paid through the Day 3 receipt flow (walked in test_api_d6_bar.py)
    with fresh["env"].session() as db:
        actions = {
            r.action
            for r in db.scalars(select(AuditLog).where(AuditLog.entity_id == str(release["id"])))
            if r.entity_type == "project_retention"
        }
    assert {
        "project_retention.prepared",
        "project_retention.approved",
        "project_retention.posted",
    } <= actions
