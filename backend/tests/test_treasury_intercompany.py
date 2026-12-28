"""Day 5 P4: intercompany funding records, both journals, agreement, SoD (AC11, AC14, AC15)."""

import ap_world
import gl_world
import pytest
import treasury_world as tw
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.engines.errors import DocumentError
from app.engines.ledger.service import JournalError
from app.engines.treasury import (
    approve_intercompany,
    companies_needing_approval,
    create_intercompany,
    get_intercompany,
    intercompany_register,
    reject_intercompany,
)
from app.models import (
    AuditLog,
    ChartOfAccount,
    IntercompanyTransaction,
    JournalHeader,
    JournalLine,
)

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

RATES = ap_world.bar_rates()
DAY = RATES[-1][0]  # a bar rate date in an open period (the month end)
GBP_EUR_RATE = "1.1500"  # a test rate for MIEG (functional EUR) on a GBP funding transfer
PREPARER, APPROVER = "oliver.grant", "james.holloway"


def _setup(ap):
    """MCUK GBP account (funded) -> MIEG GBP account, with the GBP->EUR rate MIEG needs."""
    mcuk_gbp = tw.gbp_bank(ap)
    mieg_gbp = tw.gbp_bank(ap, "MIEG")
    tw.foreign_rate(ap, "GBP", "EUR", DAY, GBP_EUR_RATE)
    return mcuk_gbp, mieg_gbp


def _data(ap, from_bank, to_bank, amount=5_000_000, **extra):
    return {
        "from_company_id": from_bank.company_id,
        "to_company_id": to_bank.company_id,
        "transaction_date": DAY,
        "currency_code": from_bank.currency_code,
        "amount_minor": amount,
        "from_bank_account_id": from_bank.id,
        "to_bank_account_id": to_bank.id,
        "description": "Working capital funding",
        **extra,
    }


def _refused(ap, code, data, status=None):
    with pytest.raises(DocumentError) as raised:
        create_intercompany(ap.session, ap.u(PREPARER), data)
    assert raised.value.code == code, raised.value.message
    if status:
        assert raised.value.http_status == status
    return raised.value


def _lines(ap, journal_id):
    codes = dict(ap.session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())
    return [
        (
            row.line_number,
            codes[row.account_id],
            row.side,
            row.currency_code,
            row.transaction_amount_minor,
            row.exchange_rate,
            row.functional_amount_minor,
            row.reference,
        )
        for row in ap.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    ]


def _pending(ap, amount=5_000_000):
    mcuk_gbp, mieg_gbp = _setup(ap)
    record = create_intercompany(ap.session, ap.u(PREPARER), _data(ap, mcuk_gbp, mieg_gbp, amount))
    ap.session.commit()
    return record


# --- both journals ------------------------------------------------------------------------------


def test_approval_posts_both_journals_each_in_its_own_functional_currency(ap):
    record = _pending(ap)
    assert record.status == "pending_approval" and record.ic_number == f"IC-{DAY.year}-0001"
    assert record.from_journal_id is None and record.to_journal_id is None
    approved = approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    assert approved.status == "posted" and approved.approved_by_user_id == ap.u(APPROVER)

    lender = ap.session.get(JournalHeader, approved.from_journal_id)
    borrower = ap.session.get(JournalHeader, approved.to_journal_id)
    for journal, company in ((lender, "MCUK"), (borrower, "MIEG")):
        assert journal.company_id == ap.company_ids[company]
        assert (journal.source, journal.source_reference) == ("intercompany", record.ic_number)
        assert journal.status == "posted" and journal.gl_date == DAY
        assert journal.total_debit_minor == journal.total_credit_minor
        assert journal.prepared_by_user_id == ap.u(PREPARER)
        assert journal.approved_by_user_id == ap.u(APPROVER)
        assert journal.journal_number.startswith("IC-")
    amount = record.amount_minor
    assert _lines(ap, lender.id) == [
        (1, "1300", "Dr", "GBP", amount, "1.0000", amount, f"{record.ic_number} MIEG"),
        (2, "1010", "Cr", "GBP", amount, "1.0000", amount, f"{record.ic_number} MIEG"),
    ]
    functional = tw.half_up(amount, GBP_EUR_RATE)
    assert _lines(ap, borrower.id) == [
        (1, "1010", "Dr", "GBP", amount, GBP_EUR_RATE, functional, f"{record.ic_number} MCUK"),
        (2, "2300", "Cr", "GBP", amount, GBP_EUR_RATE, functional, f"{record.ic_number} MCUK"),
    ]
    assert borrower.total_debit_minor == functional

    actions = ap.session.scalars(
        select(AuditLog).where(AuditLog.entity_type == "intercompany_transaction")
    ).all()
    assert sorted({(a.action, a.company_id) for a in actions}) == sorted(
        {
            (f"intercompany_transaction.{verb}", ap.company_ids[company])
            for verb in ("prepared", "approved", "posted")
            for company in ("MCUK", "MIEG")
        }
    )


