"""Actual cost, billing, cost report, portfolio and nulls (Day 6 AC4, AC5, AC9, AC10, AC13)."""

from datetime import date

import ap_world
import gl_world
import project_world as pw_
import pytest
from sqlalchemy import select

from app.database.base import utc_now
from app.engines.ar import create_customer_invoice_draft
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.engines.projects import actuals, billing, margin
from app.engines.projects.categories import category_for_account
from app.models import ChartOfAccount, JournalHeader, JournalLine, LedgerEntry

world_template = gl_world.world_template
ap_template = ap_world.ap_template
ap = ap_world.ap

AS_AT = date(2026, 10, 31)


@pytest.fixture
def pw(ap):
    return pw_.make_pw(ap)


def _post(pw, lines, gl_date=date(2026, 10, 15), journal_type="accrual"):
    journal = service.create_draft(
        pw.session,
        pw.u("hannah.doyle"),
        JournalInput(
            company_id=pw.mcuk,
            journal_type=journal_type,
            gl_date=gl_date,
            description="Test cost",
            lines=lines,
        ),
    )
    service.submit(pw.session, pw.u("hannah.doyle"), journal.id)
    service.approve(pw.session, pw.u("richard.ashworth"), journal.id)
    service.post(pw.session, pw.u("james.holloway"), journal.id)
    return journal


def _cost(pw, account, amount, **kw):
    return _post(
        pw,
        [
            LineInput(account, "Dr", amount, project_code="BTH"),
            LineInput("2160", "Cr", amount),
        ],
        **kw,
    )


def _actual(pw, as_at=AS_AT):
    return actuals.calculate_project_actuals(pw.session, pw.project_id(), as_at)


def test_every_cost_account_maps_to_its_category(pw):
    codes = pw.session.scalars(
        select(ChartOfAccount.code).where(
            ChartOfAccount.account_type.in_(("cost_of_sales", "expense"))
        )
    ).all()
    assert {"5100", "5200", "6000", "6300"} <= set(codes)
    expected = {
        "5100": "materials",
        "5200": "subcontract",
        "6000": "labour",
        "6010": "labour",
        "6020": "labour",
        "6100": "labour",
        "6110": "labour",
        "6300": "plant_and_preliminaries",
        "6700": "plant_and_preliminaries",
        "6800": "plant_and_preliminaries",
    }
    for code in codes:
        assert category_for_account(code) == expected.get(code, "other"), code
    posted = [code for code in expected if code in codes]
    for code in posted:
        _cost(pw, code, 100)
    result = _actual(pw)
    assert result["total_minor"] == 100 * len(posted)
    for category in ("materials", "subcontract", "labour", "plant_and_preliminaries"):
        count = sum(1 for code in posted if expected[code] == category)
        assert result["by_category"][category] == 100 * count, category
    assert result["by_category"]["other"] == 0


def test_other_category_for_unmapped_cost_accounts(pw):
    unmapped = pw.session.scalars(
        select(ChartOfAccount.code).where(
            ChartOfAccount.account_type.in_(("cost_of_sales", "expense")),
            ChartOfAccount.code.not_in(
                ["5100", "5200", "6000", "6010", "6020", "6100", "6110", "6300", "6700", "6800"]
            ),
            ChartOfAccount.control_type.is_(None),
        )
    ).first()
    assert unmapped is not None
    _cost(pw, unmapped, 12345)
    result = _actual(pw)
    assert result["by_category"]["other"] == 12345
    assert result["lines"][0]["account_code"] == unmapped


