"""Day 5 P1 ledger: the FX / treasury journal sources and their propose -> approve -> post workflow.

`propose_subledger_journal` writes a numbered `pending_approval` journal with its preparer and no
ledger entries; `approve_and_post_subledger_journal` needs a different user, an open period and a
journal that still validates; `reject_subledger_journal` rejects with a reason. The GL manual
workflow refuses these journals (409 `subledger_journal`). The revaluation journal is E-J1,
built from `scenario-E.yaml` at run time (no bar figure is copied into this file).
"""

from datetime import date
from pathlib import Path

import gl_world
import pytest
import yaml
from gl_world import set_period_status
from sqlalchemy import func, select

from app.engines.ledger import service
from app.engines.ledger.service import JournalError
from app.engines.ledger.subledger import (
    FX_TREASURY_SOURCES,
    SubledgerLine,
    approve_and_post_subledger_journal,
    post_subledger_journal,
    propose_subledger_journal,
    reject_subledger_journal,
)
from app.models import (
    AuditLog,
    ChartOfAccount,
    Customer,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Supplier,
)

world_template = gl_world.world_template
world = gl_world.world

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"


# --- E-J1 from the bar -----------------------------------------------------------------------


def _scenario_e() -> dict:
    return yaml.safe_load((BAR / "scenario-E.yaml").read_text(encoding="utf-8"))


def _e_j1() -> dict:
    (journal,) = [j for j in _scenario_e()["expected"]["journals"] if j["id"] == "E-J1"]
    return journal


def _e_line(expected: dict) -> SubledgerLine:
    dims = expected["dimensions"]
    kind = next((k for k in ("customer", "supplier") if k in dims), None)
    return SubledgerLine(
        account_code=expected["account"],
        side=expected["side"],
        currency_code=expected["txn_currency"],
        transaction_amount_minor=expected["txn_amount_minor"],
        exchange_rate=expected["rate"],
        functional_amount_minor=expected["functional_amount_minor"],
        counterparty_type=kind,
        counterparty_code=dims[kind] if kind else None,
        reference=dims.get("invoice"),
    )


def _e_lines() -> list[SubledgerLine]:
    return [_e_line(line) for line in _e_j1()["lines"]]


def _add_e_counterparties(world) -> None:
    """The customer and supplier codes the E-J1 dimensions name (master data of MCUK)."""
    session = world.session
    for line in _e_j1()["lines"]:
        dims = line["dimensions"]
        if "customer" in dims:
            session.add(
                Customer(
                    company_id=world.mcuk,
                    code=dims["customer"],
                    name="E-J1 test customer",
                    country_code="NL",
                    currency_code="EUR",
                    payment_terms_days=30,
                )
            )
        if "supplier" in dims:
            session.add(
                Supplier(
                    company_id=world.mcuk,
                    code=dims["supplier"],
                    name="E-J1 test supplier",
                    country_code="DE",
                    currency_code="EUR",
                    payment_terms_days=30,
                    supplier_type="materials",
                )
            )
    session.flush()


def _propose_e_j1(world, **overrides):
    _add_e_counterparties(world)
    kwargs = {
        "company_id": world.mcuk,
        "source": "fx_revaluation",
        "source_reference": "FXR-UK-2026-10-01",
        "gl_date": date.fromisoformat(_e_j1()["gl_date"]),
        "description": _e_j1()["description"],
        "lines": _e_lines(),
        "prepared_by_user_id": world.preparer,
    }
    kwargs.update(overrides)
    journal = propose_subledger_journal(world.session, **kwargs)
    world.session.commit()
    return journal


def simple_lines(amount: int = 1000) -> list[SubledgerLine]:
    return [
        SubledgerLine("1010", "Dr", "GBP", amount, "1.0000"),
        SubledgerLine("4000", "Cr", "GBP", amount, "1.0000"),
    ]


def propose_simple(world, source="fx_conversion", reference="FXT-UK-2026-0001", **overrides):
    kwargs = {
        "company_id": world.mcuk,
        "source": source,
        "source_reference": reference,
        "gl_date": date(2026, 10, 15),
        "description": "Test FX or treasury journal",
        "lines": simple_lines(),
        "prepared_by_user_id": world.preparer,
    }
    kwargs.update(overrides)
    journal = propose_subledger_journal(world.session, **kwargs)
    world.session.commit()
    return journal


