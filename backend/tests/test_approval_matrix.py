"""Day 9 P4: the approval matrix (plan D9, AC7): the seeded bands, `validate_approval` and
`require_approval` at both sides of every band boundary for every document type, fail-closed
behaviour, group-scope roles, other-company approvers, the segregation-of-duties reason, and the
real manual-journal approve function at the boundary.

The thresholds are the plan's synthetic demonstration values (D9), not bar figures.
"""

import json
import re
from datetime import timedelta
from pathlib import Path

import access_world
import gl_world
import pytest
from access_world import user_with_role
from gl_world import balanced_lines, journal_input
from sqlalchemy import delete, select, update

from app.demo_data.access_controls import (
    DOCUMENT_TYPE_CODES,
    DOCUMENT_TYPES,
    lower_roles,
    seed_approval_matrix,
    upper_roles,
)
from app.engines.access.approval_matrix import (
    LIMIT_EXCEEDED,
    MATRIX_MISSING,
    SEGREGATION,
    find_band,
    require_approval,
    roles_held,
    validate_approval,
)
from app.engines.access.matrix import role_permission_matrix
from app.engines.errors import DocumentError
from app.engines.ledger import service
from app.engines.ledger.service import JournalError
from app.models import ApprovalMatrix, Role, UserRole
from app.permissions.access import today

seeded_template = access_world.seeded_template
seeded = access_world.seeded
seeded_readonly = access_world.seeded_readonly
world_template = gl_world.world_template
world = gl_world.world

THRESHOLDS = {"MCUK": 100_000_000, "MIEG": 115_000_000, "MPME": 460_000_000}  # plan D9
COMPANIES = tuple(THRESHOLDS)
MONEY_TYPES = tuple(d for d in DOCUMENT_TYPES if d.money)
ENGINES = Path(__file__).resolve().parents[1] / "app" / "engines"


def check(s, doc, company, amount, approver, preparer=None):
    return validate_approval(
        s.session,
        document_type=doc,
        company_id=s.company_ids[company],
        amount_minor=amount,
        approver_user_id=s.uid(approver),
        preparer_user_id=s.uid(preparer) if preparer else None,
    )


def codes_of(reasons):
    return [r.code for r in reasons]


# ---- the seeded bands ---------------------------------------------------------------------


def test_every_company_and_document_type_has_bands(seeded_readonly):
    rows = seeded_readonly.session.scalars(select(ApprovalMatrix)).all()
    by_key = {}
    for row in rows:
        by_key.setdefault((row.company_id, row.document_type), []).append(row)
    for company in COMPANIES:
        for doc in DOCUMENT_TYPES:
            bands = sorted(
                by_key[(seeded_readonly.company_ids[company], doc.code)],
                key=lambda b: b.min_amount_minor,
            )
            if not doc.money:
                assert [(b.min_amount_minor, b.max_amount_minor) for b in bands] == [(0, None)]
            elif upper_roles(doc):
                assert [(b.min_amount_minor, b.max_amount_minor) for b in bands] == [
                    (0, THRESHOLDS[company]),
                    (THRESHOLDS[company] + 1, None),
                ]
            else:
                assert [(b.min_amount_minor, b.max_amount_minor) for b in bands] == [
                    (0, THRESHOLDS[company])
                ]
    assert {r.document_type for r in rows} == set(DOCUMENT_TYPE_CODES)


def test_the_document_type_codes_are_exactly_the_hooked_ones():
    assert set(DOCUMENT_TYPE_CODES) == {
        "manual_journal",
        "ap_invoice",
        "ap_payment_approve",
        "ap_payment_release",
        "ar_invoice",
        "ar_receipt",
        "bank_adjustment",
        "suspense_clearance",
        "fx_revaluation",
        "payroll_run",
        "expense_claim_finance",
        "period_close",
        "period_reopen",
    }