def test_ledger_actuals_are_only_posted_dated_to_as_at_and_the_project(pw):
    _cost(pw, "5100", 1000, gl_date=date(2026, 10, 10))
    _cost(pw, "5100", 2000, gl_date=date(2026, 11, 3))
    # a pending (unposted) journal and another project's cost are not BTH actuals
    pending = service.create_draft(
        pw.session,
        pw.u("hannah.doyle"),
        JournalInput(
            company_id=pw.mcuk,
            journal_type="accrual",
            gl_date=date(2026, 10, 12),
            description="Unposted",
            lines=[
                LineInput("5100", "Dr", 5000, project_code="BTH"),
                LineInput("2160", "Cr", 5000),
            ],
        ),
    )
    service.submit(pw.session, pw.u("hannah.doyle"), pending.id)
    _post(
        pw,
        [LineInput("5100", "Dr", 7000, project_code="LCT"), LineInput("2160", "Cr", 7000)],
    )
    assert _actual(pw)["total_minor"] == 1000
    assert _actual(pw, date(2026, 11, 3))["total_minor"] == 3000
    assert _actual(pw, date(2026, 10, 9))["total_minor"] == 0
    first = _actual(pw)["lines"][0]
    assert first["source"] == "ledger" and first["journal_number"].startswith("MJ-")


def test_reversal_nets_in_actuals(pw):
    journal = _cost(pw, "5200", 9000, gl_date=date(2026, 10, 10))
    reversal = service.create_reversal(
        pw.session, pw.u("hannah.doyle"), journal.id, date(2026, 10, 20), "Posted in error"
    )
    service.approve(pw.session, pw.u("richard.ashworth"), reversal.id)
    service.post(pw.session, pw.u("james.holloway"), reversal.id)
    result = _actual(pw)
    assert result["total_minor"] == 0
    assert result["by_category"]["subcontract"] == 0
    assert [line["amount_minor"] for line in result["lines"]] == [9000, -9000]
    # before the reversal date the cost still stands
    assert _actual(pw, date(2026, 10, 19))["total_minor"] == 9000


def test_finance_accounts_are_never_project_cost(pw):
    finance = pw.session.scalars(
        select(ChartOfAccount.code).where(ChartOfAccount.code == "7100")
    ).one()
    _post(
        pw,
        [
            LineInput(finance, "Dr", 4000, project_code="BTH"),
            LineInput("2160", "Cr", 4000),
        ],
    )
    entry = pw.session.scalars(
        select(LedgerEntry).where(LedgerEntry.project_id == pw.project_id())
    ).one()
    assert entry.debit_minor == 4000  # carries the project, still not project cost
    assert _actual(pw)["total_minor"] == 0


def test_take_on_and_ledger_add_and_sum_to_the_total(pw):
    pw_.create_take_on(pw)
    _cost(pw, "5100", 555)
    result = _actual(pw)
    assert result["take_on_minor"] == pw_.f_inputs()["actual_cost_to_date_minor"]
    assert result["ledger_minor"] == 555
    assert result["total_minor"] == result["take_on_minor"] + result["ledger_minor"]
    assert sum(line["amount_minor"] for line in result["lines"]) == result["total_minor"]
    assert result["by_category"]["materials"] == pw_.costs_by_category()["materials"] + 555


def test_billing_counts_standard_approved_invoices_up_to_as_at(pw):
    pw_.bill_through_ar(pw, 500_000, on=date(2026, 10, 9))
    pw_.bill_through_ar(pw, 300_000, on=date(2026, 11, 5))
    create_customer_invoice_draft(  # a draft is not billing
        pw.session,
        pw.u("emma.whitfield"),
        {
            "company_id": pw.mcuk,
            "customer_code": pw_.f_inputs()["project"]["customer_code"],
            "invoice_date": date(2026, 10, 12),
            "project_code": "BTH",
            "lines": [{"description": "draft", "project_code": "BTH", "amount_minor": 99}],
        },
    )
    bill = billing.calculate_project_billing(pw.session, pw.project_id(), AS_AT)
    assert bill["billed_minor"] == 500_000 == bill["invoiced_minor"]
    assert bill["ledger_revenue_minor"] == 500_000
    assert [line["invoice_number"] for line in bill["lines"]][0].startswith("INV-UK-")
    later = billing.calculate_project_billing(pw.session, pw.project_id(), date(2026, 11, 5))
    assert later["billed_minor"] == 800_000