def _lines_of(world, journal_id):
    return list(
        world.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


def _entries(world, journal_id) -> int:
    return world.session.scalar(
        select(func.count()).select_from(LedgerEntry).where(LedgerEntry.journal_id == journal_id)
    )


def _count(world, model) -> int:
    return world.session.scalar(select(func.count()).select_from(model))


# --- propose ---------------------------------------------------------------------------------


def test_the_new_sources_are_registered_with_their_series():
    assert FX_TREASURY_SOURCES == ("fx_revaluation", "fx_conversion", "intercompany")


def test_an_e_j1_shaped_revaluation_is_proposed_pending_with_its_preparer_and_no_entries(world):
    expected = _e_j1()
    journal = _propose_e_j1(world)

    assert journal.source == "fx_revaluation" and journal.status == "pending_approval"
    assert journal.journal_number == "FX-UK-2026-10-0001"
    assert journal.gl_date == date.fromisoformat(expected["gl_date"])
    assert journal.prepared_by_user_id == world.preparer
    assert journal.approved_by_user_id is None and journal.posted_by_user_id is None
    assert journal.total_debit_minor == expected["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == expected["totals"]["cr_functional_minor"]
    assert _entries(world, journal.id) == 0

    lines = _lines_of(world, journal.id)
    assert len(lines) == len(expected["lines"])  # no rounding-residue line is added
    accounts = {a.id: a.code for a in world.session.scalars(select(ChartOfAccount))}
    for stored, want in zip(lines, expected["lines"], strict=True):
        assert stored.line_number == want["line"]
        assert accounts[stored.account_id] == want["account"]
        assert (stored.side, stored.currency_code) == (want["side"], want["txn_currency"])
        assert stored.transaction_amount_minor == want["txn_amount_minor"]
        assert stored.exchange_rate == want["rate"]
        assert stored.functional_amount_minor == want["functional_amount_minor"]
        dims = want["dimensions"]
        assert stored.reference == dims.get("invoice")
        counterparty = dims.get("customer") or dims.get("supplier")
        assert stored.counterparty_code == counterparty
    audit = world.session.scalars(
        select(AuditLog).where(
            AuditLog.entity_id == str(journal.id), AuditLog.entity_type == "journal"
        )
    ).all()
    assert [row.action for row in audit] == ["journal.created"]


def test_a_functional_currency_line_with_transaction_zero_is_still_refused(world):
    expected = _e_j1()
    bad = _e_lines()
    gbp_index = next(i for i, line in enumerate(expected["lines"]) if line["txn_currency"] == "GBP")
    bad[gbp_index] = SubledgerLine(
        bad[gbp_index].account_code,
        bad[gbp_index].side,
        "GBP",
        0,
        "1.0000",
        functional_amount_minor=expected["lines"][gbp_index]["functional_amount_minor"],
    )
    _add_e_counterparties(world)
    before = _count(world, JournalHeader)
    with pytest.raises(JournalError) as caught:
        propose_subledger_journal(
            world.session,
            company_id=world.mcuk,
            source="fx_revaluation",
            source_reference="FXR-UK-2026-10-01",
            gl_date=date.fromisoformat(expected["gl_date"]),
            description="GBP line with transaction 0",
            lines=bad,
            prepared_by_user_id=world.preparer,
        )
    assert (caught.value.code, caught.value.http_status) == ("invalid_amount", 422)
    assert _count(world, JournalHeader) == before


def test_a_revaluation_line_without_a_functional_amount_is_refused(world):
    lines = _e_lines()
    lines[0] = SubledgerLine(
        lines[0].account_code, lines[0].side, lines[0].currency_code, 0, lines[0].exchange_rate
    )
    _add_e_counterparties(world)
    with pytest.raises(JournalError) as caught:
        propose_subledger_journal(
            world.session,
            company_id=world.mcuk,
            source="fx_revaluation",
            source_reference="FXR-UK-2026-10-01",
            gl_date=date.fromisoformat(_e_j1()["gl_date"]),
            description="x",
            lines=lines,
            prepared_by_user_id=world.preparer,
        )
    assert caught.value.code == "invalid_amount"


def test_an_unbalanced_proposal_is_refused_and_saves_nothing(world):
    before = (_count(world, JournalHeader), _count(world, JournalLine))
    lines = simple_lines()
    lines[1] = SubledgerLine("4000", "Cr", "GBP", 999, "1.0000")
    with pytest.raises(JournalError) as caught:
        propose_simple(world, lines=lines)
    assert (caught.value.code, caught.value.http_status) == ("journal_invalid", 422)
    assert any(r["code"] == "unbalanced" for r in caught.value.extra["reasons"])
    assert (_count(world, JournalHeader), _count(world, JournalLine)) == before


def test_a_proposal_in_a_closed_period_is_period_not_open(world):
    set_period_status(world, "MCUK", "Oct 2026", "closed")
    with pytest.raises(JournalError) as caught:
        propose_simple(world, gl_date=date(2026, 10, 15))
    assert (caught.value.code, caught.value.http_status) == ("period_not_open", 409)


@pytest.mark.parametrize("source", ["manual", "opening_balance", "ap_invoice", "bank_charges", ""])
def test_propose_accepts_only_the_three_fx_treasury_sources(world, source):
    with pytest.raises(JournalError) as caught:
        propose_simple(world, source=source)
    assert (caught.value.code, caught.value.http_status) == ("invalid_source", 422)


def test_the_preparer_must_exist(world):
    with pytest.raises(JournalError) as caught:
        propose_simple(world, prepared_by_user_id=99999)
    assert caught.value.code == "unknown_user"


# --- series numbering -------------------------------------------------------------------------


def test_fx_conversion_and_fx_revaluation_share_the_fx_series_and_intercompany_has_ic(world):
    first = propose_simple(world, "fx_conversion", "FXT-UK-2026-0001")
    second = propose_simple(world, "fx_revaluation", "FXR-UK-2026-10-01")
    third = propose_simple(world, "fx_conversion", "FXT-UK-2026-0002")
    ic = propose_simple(world, "intercompany", "IC-2026-0001")
    assert [first.journal_number, second.journal_number, third.journal_number] == [
        "FX-UK-2026-10-0001",
        "FX-UK-2026-10-0002",
        "FX-UK-2026-10-0003",
    ]
    assert ic.journal_number == "IC-UK-2026-10-0001"


def test_numbering_is_per_company_and_calendar_month(world):
    propose_simple(world, "fx_conversion", "FXT-UK-2026-0001")
    november = propose_simple(world, "fx_conversion", "FXT-UK-2026-0002", gl_date=date(2026, 11, 3))
    other_company = propose_simple(
        world,
        "fx_conversion",
        "FXT-EU-2026-0001",
        company_id=world.company_ids["MIEG"],
        lines=[
            SubledgerLine("1010", "Dr", "GBP", 500, "1.0000"),
            SubledgerLine("4000", "Cr", "GBP", 500, "1.0000"),
        ],
    )
    assert november.journal_number == "FX-UK-2026-11-0001"
    assert other_company.journal_number == "FX-EU-2026-10-0001"


@pytest.mark.parametrize(
    ("source", "prefix"), [("fx_conversion", "FX-UK-2026-10-"), ("intercompany", "IC-UK-2026-10-")]
)
def test_post_subledger_journal_posts_conversions_and_intercompany_in_one_step(
    world, source, prefix
):
    journal = post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source=source,
        source_reference="REC-1",
        gl_date=date(2026, 10, 20),
        description="One-step posting",
        lines=simple_lines(),
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.poster,
    )
    assert journal.status == "posted" and journal.journal_number == prefix + "0001"
    assert _entries(world, journal.id) == 2


def test_post_subledger_journal_never_posts_a_revaluation_in_one_step(world):
    with pytest.raises(JournalError) as caught:
        post_subledger_journal(
            world.session,
            company_id=world.mcuk,
            source="fx_revaluation",
            source_reference="FXR-UK-2026-10-01",
            gl_date=date(2026, 10, 20),
            description="x",
            lines=simple_lines(),
            prepared_by_user_id=world.preparer,
            approved_by_user_id=world.approver,
            posted_by_user_id=world.poster,
        )
    assert caught.value.code == "invalid_source"


# --- approve and post ---------------------------------------------------------------------------


def test_a_second_user_approves_and_posts_e_j1_unchanged(world):
    expected = _e_j1()
    journal = _propose_e_j1(world)
    before = [
        (
            row.line_number,
            row.account_id,
            row.side,
            row.transaction_amount_minor,
            row.functional_amount_minor,
        )
        for row in _lines_of(world, journal.id)
    ]

    posted = approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    world.session.commit()

    assert posted.status == "posted"
    assert posted.approved_by_user_id == world.approver == posted.posted_by_user_id
    assert posted.prepared_by_user_id == world.preparer
    assert [
        (
            row.line_number,
            row.account_id,
            row.side,
            row.transaction_amount_minor,
            row.functional_amount_minor,
        )
        for row in _lines_of(world, journal.id)
    ] == before
    entries = list(
        world.session.scalars(
            select(LedgerEntry).where(LedgerEntry.journal_id == journal.id).order_by(LedgerEntry.id)
        )
    )
    assert len(entries) == len(expected["lines"])
    assert sum(e.debit_minor for e in entries) == expected["totals"]["dr_functional_minor"]
    assert sum(e.credit_minor for e in entries) == expected["totals"]["cr_functional_minor"]
    # The revaluation lines carry transaction 0 in EUR; the 7200 lines carry GBP at 1.0000.
    for entry, want in zip(entries, expected["lines"], strict=True):
        assert entry.transaction_currency_code == want["txn_currency"]
        assert entry.transaction_amount_minor == want["txn_amount_minor"]
        assert entry.gl_date == date.fromisoformat(expected["gl_date"])
    actions = [
        row.action
        for row in world.session.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == str(journal.id), AuditLog.entity_type == "journal"
            )
        )
    ]
    assert actions == ["journal.created", "journal.approved", "journal.posted"]