def test_lower_band_roles_are_exactly_the_roles_holding_the_approve_permission(seeded_readonly):
    """Today's approvers, read from the seeded role grants (the day 1-8 permissions only: the
    close permissions belong to the Day 9 seed piece)."""
    matrix = role_permission_matrix(seeded_readonly.session)
    checked = 0
    for doc in MONEY_TYPES:
        holders = set(matrix.roles_with(doc.permission))
        assert holders, doc.code
        assert set(lower_roles(doc)) == holders, doc.code
        checked += 1
    assert checked == len(MONEY_TYPES)
    for company in COMPANIES:
        for doc in MONEY_TYPES:
            band = find_band(
                seeded_readonly.session, seeded_readonly.company_ids[company], doc.code, 0
            )
            assert set(json.loads(band.approver_roles)) == set(lower_roles(doc))


def test_upper_band_is_fd_or_group_fd_only_within_todays_approvers():
    for doc in MONEY_TYPES:
        assert set(upper_roles(doc)) <= {"FD", "GROUP_FD"}
        assert set(upper_roles(doc)) <= set(lower_roles(doc))
    # The finance stage of an expense claim is held by FC and FM only: no upper band is seeded.
    claims = next(d for d in DOCUMENT_TYPES if d.code == "expense_claim_finance")
    assert upper_roles(claims) == ()
    assert set(lower_roles(claims)) == {"FC", "FM"}


def test_period_close_and_reopen_roles_follow_the_plan_grants():
    by_code = {d.code: d for d in DOCUMENT_TYPES}
    assert lower_roles(by_code["period_close"]) == ("GROUP_FD", "FD", "FC")
    assert lower_roles(by_code["period_reopen"]) == ("GROUP_FD", "FD")


def test_every_band_note_says_the_thresholds_are_synthetic(seeded_readonly):
    notes = seeded_readonly.session.scalars(select(ApprovalMatrix.note)).all()
    assert notes
    assert all("synthetic" in note.lower() for note in notes)


def test_the_seed_is_idempotent(seeded):
    before = seeded.session.scalars(select(ApprovalMatrix)).all()
    assert seed_approval_matrix(seeded.session) == 0
    after = seeded.session.scalars(select(ApprovalMatrix)).all()
    assert len(before) == len(after)


def test_the_seed_repairs_a_changed_band(seeded):
    band = seeded.session.scalars(select(ApprovalMatrix)).first()
    band.note = "edited"
    seeded.session.flush()
    assert seed_approval_matrix(seeded.session) == 1
    assert "synthetic" in band.note.lower()


# ---- both sides of every boundary --------------------------------------------------------


@pytest.mark.parametrize("company", COMPANIES)
@pytest.mark.parametrize("doc", MONEY_TYPES, ids=lambda d: d.code)
def test_both_sides_of_the_band_boundary(seeded_readonly, company, doc):
    threshold = THRESHOLDS[company]
    lower = lower_roles(doc)
    upper = upper_roles(doc)
    tested = 0
    for role in lower:
        username = user_with_role(role, company)
        if username is None:
            continue
        tested += 1
        for amount in (0, 1, threshold):  # up to and including the threshold: today's approvers
            assert check(seeded_readonly, doc.code, company, amount, username) == [], (role, amount)
        above = check(seeded_readonly, doc.code, company, threshold + 1, username)
        if not upper:
            assert codes_of(above) == [MATRIX_MISSING]
        elif role in upper:
            assert above == []
        else:
            assert codes_of(above) == [LIMIT_EXCEEDED]
            detail = above[0].detail
            assert detail["required_roles"] == list(upper)
            assert detail["band_min_minor"] == threshold + 1
            assert detail["band_max_minor"] is None
    assert tested, f"no seeded user holds any of {lower} in {company}"


@pytest.mark.parametrize("company", COMPANIES)
@pytest.mark.parametrize("doc", MONEY_TYPES, ids=lambda d: d.code)
def test_a_role_without_the_approve_permission_is_refused_in_the_lower_band(
    seeded_readonly, company, doc
):
    outsider = user_with_role("AP_OFFICER", company)
    assert outsider is not None
    for amount in (0, THRESHOLDS[company]):
        reasons = check(seeded_readonly, doc.code, company, amount, outsider)
        assert codes_of(reasons) == [LIMIT_EXCEEDED]
        assert reasons[0].detail["required_roles"] == list(lower_roles(doc))
        assert reasons[0].detail["band_max_minor"] == THRESHOLDS[company]