def test_a_foreign_currency_transfer_converts_each_side_at_its_own_rate(ap):
    eur_a = tw.eur_bank(ap)
    eur_b = ap_world.add_bank_account(
        ap.session, ap.company_ids["MIEG"], code="BA-EU-EUR-01", currency="EUR", gl_code="1020"
    )
    record = create_intercompany(ap.session, ap.u(PREPARER), _data(ap, eur_a, eur_b, 3_333_333))
    approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    lender, borrower = (
        _lines(ap, record.from_journal_id),
        _lines(ap, record.to_journal_id),
    )
    rate = tw.rate_on(DAY)
    assert lender[0][1:] == (
        "1300",
        "Dr",
        "EUR",
        3_333_333,
        rate,
        tw.half_up(3_333_333, rate),
        f"{record.ic_number} MIEG",
    )
    assert borrower[0][1:6] == ("1020", "Dr", "EUR", 3_333_333, "1.0000")
    assert borrower[0][6] == 3_333_333  # the borrower's functional currency is the EUR itself


def test_the_register_shows_both_sides_and_the_agreement(ap):
    record = _pending(ap, 4_200_000)
    (row,), total = intercompany_register(ap.session, ap.mcuk)
    assert total == 1 and row.agreement is None  # nothing is posted yet
    assert (row.lender.company_code, row.borrower.company_code) == ("MCUK", "MIEG")
    assert (row.lender.functional_currency, row.borrower.functional_currency) == ("GBP", "EUR")
    assert [line.account_code for line in row.borrower.lines] == ["1010", "2300"]  # planned lines
    approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    (row,), _ = intercompany_register(
        ap.session, ap.company_ids["MIEG"]
    )  # the borrower sees it too
    assert row.agreement.receivable_1300_minor == 4_200_000
    assert row.agreement.payable_2300_minor == 4_200_000
    assert row.agreement.difference_minor == 0 and row.agreement.agrees
    assert (
        row.lender.journal_id == record.from_journal_id
        and row.borrower.journal_id == record.to_journal_id
    )
    assert (row.from_bank_account.code, row.to_bank_account.code) == (
        "BA-UK-GBP-01",
        "BA-EU-GBP-01",
    )
    assert intercompany_register(ap.session, ap.company_ids["MPME"]) == ([], 0)
    assert intercompany_register(ap.session)[1] == 1
    assert intercompany_register(ap.session, company_ids=[ap.mcuk])[1] == 1
    assert intercompany_register(ap.session, company_ids=[ap.company_ids["MPME"]])[1] == 0
    assert intercompany_register(ap.session, status="rejected")[1] == 0