def test_the_preparer_cannot_approve_their_own_proposal(world):
    journal = _propose_e_j1(world)
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, journal.id, world.preparer)
    assert (caught.value.code, caught.value.http_status) == ("segregation_of_duties", 403)
    world.session.rollback()
    journal = world.session.get(JournalHeader, journal.id)
    assert journal.status == "pending_approval" and _entries(world, journal.id) == 0


def test_an_unknown_approver_is_refused(world):
    journal = propose_simple(world)
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, journal.id, 99999)
    assert caught.value.code == "unknown_user"


def test_approval_refuses_when_the_period_is_no_longer_open_and_nothing_changes(world):
    journal = propose_simple(world)
    set_period_status(world, "MCUK", "Oct 2026", "closed")
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    assert (caught.value.code, caught.value.http_status) == ("period_not_open", 409)
    world.session.rollback()
    journal = world.session.get(JournalHeader, journal.id)
    assert journal.status == "pending_approval" and _entries(world, journal.id) == 0


def test_approval_revalidates_and_a_failure_leaves_the_journal_pending(world):
    journal = propose_simple(world)
    account = world.session.scalars(
        select(ChartOfAccount).where(ChartOfAccount.code == "4000")
    ).one()
    account.is_active = False
    world.session.commit()
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    assert (caught.value.code, caught.value.http_status) == ("journal_invalid", 422)
    assert caught.value.extra["reasons"][0]["code"] == "account_inactive"
    assert not caught.value.state_changed
    world.session.rollback()
    journal = world.session.get(JournalHeader, journal.id)
    assert journal.status == "pending_approval"