@pytest.mark.parametrize("doc", [d for d in DOCUMENT_TYPES if not d.money], ids=lambda d: d.code)
def test_close_and_reopen_have_one_open_band(seeded_readonly, doc):
    roles = lower_roles(doc)
    for role in roles:
        assert check(seeded_readonly, doc.code, "MCUK", 0, user_with_role(role, "MCUK")) == []
    reasons = check(seeded_readonly, doc.code, "MCUK", 0, user_with_role("FM", "MCUK"))
    assert codes_of(reasons) == [LIMIT_EXCEEDED]
    assert reasons[0].detail["band_max_minor"] is None


def test_the_bands_are_inclusive_at_both_ends(seeded_readonly):
    s, company = seeded_readonly, "MCUK"
    cid = s.company_ids[company]
    low = find_band(s.session, cid, "ap_invoice", 0)
    at = find_band(s.session, cid, "ap_invoice", THRESHOLDS[company])
    above = find_band(s.session, cid, "ap_invoice", THRESHOLDS[company] + 1)
    assert low.id == at.id
    assert above.id != at.id
    assert above.max_amount_minor is None


# ---- fail closed -------------------------------------------------------------------------


def test_an_unknown_document_type_has_no_band(seeded_readonly):
    reasons = check(seeded_readonly, "not_a_document_type", "MCUK", 1, "alison.crowther")
    assert codes_of(reasons) == [MATRIX_MISSING]


def test_a_negative_amount_has_no_band(seeded_readonly):
    assert codes_of(check(seeded_readonly, "ap_invoice", "MCUK", -1, "alison.crowther")) == [
        MATRIX_MISSING
    ]


def test_a_company_without_bands_fails_closed(seeded):
    s = seeded
    s.session.execute(
        delete(ApprovalMatrix).where(ApprovalMatrix.company_id == s.company_ids["MIEG"])
    )
    assert codes_of(check(s, "ap_invoice", "MIEG", 1, "matthias.richter")) == [MATRIX_MISSING]
    assert check(s, "ap_invoice", "MCUK", 1, "alison.crowther") == []


def test_a_missing_band_hides_the_other_reasons(seeded_readonly):
    reasons = check(
        seeded_readonly,
        "expense_claim_finance",
        "MCUK",
        THRESHOLDS["MCUK"] + 1,
        "richard.ashworth",
        preparer="richard.ashworth",
    )
    assert codes_of(reasons) == [MATRIX_MISSING]


def test_require_approval_raises_403_with_the_first_reason_code(seeded_readonly):
    s = seeded_readonly
    with pytest.raises(DocumentError) as raised:
        require_approval(
            s.session,
            document_type="ap_invoice",
            company_id=s.company_ids["MCUK"],
            amount_minor=THRESHOLDS["MCUK"] + 1,
            approver_user_id=s.uid("james.holloway"),
            preparer_user_id=s.uid("james.holloway"),
        )
    error = raised.value
    assert error.http_status == 403
    assert error.code == LIMIT_EXCEEDED
    assert [r["code"] for r in error.extra["reasons"]] == [LIMIT_EXCEEDED, SEGREGATION]
    assert error.extra["required_roles"] == ["GROUP_FD", "FD"]
    assert error.extra["band_min_minor"] == THRESHOLDS["MCUK"] + 1
    assert re.search(r"GROUP_FD, FD", error.message)


def test_require_approval_returns_quietly_when_allowed(seeded_readonly):
    s = seeded_readonly
    assert (
        require_approval(
            s.session,
            document_type="ap_invoice",
            company_id=s.company_ids["MCUK"],
            amount_minor=THRESHOLDS["MCUK"],
            approver_user_id=s.uid("james.holloway"),
            preparer_user_id=s.uid("sophie.hartley"),
        )
        is None
    )


def test_require_approval_fails_closed_with_403(seeded_readonly):
    s = seeded_readonly
    with pytest.raises(DocumentError) as raised:
        require_approval(
            s.session,
            document_type="nope",
            company_id=s.company_ids["MCUK"],
            amount_minor=1,
            approver_user_id=s.uid("alison.crowther"),
            preparer_user_id=None,
        )
    assert (raised.value.http_status, raised.value.code) == (403, MATRIX_MISSING)


