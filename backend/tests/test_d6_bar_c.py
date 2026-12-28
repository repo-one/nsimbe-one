"""Day 6 bar item C (customer retention release) at engine level, from scenario-C.yaml.

C-J1 and C-J2 are built through the Day 3 AR engine in an isolated database (re-read, never
re-posted in a shared DB). The TIU contract carries the non-bar demo terms from
`fixtures/day6_demo.yaml`. Then: the disclosure at the reporting date, C-J3 (release 1 through the
retention
engine), and, in THIS isolated DB only, the periods of C-J4, C-J5 and C-J6 are opened with the test
helper and C-J4, C-J5, C-J6 are posted. Every figure comes from the YAML at run time.
"""

import ar_world
import test_d6_retention_world as cw_
from ar_world import assert_journal_matches_bar, journal_lines, ledger_balance
from sqlalchemy import select

from app.engines.ar import calculate_debtor_ageing, generate_customer_statement
from app.engines.projects import retention
from app.models import AuditLog, JournalHeader, JournalLine

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template


def _journal(cw, journal_id):
    return cw.session.get(JournalHeader, journal_id)


def test_c_j1_and_c_j2_are_unchanged_by_the_day_6_changes(aw):
    cw = cw_.build_c_j1_j2(aw)
    journal = _journal(cw, cw.invoice.journal_id)
    assert_journal_matches_bar(cw.session, journal, cw_.journal_of(cw.c, "C-J1"))
    assert cw.invoice.invoice_kind == "standard"
    lines = journal_lines(cw.session, journal.id)
    assert [line.account_id for line in lines][2] != lines[1].account_id  # 4000 on line 3


def test_disclosure_at_the_reporting_date_comes_from_the_bar(aw):
    cw = cw_.build_c_j1_j2(aw)
    figures, inputs = cw.figures, cw.inputs
    as_at = cw.reporting_date
    position = retention.calculate_retention(cw.session, cw.contract.id, as_at)
    assert position.held_minor == figures["retention_held_2026_10_31_minor"]
    assert position.customer_code == inputs["customer"]["code"]
    assert position.project_code == inputs["project"]["code"]
    (entry,) = position.entries  # traceable: the C-J1 retention line
    assert entry.journal_id == cw.invoice.journal_id and entry.debit_minor == position.held_minor

    schedule = retention.retention_schedule(cw.session, cw.contract.id, as_at)
    assert schedule.held_minor == figures["retention_held_2026_10_31_minor"]
    assert schedule.due_after_more_than_one_year_minor == figures["release_2_2027_11_22_minor"]
    t1, t2 = schedule.tranches
    assert (t1.status, t2.status) == ("expected", "expected")
    assert t1.amount_minor == figures["release_1_2026_11_20_minor"]
    assert t2.amount_minor == figures["release_2_2027_11_22_minor"]
    assert not t1.due_after_more_than_one_year and t2.due_after_more_than_one_year
    assert t1.expected_date == cw_.to_date(cw_.tiu_demo()["contract"]["expected_completion_on"])
    # Release 2 falls after reporting date + 1 year; so does the bar's own release-2 date.
    assert t2.expected_date > schedule.one_year_after_as_at
    assert cw_.to_date(inputs["retention_release_2"]["certificate_date"]) > (
        schedule.one_year_after_as_at
    )
    assert schedule.entries == position.entries

    company = retention.retention_schedule_for_company(cw.session, aw.mcuk, as_at)
    assert company.held_total_minor == figures["retention_held_2026_10_31_minor"]
    assert company.due_after_more_than_one_year_minor == figures["release_2_2027_11_22_minor"]
    assert [s.contract_number for s in company.schedules] == [inputs["project"]["contract"]]