def test_only_a_pending_journal_can_be_approved_or_rejected(world):
    journal = propose_simple(world)
    approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    world.session.commit()
    for call in (
        lambda: approve_and_post_subledger_journal(world.session, journal.id, world.poster),
        lambda: reject_subledger_journal(world.session, journal.id, world.poster, "too late"),
    ):
        with pytest.raises(JournalError) as caught:
            call()
        assert (caught.value.code, caught.value.http_status) == ("invalid_status", 409)


def test_the_workflow_refuses_journals_of_other_sources_and_unknown_ids(world):
    manual = service.create_draft(world.session, world.preparer, gl_world.journal_input(world))
    world.session.commit()
    for journal_id, call in (
        (manual.id, approve_and_post_subledger_journal),
        (manual.id, reject_subledger_journal),
    ):
        args = (world.session, journal_id, world.approver)
        with pytest.raises(JournalError) as caught:
            call(*args, "no reason") if call is reject_subledger_journal else call(*args)
        assert (caught.value.code, caught.value.http_status) == ("invalid_source", 422)
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, 99999, world.approver)
    assert (caught.value.code, caught.value.http_status) == ("not_found", 404)


# --- reject ----------------------------------------------------------------------------------


def test_a_second_user_rejects_with_a_reason_and_the_journal_is_final(world):
    journal = propose_simple(world)
    rejected = reject_subledger_journal(
        world.session, journal.id, world.approver, "Wrong rate used"
    )
    world.session.commit()
    assert rejected.status == "rejected"
    assert (
        rejected.rejected_by_user_id == world.approver and rejected.rejection_source == "approver"
    )
    assert "Wrong rate used" in rejected.rejection_reasons_json
    assert _entries(world, journal.id) == 0
    with pytest.raises(JournalError) as caught:
        approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    assert caught.value.code == "invalid_status"