# ---- roles: group scope, other companies, validity ---------------------------------------


def test_a_group_scope_role_approves_in_every_company(seeded_readonly):
    for company in COMPANIES:
        amount = THRESHOLDS[company] + 1
        assert check(seeded_readonly, "ap_invoice", company, amount, "nicholas.ashdown") == []
        assert roles_held(
            seeded_readonly.session,
            seeded_readonly.uid("nicholas.ashdown"),
            seeded_readonly.company_ids[company],
        ) == {"GROUP_FD"}


def test_a_group_scope_treasury_analyst_releases_in_the_lower_band_everywhere(seeded_readonly):
    for company in COMPANIES:
        assert (
            check(
                seeded_readonly, "ap_payment_release", company, THRESHOLDS[company], "harriet.lowe"
            )
            == []
        )
        assert codes_of(
            check(
                seeded_readonly,
                "ap_payment_release",
                company,
                THRESHOLDS[company] + 1,
                "harriet.lowe",
            )
        ) == [LIMIT_EXCEEDED]


def test_a_company_scoped_approver_of_another_company_is_refused(seeded_readonly):
    s = seeded_readonly
    reasons = check(s, "ap_invoice", "MIEG", 1, "alison.crowther")  # FD of MCUK
    assert codes_of(reasons) == [LIMIT_EXCEEDED]
    assert reasons[0].detail["approver_roles"] == []
    assert check(s, "ap_invoice", "MIEG", 1, "matthias.richter") == []  # FD of MIEG
    assert codes_of(check(s, "ap_invoice", "MCUK", 1, "matthias.richter")) == [LIMIT_EXCEEDED]


def test_an_expired_assignment_does_not_count(seeded):
    s = seeded
    role_id = s.session.scalars(select(Role.id).where(Role.code == "FD")).one()
    s.session.execute(
        update(UserRole)
        .where(UserRole.user_id == s.uid("alison.crowther"), UserRole.role_id == role_id)
        .values(valid_to=today() - timedelta(days=1))
    )
    assert codes_of(check(s, "ap_invoice", "MCUK", 1, "alison.crowther")) == [LIMIT_EXCEEDED]


def test_a_future_dated_assignment_does_not_count(seeded):
    s = seeded
    role_id = s.session.scalars(select(Role.id).where(Role.code == "FD")).one()
    s.session.execute(
        update(UserRole)
        .where(UserRole.user_id == s.uid("alison.crowther"), UserRole.role_id == role_id)
        .values(valid_from=today() + timedelta(days=1))
    )
    assert codes_of(check(s, "ap_invoice", "MCUK", 1, "alison.crowther")) == [LIMIT_EXCEEDED]


def test_a_group_scope_assignment_of_a_role_that_does_not_allow_it_is_ignored(seeded):
    s = seeded
    fm = s.session.scalars(select(Role).where(Role.code == "FM")).one()
    assert fm.allows_group_scope is False
    s.session.add(
        UserRole(
            user_id=s.uid("sophie.hartley"),
            role_id=fm.id,
            company_id=None,
            valid_from=today() - timedelta(days=1),
        )
    )
    s.session.flush()
    assert codes_of(check(s, "ap_invoice", "MIEG", 1, "sophie.hartley")) == [LIMIT_EXCEEDED]
    assert codes_of(check(s, "ap_invoice", "MCUK", 1, "sophie.hartley")) == [LIMIT_EXCEEDED]


def test_a_user_with_no_role_is_refused(seeded):
    assert codes_of(check(seeded, "ap_invoice", "MCUK", 1, "callum.reid")) == [LIMIT_EXCEEDED]


# ---- segregation of duties reason --------------------------------------------------------


def test_the_preparer_cannot_approve_even_with_the_right_role(seeded_readonly):
    reasons = check(
        seeded_readonly, "ap_invoice", "MCUK", 1, "james.holloway", preparer="james.holloway"
    )
    assert codes_of(reasons) == [SEGREGATION]