def test_the_agreement_notices_a_difference(ap):
    """A stray line on the borrower's 2300 item (same reference) breaks the agreement."""
    from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal

    record = _pending(ap)
    approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    mieg = ap.company_ids["MIEG"]
    reference = f"{record.ic_number} MCUK"
    post_subledger_journal(
        ap.session,
        company_id=mieg,
        source="intercompany",
        source_reference="IC-ADJ",
        gl_date=DAY,
        description="Stray adjustment",
        lines=[
            SubledgerLine("2300", "Dr", "GBP", 100, GBP_EUR_RATE, reference=reference),
            SubledgerLine("1010", "Cr", "GBP", 100, GBP_EUR_RATE),
        ],
        prepared_by_user_id=ap.u(PREPARER),
        approved_by_user_id=ap.u(APPROVER),
        posted_by_user_id=ap.u(APPROVER),
    )
    (row,), _ = intercompany_register(ap.session, mieg)
    assert row.agreement.difference_minor == 100 and not row.agreement.agrees


def test_numbers_are_group_wide(ap):
    mcuk_gbp, mieg_gbp = _setup(ap)
    first = create_intercompany(ap.session, ap.u(PREPARER), _data(ap, mcuk_gbp, mieg_gbp))
    second = create_intercompany(ap.session, ap.u(PREPARER), _data(ap, mieg_gbp, mcuk_gbp))
    assert [first.ic_number[-4:], second.ic_number[-4:]] == ["0001", "0002"]
    assert companies_needing_approval(second) == (mieg_gbp.company_id, mcuk_gbp.company_id)
    assert get_intercompany(ap.session, first.id).id == first.id
    with pytest.raises(DocumentError) as raised:
        get_intercompany(ap.session, 9999)
    assert raised.value.http_status == 404


# --- refusals at creation -----------------------------------------------------------------------


def test_creation_refusals(ap):
    mcuk_gbp, mieg_gbp = _setup(ap)
    base = _data(ap, mcuk_gbp, mieg_gbp)
    _refused(ap, "same_company", base | {"to_company_id": mcuk_gbp.company_id})
    _refused(ap, "not_found", base | {"to_company_id": 999}, 404)
    _refused(ap, "not_found", base | {"from_company_id": None}, 404)
    for amount in (0, -1, 1.5, True, None):
        _refused(ap, "invalid_amount", base | {"amount_minor": amount})
    _refused(ap, "invalid_text", base | {"description": "  "})
    _refused(ap, "invalid_text", base | {"description": "x" * 201})
    _refused(ap, "invalid_date", base | {"transaction_date": "next week"})
    _refused(ap, "unknown_currency", base | {"currency_code": "ZZZ"})
    with pytest.raises(DocumentError) as raised:
        create_intercompany(ap.session, 99999, base)
    assert raised.value.code == "unknown_user"
    assert get_count(ap) == 0


def get_count(ap) -> int:
    return len(ap.session.scalars(select(IntercompanyTransaction.id)).all())


def test_bank_accounts_must_belong_to_their_company_be_active_and_in_the_currency(ap):
    mcuk_gbp, mieg_gbp = _setup(ap)
    base = _data(ap, mcuk_gbp, mieg_gbp)
    # an account of the OTHER company, or of a third one, as the lender's or the borrower's
    _refused(ap, "bank_account_company_mismatch", base | {"from_bank_account_id": mieg_gbp.id})
    _refused(ap, "bank_account_company_mismatch", base | {"to_bank_account_id": mcuk_gbp.id})
    mpme_gbp = tw.gbp_bank(ap, "MPME")
    _refused(ap, "bank_account_company_mismatch", base | {"to_bank_account_id": mpme_gbp.id})
    _refused(ap, "bank_account_company_mismatch", base | {"to_bank_account_id": 9999})
    _refused(ap, "bank_account_company_mismatch", base | {"from_bank_account_id": None})
    eur = tw.eur_bank(ap)
    _refused(ap, "bank_currency_mismatch", base | {"from_bank_account_id": eur.id})
    _refused(ap, "bank_currency_mismatch", base | {"currency_code": "EUR"})
    mieg_gbp.is_active = False
    ap.session.flush()
    _refused(ap, "bank_account_inactive", base)
    mieg_gbp.is_active = True
    mcuk_gbp.is_active = False
    ap.session.flush()
    _refused(ap, "bank_account_inactive", base)