def test_revenue_lines_trace_ledger_revenue_to_the_ledger(pw):
    pw_.bill_through_ar(pw, 500_000, on=date(2026, 10, 9))
    pw_.bill_through_ar(pw, 300_000, on=date(2026, 11, 5))
    bill = billing.calculate_project_billing(pw.session, pw.project_id(), date(2026, 11, 5))
    lines = bill["revenue_lines"]
    assert [line["amount_minor"] for line in lines] == [500_000, 300_000]
    assert bill["ledger_revenue_minor"] == sum(line["amount_minor"] for line in lines) == 800_000
    assert [line["gl_date"] for line in lines] == [date(2026, 10, 9), date(2026, 11, 5)]
    for line in lines:
        header = pw.session.get(JournalHeader, line["journal_id"])
        entry = pw.session.scalars(
            select(LedgerEntry).where(
                LedgerEntry.journal_id == header.id, LedgerEntry.project_id == pw.project_id()
            )
        ).one()
        assert line["journal_number"] == header.journal_number
        assert line["gl_date"] == header.gl_date == entry.gl_date
        assert line["account_code"] == "4000" and line["account_name"]
        assert line["amount_minor"] == entry.credit_minor - entry.debit_minor
        journal_line = pw.session.get(JournalLine, entry.journal_line_id)
        assert line["line_number"] == journal_line.line_number
        assert line["description"] == journal_line.description
    # a revenue entry dated after as_at is excluded from the lines and the sum
    earlier = billing.calculate_project_billing(pw.session, pw.project_id(), date(2026, 10, 31))
    assert [line["amount_minor"] for line in earlier["revenue_lines"]] == [500_000]
    assert earlier["ledger_revenue_minor"] == 500_000
    before_any = billing.calculate_project_billing(pw.session, pw.project_id(), date(2026, 10, 8))
    assert before_any["revenue_lines"] == [] and before_any["ledger_revenue_minor"] == 0


def test_a_project_with_no_ledger_revenue_has_no_revenue_lines(pw):
    other = billing.calculate_project_billing(pw.session, pw.project_id("TIU"), AS_AT)
    assert other["revenue_lines"] == [] and other["ledger_revenue_minor"] == 0


def test_retention_release_invoices_are_not_billing(pw):
    from app.models import Customer, CustomerInvoice, CustomerInvoiceLine

    customer = pw.session.scalars(
        select(Customer).where(Customer.code == pw_.f_inputs()["project"]["customer_code"])
    ).one()
    account = pw.session.scalars(
        select(ChartOfAccount.id).where(ChartOfAccount.code == "1110")
    ).first()
    invoice = CustomerInvoice(
        company_id=pw.mcuk,
        invoice_number="INV-UK-9001",
        invoice_kind="retention_release",
        customer_id=customer.id,
        project_id=pw.project_id(),
        invoice_date=date(2026, 10, 9),
        due_date=date(2026, 10, 9),
        currency_code="GBP",
        exchange_rate="1.0000",
        gross_minor=500_000,
        amount_due_minor=500_000,
        functional_gross_minor=500_000,
        functional_amount_due_minor=500_000,
        status="draft",
        prepared_by_user_id=pw.u("emma.whitfield"),
    )
    pw.session.add(invoice)
    pw.session.flush()
    pw.session.add(
        CustomerInvoiceLine(
            customer_invoice_id=invoice.id,
            line_number=1,
            description="Retention release",
            account_id=account or pw.session.scalars(select(ChartOfAccount.id)).first(),
            project_id=pw.project_id(),
            amount_minor=500_000,
            functional_amount_minor=500_000,
        )
    )
    pw.session.flush()
    stand_in = _post(  # any posted journal: the check needs an approved invoice to have one
        pw, [LineInput("5100", "Dr", 1, project_code="LCT"), LineInput("2160", "Cr", 1)]
    )
    invoice.status = "approved"
    invoice.approved_by_user_id = pw.u("james.holloway")
    invoice.approved_at = utc_now()
    invoice.journal_id = stand_in.id
    pw.session.flush()
    standard = pw_.bill_through_ar(pw, 200_000, on=date(2026, 10, 10))
    bill = billing.calculate_project_billing(pw.session, pw.project_id(), AS_AT)
    assert bill["billed_minor"] == 200_000
    assert [line["invoice_id"] for line in bill["lines"]] == [standard.id]