def test_reasons_come_in_the_documented_order(seeded_readonly):
    reasons = check(
        seeded_readonly,
        "ap_invoice",
        "MCUK",
        THRESHOLDS["MCUK"] + 1,
        "james.holloway",
        preparer="james.holloway",
    )
    assert codes_of(reasons) == [LIMIT_EXCEEDED, SEGREGATION]


def test_no_preparer_means_no_sod_reason(seeded_readonly):
    assert check(seeded_readonly, "ap_invoice", "MCUK", 1, "james.holloway", preparer=None) == []


def test_a_different_preparer_is_allowed(seeded_readonly):
    assert (
        check(seeded_readonly, "ap_invoice", "MCUK", 1, "james.holloway", preparer="sophie.hartley")
        == []
    )


# ---- hooks: a source check ONLY as an extra; the proof is test_approval_matrix_hooks_*.py ----

HOOKED = {
    "ledger/service.py": {"manual_journal"},
    "ap/invoices.py": {"ap_invoice"},
    "ap/payments.py": {"ap_payment_approve", "ap_payment_release"},
    "ar/invoices.py": {"ar_invoice"},
    "ar/receipts.py": {"ar_receipt"},
    "banking/adjustments.py": {"bank_adjustment"},
    "banking/suspense.py": {"suspense_clearance"},
    "fx/revaluation.py": {"fx_revaluation"},
    "payroll/runs.py": {"payroll_run"},
    "expenses/claims.py": {"expense_claim_finance"},
}


@pytest.mark.parametrize("relative", sorted(HOOKED))
def test_each_approve_function_calls_require_approval_for_its_document_type(relative):
    source = (ENGINES / relative).read_text(encoding="utf-8")
    found = set(re.findall(r'document_type="([a-z_]+)"', source))
    assert found == HOOKED[relative]
    assert "require_approval" in source


def test_the_hooks_cover_every_money_document_type_once():
    all_types = set().union(*HOOKED.values())
    assert all_types == {d.code for d in MONEY_TYPES}


# ---- the real approve function at the boundary (manual journals) -------------------------


def _submitted_journal(world, amount):
    journal = service.create_draft(
        world.session, world.preparer, journal_input(world, balanced_lines(amount))
    )
    service.submit(world.session, world.preparer, journal.id)
    return journal


def _only_fc(world):
    fd = world.session.scalars(select(Role.id).where(Role.code == "FD")).one()
    world.session.execute(delete(UserRole).where(UserRole.role_id == fd))
    world.session.flush()


def test_a_manual_journal_at_the_threshold_is_approved_by_an_fc(world):
    _only_fc(world)
    journal = _submitted_journal(world, THRESHOLDS["MCUK"])
    approved = service.approve(world.session, world.approver, journal.id)
    assert approved.status == "approved"


def test_a_manual_journal_above_the_threshold_needs_an_fd(world):
    _only_fc(world)
    journal = _submitted_journal(world, THRESHOLDS["MCUK"] + 1)
    with pytest.raises(JournalError) as raised:
        service.approve(world.session, world.approver, journal.id)
    assert (raised.value.http_status, raised.value.code) == (403, LIMIT_EXCEEDED)
    assert raised.value.extra["required_roles"] == ["GROUP_FD", "FD"]
    assert journal.status == "pending_approval"
    assert journal.approved_by_user_id is None


def test_a_manual_journal_above_the_threshold_is_approved_by_an_fd(world):
    journal = _submitted_journal(world, THRESHOLDS["MCUK"] + 1)  # every world user holds FD and FC
    assert service.approve(world.session, world.approver, journal.id).status == "approved"


def test_the_engine_sod_error_is_unchanged_and_comes_first(world):
    _only_fc(world)
    journal = _submitted_journal(world, THRESHOLDS["MCUK"] + 1)
    with pytest.raises(JournalError) as raised:
        service.approve(world.session, world.preparer, journal.id)
    assert (raised.value.http_status, raised.value.code) == (403, SEGREGATION)
    assert raised.value.message == "The approver must be a different user from the preparer."