def test_the_date_must_be_open_in_both_companies_and_rates_must_exist(ap):
    mcuk_gbp, mieg_gbp = _setup(ap)
    base = _data(ap, mcuk_gbp, mieg_gbp)
    gl_world.set_period_status(ap, "MIEG", "Oct 2026", "closed")
    error = _refused(ap, "period_not_open", base, 409)
    assert "closed" in error.message
    gl_world.set_period_status(ap, "MIEG", "Oct 2026", "open")
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "closed")
    _refused(ap, "period_not_open", base, 409)
    gl_world.set_period_status(ap, "MCUK", "Oct 2026", "open")
    # no GBP -> EUR rate on another open day: the borrower's side cannot be converted
    other_day = DAY.replace(day=DAY.day - 1)
    error = _refused(ap, "rate_not_found", base | {"transaction_date": other_day}, 422)
    assert (error.extra["from_currency"], error.extra["to_currency"]) == ("GBP", "EUR")


# --- SoD and the workflow -----------------------------------------------------------------------


def test_the_preparer_cannot_approve_or_reject(ap):
    record = _pending(ap)
    with pytest.raises(DocumentError) as raised:
        approve_intercompany(ap.session, ap.u(PREPARER), record.id)
    assert (raised.value.code, raised.value.http_status) == ("segregation_of_duties", 403)
    with pytest.raises(DocumentError) as raised:
        reject_intercompany(ap.session, ap.u(PREPARER), record.id, "Changed my mind")
    assert raised.value.code == "segregation_of_duties"
    assert record.status == "pending_approval"
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "intercompany")
    ).all()


def test_reject_needs_a_reason_and_posts_nothing(ap):
    record = _pending(ap)
    for bad in ("", "no", None, "x" * 501):
        with pytest.raises(DocumentError) as raised:
            reject_intercompany(ap.session, ap.u(APPROVER), record.id, bad)
        assert raised.value.code == "invalid_reason"
    rejected = reject_intercompany(ap.session, ap.u(APPROVER), record.id, "Not agreed by treasury")
    assert rejected.status == "rejected" and rejected.rejection_reason == "Not agreed by treasury"
    assert rejected.rejected_by_user_id == ap.u(APPROVER)
    assert rejected.from_journal_id is None and rejected.to_journal_id is None
    for call in (
        lambda: approve_intercompany(ap.session, ap.u(APPROVER), record.id),
        lambda: reject_intercompany(ap.session, ap.u(APPROVER), record.id, "Rejected twice"),
    ):
        with pytest.raises(DocumentError) as raised:
            call()
        assert (raised.value.code, raised.value.http_status) == ("invalid_status", 409)
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "intercompany")
    ).all()


def test_a_ledger_refusal_on_the_second_journal_leaves_nothing_after_rollback(ap):
    """The borrower's period closes after preparation: the lender's journal was written first, the
    borrower's is refused, and the caller's rollback keeps neither (both journals or neither)."""
    record = _pending(ap)
    gl_world.set_period_status(ap, "MIEG", "Oct 2026", "closed")
    ap.session.commit()
    with pytest.raises(JournalError) as raised:
        approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    assert raised.value.code == "period_not_open"
    ap.session.rollback()
    assert ap.session.get(IntercompanyTransaction, record.id).status == "pending_approval"
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "intercompany")
    ).all()


def test_the_database_refuses_a_preparer_approval(ap):
    record = _pending(ap)
    record.approved_by_user_id = record.prepared_by_user_id
    with pytest.raises(IntegrityError):
        ap.session.flush()
    ap.session.rollback()


def test_a_failed_borrower_side_leaves_no_lender_journal_even_without_a_rollback(ap):
    """The two journals are posted in a savepoint: the caller does not need to roll back."""
    record = _pending(ap)
    gl_world.set_period_status(ap, "MIEG", "Oct 2026", "closed")
    ap.session.commit()
    with pytest.raises(JournalError):
        approve_intercompany(ap.session, ap.u(APPROVER), record.id)
    assert not ap.session.scalars(
        select(JournalHeader).where(JournalHeader.source == "intercompany")
    ).all()
    assert ap.session.get(IntercompanyTransaction, record.id).status == "pending_approval"