def test_division_by_zero_gives_null_with_reason_not_zero(pw):
    summary = margin.project_finance_summary(pw.session, pw.project_id("TIU"), AS_AT)
    figures, reasons = summary["figures"], summary["reasons"]
    assert figures["contract_value_minor"] == 0
    for key in (
        "original_margin_pct",
        "revised_margin_pct",
        "forecast_overrun_pct_of_budget_pct",
        "margin_erosion_pp",
        "percent_complete_cost_to_cost_pct",
        "earned_revenue_to_date_minor",
        "earned_margin_to_date_minor",
        "contract_asset_under_billed_minor",
    ):
        assert figures[key] is None, key
        assert reasons[key], key
    assert figures["overrun_flag"] is False
    assert summary["contract_position"] is None
    assert any("No approved original budget" in flag for flag in summary["flags"])
    assert any("No approved forecast" in flag for flag in summary["flags"])


def test_cost_report_matches_the_summary_per_category(pw):
    pw_.build_f_take_on_path(pw)
    report = margin.cost_report(pw.session, pw.project_id(), pw_.reporting_date())
    summary = margin.project_finance_summary(pw.session, pw.project_id(), pw_.reporting_date())
    rows = {row["category"]: row for row in report["rows"]}
    assert set(rows) == {
        "materials",
        "subcontract",
        "labour",
        "plant_and_preliminaries",
        "other",
        "contingency",
    }
    bud = pw_.demo()["bth"]["budget_lines"]
    for category, row in rows.items():
        assert row["original_budget_minor"] == bud.get(category, 0)
        assert (
            row["eac_minor"]
            == row["actual_minor"] + row["committed_minor"] + row["uncommitted_minor"]
        )
        assert row["variance_minor"] == row["eac_minor"] - row["current_budget_minor"]
    totals = report["totals"]
    assert totals["eac_minor"] == sum(r["eac_minor"] for r in report["rows"])
    assert totals["eac_minor"] == summary["figures"]["revised_estimated_total_cost_eac_minor"]
    assert totals["actual_minor"] == sum(r["actual_minor"] for r in report["rows"])
    assert totals["variance_minor"] == totals["eac_minor"] - totals["current_budget_minor"]
    assert summary["eac_by_category"] == {c: rows[c]["eac_minor"] for c in rows}


def test_portfolio_lists_every_company_project_with_the_bth_figures(pw):
    pw_.build_f_take_on_path(pw)
    result = margin.portfolio(pw.session, pw.mcuk, pw_.reporting_date())
    assert result["total"] == len(result["items"]) >= 2
    assert result["currency_code"] == "GBP"
    codes = [row["project_code"] for row in result["items"]]
    assert codes == sorted(codes)
    bth = next(row for row in result["items"] if row["project_code"] == "BTH")
    figures = pw_.f_figures()
    assert bth["contract_value_minor"] == figures["contract_value_minor"]
    assert bth["actual_cost_to_date_minor"] == figures["actual_cost_to_date_minor"]
    assert bth["open_commitments_minor"] == figures["open_commitments_minor"]
    assert (
        bth["revised_estimated_total_cost_eac_minor"]
        == figures["revised_estimated_total_cost_eac_minor"]
    )
    assert bth["revised_margin_pct"] == figures["revised_margin_pct"]
    assert bth["overrun_flag"] is True
    tiu = next(row for row in result["items"] if row["project_code"] == "TIU")
    assert tiu["revised_margin_pct"] is None and tiu["overrun_flag"] is False