def test_c_j3_release_1_matches_the_bar_line_by_line(aw):
    cw = cw_.build_c_j1_j2(aw)
    figures, inputs = cw.figures, cw.inputs
    block = inputs["retention_release_1"]
    data = cw_.release_data(cw, "retention_release_1", "practical_completion")
    row = retention.prepare_retention_release(cw.session, cw.uid(cw_.PREPARER), data)
    assert row.status == "pending_approval" and row.customer_invoice_id is None
    assert row.held_before_minor == figures["retention_held_2026_10_31_minor"]
    assert row.release_minor == figures["release_1_2026_11_20_minor"]
    cw.session.commit()
    # Nothing is posted until approval: held is unchanged.
    as_at = cw_.to_date(block["certificate_date"])
    assert (
        retention.calculate_retention(cw.session, cw.contract.id, as_at).held_minor
        == figures["retention_held_2026_10_31_minor"]
    )

    row = retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id)
    cw.session.commit()
    assert row.status == "posted" and row.approved_by_user_id == cw.uid(cw_.APPROVER)
    invoice = cw_.release_invoice(cw, row)
    assert invoice.invoice_number == block["release_invoice"]
    assert invoice.invoice_kind == "retention_release" and invoice.status == "approved"
    assert invoice.invoice_date == as_at == row.certificate_date
    assert row.certificate_number == block["certificate"]
    assert (invoice.gross_minor, invoice.retention_minor, invoice.amount_due_minor) == (
        figures["release_1_2026_11_20_minor"],
        0,
        figures["release_1_2026_11_20_minor"],
    )

    journal = _journal(cw, invoice.journal_id)
    assert journal.source == "ar_invoice" and journal.source_reference == block["release_invoice"]
    assert_journal_matches_bar(cw.session, journal, cw_.journal_of(cw.c, "C-J3"))
    lines = journal_lines(cw.session, journal.id)
    assert [line.reference for line in lines] == [block["release_invoice"]] * 2
    assert journal.prepared_by_user_id == cw.uid(cw_.PREPARER)
    assert journal.approved_by_user_id == cw.uid(cw_.APPROVER)

    held_after = retention.calculate_retention(cw.session, cw.contract.id, as_at).held_minor
    assert held_after == figures["retention_held_after_release_1_minor"]
    code = inputs["customer"]["code"]
    assert (
        ledger_balance(cw.session, aw.mcuk, "1110", counterparty=code, up_to=as_at)
        == (figures["retention_held_after_release_1_minor"])
    )
    # C-J1/C-J2 unchanged and the reporting date still discloses the original retention.
    assert (
        retention.calculate_retention(cw.session, cw.contract.id, cw.reporting_date)
    ).held_minor == figures["retention_held_2026_10_31_minor"]
    actions = [
        a.action
        for a in cw.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "project_retention")
            .order_by(AuditLog.id)
        )
    ]
    assert actions == [
        "project_retention.prepared",
        "project_retention.approved",
        "project_retention.posted",
    ]


def test_ar_reports_treat_the_release_invoice_as_a_debtor_that_reduces_retention(aw):
    cw = cw_.build_c_j1_j2(aw)
    figures, inputs = cw.figures, cw.inputs
    row = cw_.prepare_and_approve(
        cw, cw_.release_data(cw, "retention_release_1", "practical_completion")
    )
    invoice = cw_.release_invoice(cw, row)
    as_at = cw.after_release_1
    code = inputs["customer"]["code"]
    ageing = calculate_debtor_ageing(cw.session, aw.mcuk, as_at)
    (customer_row,) = [c for c in ageing.customers if c.customer_code == code]
    assert [r.invoice_number for r in customer_row.rows] == [invoice.invoice_number]
    assert customer_row.outstanding_minor == figures["release_1_2026_11_20_minor"]
    assert customer_row.retention_held_minor == figures["retention_held_after_release_1_minor"]
    assert ageing.retention_held_functional_minor == figures["retention_held_after_release_1_minor"]
    assert (
        ledger_balance(cw.session, aw.mcuk, "1100", counterparty=code, up_to=as_at)
        == (figures["release_1_2026_11_20_minor"])
    )
    statement = generate_customer_statement(
        cw.session, cw.customer.id, cw.reporting_date.replace(day=1), as_at
    )
    assert statement.closing_balance_minor == figures["release_1_2026_11_20_minor"]
    assert statement.retention_held_minor == figures["retention_held_after_release_1_minor"]
    # No revenue: nothing was credited to 4000 by the release.
    assert (
        ledger_balance(cw.session, aw.mcuk, "4000", up_to=as_at)
        == -cw.inputs["invoice"]["gross_value_minor"]
    )