def test_the_preparer_cannot_reject_and_a_reason_is_required(world):
    journal = propose_simple(world)
    with pytest.raises(JournalError) as caught:
        reject_subledger_journal(world.session, journal.id, world.preparer, "Withdrawn")
    assert (caught.value.code, caught.value.http_status) == ("segregation_of_duties", 403)
    for reason in ("", "  ", "ab", "x" * 501, None):
        with pytest.raises(JournalError) as caught:
            reject_subledger_journal(world.session, journal.id, world.approver, reason)
        assert (caught.value.code, caught.value.http_status) == ("invalid_reason", 422)
    world.session.rollback()
    assert world.session.get(JournalHeader, journal.id).status == "pending_approval"


# --- the GL manual workflow refuses these journals ---------------------------------------------


@pytest.mark.parametrize("source", FX_TREASURY_SOURCES)
def test_the_gl_workflow_refuses_pending_fx_treasury_journals(world, source):
    journal = propose_simple(world, source=source, reference="DOC-1")
    for call in (
        lambda: service.approve(world.session, world.approver, journal.id),
        lambda: service.reject(world.session, world.approver, journal.id, "no thanks"),
        lambda: service.post(world.session, world.poster, journal.id),
        lambda: service.submit(world.session, world.preparer, journal.id),
    ):
        with pytest.raises(JournalError) as caught:
            call()
        assert (caught.value.code, caught.value.http_status) == ("subledger_journal", 409)
        assert caught.value.extra["source"] == source
    world.session.rollback()
    assert world.session.get(JournalHeader, journal.id).status == "pending_approval"


@pytest.mark.parametrize("source", ["fx_conversion", "intercompany"])
def test_a_posted_fx_treasury_journal_cannot_be_reversed_through_the_gl(world, source):
    journal = propose_simple(world, source=source, reference="DOC-2")
    approve_and_post_subledger_journal(world.session, journal.id, world.approver)
    world.session.commit()
    with pytest.raises(JournalError) as caught:
        service.create_reversal(
            world.session, world.approver, journal.id, date(2026, 10, 31), "Mistake"
        )
    assert (caught.value.code, caught.value.http_status) == ("subledger_journal", 409)


def test_the_manual_workflow_is_unchanged_for_manual_journals(world):
    draft = service.create_draft(world.session, world.preparer, gl_world.journal_input(world))
    service.submit(world.session, world.preparer, draft.id)
    service.approve(world.session, world.approver, draft.id)
    posted = service.post(world.session, world.poster, draft.id)
    assert posted.status == "posted" and posted.journal_number.startswith("MJ-UK-2026-11-")