def test_c_j4_to_c_j6_and_the_second_release_match_the_bar(aw):
    cw = cw_.build_c_j1_j2(aw)
    cw_.open_periods(aw, *cw.future_period_names)  # in THIS isolated database only (D2)
    figures, inputs = cw.figures, cw.inputs
    one, two = inputs["retention_release_1"], inputs["retention_release_2"]

    row1 = cw_.prepare_and_approve(
        cw, cw_.release_data(cw, "retention_release_1", "practical_completion")
    )
    invoice1 = cw_.release_invoice(cw, row1)
    receipt1 = cw_.receive(
        cw, invoice1, one["received_date"], figures["release_1_2026_11_20_minor"], "RELEASE 1"
    )
    j4 = _journal(cw, receipt1.journal_id)
    assert receipt1.status == "approved" and j4.source == "ar_receipt"
    assert_journal_matches_bar(cw.session, j4, cw_.journal_of(cw.c, "C-J4"))
    assert journal_lines(cw.session, j4.id)[1].reference == one["release_invoice"]

    schedule = retention.retention_schedule(cw.session, cw.contract.id, cw.after_receipt_1)
    t1, t2 = schedule.tranches
    assert t1.status == "released" and t1.invoice_number == one["release_invoice"]
    assert t1.certificate_number == one["certificate"]
    assert t1.journal_id == invoice1.journal_id
    assert (t1.receipt_status, t1.received_minor) == (
        "received",
        figures["release_1_2026_11_20_minor"],
    )
    assert [r.receipt_number for r in t1.receipts] == [receipt1.receipt_number]
    assert (
        t2.status == "expected"
        and t2.amount_minor == figures["retention_held_after_release_1_minor"]
    )

    # Release 2: the remaining retention on the second certificate.
    row2 = cw_.prepare_and_approve(
        cw, cw_.release_data(cw, "retention_release_2", "making_good_defects")
    )
    assert row2.held_before_minor == figures["retention_held_after_release_1_minor"]
    assert row2.release_minor == figures["release_2_2027_11_22_minor"]
    invoice2 = cw_.release_invoice(cw, row2)
    assert invoice2.invoice_number == two["release_invoice"]
    j5 = _journal(cw, invoice2.journal_id)
    assert j5.source == "ar_invoice" and j5.source_reference == two["release_invoice"]
    assert_journal_matches_bar(cw.session, j5, cw_.journal_of(cw.c, "C-J5"))
    assert [line.reference for line in journal_lines(cw.session, j5.id)] == [
        two["release_invoice"]
    ] * 2
    certificate_date = cw_.to_date(two["certificate_date"])
    assert (
        retention.calculate_retention(cw.session, cw.contract.id, certificate_date).held_minor
        == (figures["retention_held_after_release_2_minor"])
    )

    receipt2 = cw_.receive(
        cw, invoice2, two["received_date"], figures["release_2_2027_11_22_minor"], "RELEASE 2"
    )
    j6 = _journal(cw, receipt2.journal_id)
    assert_journal_matches_bar(cw.session, j6, cw_.journal_of(cw.c, "C-J6"))
    assert journal_lines(cw.session, j6.id)[1].reference == two["release_invoice"]

    assert (
        cw_.cash_received_for(cw, [cw.invoice, invoice1, invoice2])
        == (figures["total_cash_received_for_invoice_minor"])
    )
    final = retention.retention_schedule(cw.session, cw.contract.id, cw.after_receipt_2)
    assert final.held_minor == figures["retention_held_after_release_2_minor"] == 0
    assert [t.status for t in final.tranches] == ["released", "released"]
    assert [t.receipt_status for t in final.tranches] == ["received", "received"]
    assert final.due_after_more_than_one_year_minor == 0
    assert [t.invoice_number for t in final.tranches] == [
        one["release_invoice"],
        two["release_invoice"],
    ]
    # Every journal still balances and C-J1/C-J2 are unchanged.
    for header in cw.session.scalars(select(JournalHeader)):
        lines = list(
            cw.session.scalars(select(JournalLine).where(JournalLine.journal_id == header.id))
        )
        assert sum(x.functional_amount_minor for x in lines if x.side == "Dr") == sum(
            x.functional_amount_minor for x in lines if x.side == "Cr"
        )
    assert_journal_matches_bar(
        cw.session, _journal(cw, cw.invoice.journal_id), cw_.journal_of(cw.c, "C-J1")
    )
