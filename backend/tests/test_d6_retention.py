"""Day 6 P3: retention engine rules (segregation, stale, ambiguity, order, schedule maths) and the
contract extension (AC2). Bar figures come from scenario-C.yaml / day6_demo.yaml at run time."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import ar_world
import pytest
import test_d6_retention_world as cw_
from sqlalchemy import select

from app.engines.ar import (
    create_customer_invoice_draft,
    update_customer_invoice_draft,
)
from app.engines.banking import balance_sheet
from app.engines.errors import DocumentError
from app.engines.projects import retention
from app.engines.treasury import create_contract
from app.engines.treasury.contracts import link_milestone_invoice
from app.models import (
    AuditLog,
    ChartOfAccount,
    Company,
    Contract,
    ContractMilestone,
    FinancialPeriod,
    JournalHeader,
)

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template

PC = "practical_completion"
MGD = "making_good_defects"


def code_of(excinfo) -> str:
    return excinfo.value.code


def prepare(cw, key="retention_release_1", kind=PC, user=cw_.PREPARER, **overrides):
    data = cw_.release_data(cw, key, kind, **overrides)
    row = retention.prepare_retention_release(cw.session, cw.uid(user), data)
    cw.session.commit()
    return row


# --- segregation of duties, stale, ambiguity, refusals -------------------------------------------


def test_approver_must_differ_from_the_preparer_and_nothing_is_posted(aw):
    cw = cw_.build_c_j1_j2(aw)
    row = prepare(cw)
    with pytest.raises(DocumentError) as info:
        retention.approve_retention_release(cw.session, cw.uid(cw_.PREPARER), row.id)
    assert code_of(info) == "segregation_of_duties" and info.value.http_status == 403
    with pytest.raises(DocumentError) as info:
        retention.reject_retention_release(cw.session, cw.uid(cw_.PREPARER), row.id, "my own work")
    assert code_of(info) == "segregation_of_duties"
    cw.session.rollback()
    assert cw.session.get(type(row), row.id).status == "pending_approval"
    assert cw.session.get(type(row), row.id).customer_invoice_id is None


def test_stale_when_held_moves_between_prepare_and_approve(aw):
    cw = cw_.build_c_j1_j2(aw)
    row = prepare(cw)
    # A further application with retention, dated before the certificate, moves the held balance.
    earlier = cw_.days_before(cw.inputs["retention_release_1"]["certificate_date"], 10)
    cw_.standard_invoice(cw, number=None, invoice_date=earlier.isoformat(), gross_minor=100_000)
    with pytest.raises(DocumentError) as info:
        retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id)
    assert code_of(info) == "retention_stale" and info.value.http_status == 409
    assert info.value.extra["held_now_minor"] == row.held_before_minor + 5_000
    cw.session.rollback()
    assert cw.session.get(type(row), row.id).status == "pending_approval"
    # Rejecting frees the certificate type and number; preparing again uses the new held figure.
    retention.reject_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id, "held moved")
    cw.session.commit()
    again = prepare(cw)
    assert again.held_before_minor == row.held_before_minor + 5_000
    approved = retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), again.id)
    assert approved.status == "posted"


def test_two_active_contracts_for_one_customer_and_project_are_ambiguous(aw):
    cw = cw_.build_c_j1_j2(aw)
    second = cw_.register_tiu_contract(cw, contract_number="CT-UK-2026-099")
    for call in (
        lambda: retention.calculate_retention(cw.session, cw.contract.id, cw.reporting_date),
        lambda: retention.retention_schedule(cw.session, second.id, cw.reporting_date),
        lambda: retention.prepare_retention_release(
            cw.session, cw.uid(cw_.PREPARER), cw_.release_data(cw, "retention_release_1", PC)
        ),
    ):
        with pytest.raises(DocumentError) as info:
            call()
        assert code_of(info) == "retention_contract_ambiguous" and info.value.http_status == 409
    company = retention.retention_schedule_for_company(cw.session, aw.mcuk, cw.reporting_date)
    assert all(s.ambiguous for s in company.schedules) and company.held_total_minor == 0
    cw.session.get(Contract, second.id).status = "cancelled"
    cw.session.commit()
    assert (
        retention.calculate_retention(cw.session, cw.contract.id, cw.reporting_date).held_minor
        == cw.figures["retention_held_2026_10_31_minor"]
    )


def test_nothing_held_is_refused(aw):
    cw = cw_.build_c_j1_j2(aw, with_contract=False)
    cw.contract = cw_.register_tiu_contract(cw)
    # Before the invoice nothing is held at the certificate date.
    with pytest.raises(DocumentError) as info:
        retention.prepare_retention_release(
            cw.session,
            cw.uid(cw_.PREPARER),
            cw_.release_data(
                cw,
                "retention_release_1",
                PC,
                certificate_date=cw_.days_before(cw.inputs["invoice"]["gl_date"], 1).isoformat(),
            ),
        )
    assert code_of(info) == "no_retention_held" and info.value.http_status == 409


def test_making_good_defects_before_practical_completion_is_refused(aw):
    cw = cw_.build_c_j1_j2(aw)
    with pytest.raises(DocumentError) as info:
        prepare(cw, "retention_release_2", MGD)
    assert code_of(info) == "making_good_before_practical_completion"
    prepare(cw)  # a PC release that is only pending still does not allow MGD
    with pytest.raises(DocumentError) as info:
        prepare(cw, "retention_release_2", MGD)
    assert code_of(info) == "making_good_before_practical_completion"


def test_duplicate_certificate_type_and_invoice_number_are_refused(aw):
    cw = cw_.build_c_j1_j2(aw)
    prepare(cw)
    with pytest.raises(DocumentError) as info:
        prepare(cw, release_invoice_number="INV-UK-2000", certificate_number="PC-TIU-002")
    assert code_of(info) == "retention_release_exists" and info.value.http_status == 409
    with pytest.raises(DocumentError) as info:
        prepare(cw, "retention_release_2", MGD, release_invoice_number=cw.inputs["invoice"]["id"])
    assert code_of(info) == "number_in_use"  # Day 3 INV series rule: already an invoice
    with pytest.raises(DocumentError) as info:
        prepare(cw, "retention_release_2", MGD, release_invoice_number="UK-1")
    assert code_of(info) == "invalid_number"


def test_a_pending_release_holds_its_invoice_number_until_rejected(aw):
    cw = cw_.build_c_j1_j2(aw)
    row = prepare(cw)
    with pytest.raises(DocumentError) as info:
        prepare(cw, "retention_release_2", MGD, release_invoice_number=row.release_invoice_number)
    assert code_of(info) == "number_in_use"
    retention.reject_retention_release(
        cw.session, cw.uid(cw_.APPROVER), row.id, "wrong certificate"
    )
    cw.session.commit()
    again = prepare(cw)  # the number and the certificate type are free again
    assert again.release_invoice_number == row.release_invoice_number


def test_closed_or_future_period_is_refused_at_approval(aw):
    cw = cw_.build_c_j1_j2(aw)
    future_date = cw.inputs["retention_release_2"]["certificate_date"]  # a period nobody opened
    future = prepare(cw, certificate_date=future_date, release_invoice_number="INV-UK-1301")
    with pytest.raises(DocumentError) as info:
        retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), future.id)
    assert code_of(info) == "period_not_open" and info.value.http_status == 409
    cw.session.rollback()
    row = cw.session.get(type(future), future.id)
    assert row.status == "pending_approval" and row.customer_invoice_id is None
    assert not list(
        cw.session.scalars(
            select(JournalHeader).where(JournalHeader.source_reference == "INV-UK-1301")
        )
    )


def test_reject_needs_a_reason_and_audits(aw):
    cw = cw_.build_c_j1_j2(aw)
    row = prepare(cw)
    with pytest.raises(DocumentError) as info:
        retention.reject_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id, "no")
    assert code_of(info) == "invalid_reason"
    rejected = retention.reject_retention_release(
        cw.session, cw.uid(cw_.APPROVER), row.id, "certificate not countersigned"
    )
    assert rejected.status == "rejected" and rejected.rejected_by_user_id == cw.uid(cw_.APPROVER)
    with pytest.raises(DocumentError) as info:
        retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id)
    assert code_of(info) == "invalid_status"
    assert "project_retention.rejected" in [a.action for a in cw.session.scalars(select(AuditLog))]


# --- generic AR path refuses release invoices -----


def test_generic_draft_and_update_refuse_retention_release_invoices(aw):
    cw = cw_.build_c_j1_j2(aw)
    inputs = cw.inputs
    data = {
        "company_id": aw.mcuk,
        "customer_code": inputs["customer"]["code"],
        "invoice_date": cw_.days_before(
            inputs["retention_release_1"]["certificate_date"], 8
        ).isoformat(),
        "project_code": inputs["project"]["code"],
        "lines": [
            {
                "description": "x",
                "project_code": inputs["project"]["code"],
                "amount_minor": 1000,
            }
        ],
    }
    with pytest.raises(DocumentError) as info:
        create_customer_invoice_draft(
            cw.session, cw.uid(cw_.PREPARER), {**data, "invoice_kind": "retention_release"}
        )
    assert code_of(info) == "invoice_kind_not_allowed"
    ok = create_customer_invoice_draft(
        cw.session, cw.uid(cw_.PREPARER), {**data, "invoice_kind": "standard"}
    )
    assert ok.invoice_kind == "standard"
    with pytest.raises(DocumentError) as info:
        update_customer_invoice_draft(
            cw.session, cw.uid(cw_.PREPARER), ok.id, {**data, "invoice_kind": "retention_release"}
        )
    assert code_of(info) == "invoice_kind_not_allowed"
    row = cw_.prepare_and_approve(cw, cw_.release_data(cw, "retention_release_1", PC))
    with pytest.raises(DocumentError) as info:
        update_customer_invoice_draft(
            cw.session, cw.uid(cw_.PREPARER), row.customer_invoice_id, data
        )
    assert code_of(info) == "retention_release_locked"


# --- schedule maths and dates -----


def test_tranche_one_is_half_up_on_an_odd_held_amount(aw):
    cw = cw_.build_c_j1_j2(aw, with_contract=False)
    cw.contract = cw_.register_tiu_contract(cw)
    # Remove the bar's retention from view by working at a date before C-J1: held is 0 there, so
    # use a clean second customer-less check on the odd amount via a new invoice dated later.
    cert = cw.inputs["retention_release_1"]["certificate_date"]
    cw_.standard_invoice(
        cw, number=None, invoice_date=cw_.days_before(cert, 18).isoformat(), gross_minor=2_000_020
    )
    as_at = cw_.days_before(cert, 17)
    held = retention.calculate_retention(cw.session, cw.contract.id, as_at).held_minor
    assert held == cw.figures["retention_held_2026_10_31_minor"] + 100_001
    assert held % 2 == 1
    schedule = retention.retention_schedule(cw.session, cw.contract.id, as_at)
    t1, t2 = schedule.tranches
    assert t1.amount_minor == (held + 1) // 2  # HALF_UP of x.5 goes up
    assert t1.amount_minor + t2.amount_minor == held
    row = prepare(cw, certificate_date=as_at.isoformat())
    assert row.held_before_minor == held and row.release_minor == (held + 1) // 2


def test_release_share_other_than_half_rounds_half_up(aw):
    cw = cw_.build_c_j1_j2(aw, with_contract=False)
    cw.contract = cw_.register_tiu_contract(cw, retention_release_1_share="33.33")
    held = cw.figures["retention_held_2026_10_31_minor"]
    schedule = retention.retention_schedule(cw.session, cw.contract.id, cw.reporting_date)
    tranche_1 = int((Decimal(held) * Decimal("33.33") / 100).quantize(Decimal(1), ROUND_HALF_UP))
    assert tranche_1 != held // 2  # not the 50% split
    assert schedule.tranches[0].amount_minor == tranche_1
    assert schedule.tranches[1].amount_minor == held - tranche_1


def test_expected_dates_use_expected_completion_then_the_actual_certificate(aw):
    cw = cw_.build_c_j1_j2(aw)
    demo = cw_.tiu_demo()["contract"]
    expected = cw_.to_date(demo["expected_completion_on"])
    schedule = retention.retention_schedule(cw.session, cw.contract.id, cw.reporting_date)
    assert schedule.tranches[0].expected_date == expected
    assert schedule.tranches[1].expected_date == retention.add_months(
        expected, demo["defects_period_months"]
    )
    # Actual PC certificate (a different date from the expected one) moves tranche 2.
    actual_pc = cw_.to_date(cw.inputs["retention_release_1"]["received_date"])  # a later date
    cw_.open_periods(aw, cw_.period_name(actual_pc))
    cw_.prepare_and_approve(
        cw,
        cw_.release_data(
            cw,
            "retention_release_1",
            PC,
            certificate_date=actual_pc.isoformat(),
            release_invoice_number="INV-UK-1300",
        ),
    )
    after = retention.retention_schedule(
        cw.session, cw.contract.id, cw_.month_end(actual_pc.isoformat())
    )
    assert after.tranches[0].certificate_date == actual_pc
    assert after.tranches[1].expected_date == retention.add_months(
        actual_pc, demo["defects_period_months"]
    )
    # As at a date before the certificate, the expected completion date still applies.
    before = retention.retention_schedule(cw.session, cw.contract.id, actual_pc - timedelta(days=1))
    assert before.tranches[0].status == "expected" and before.tranches[0].expected_date == expected
    assert before.held_minor == cw.figures["retention_held_2026_10_31_minor"]


def test_no_expected_completion_date_means_no_date_and_not_due_after_a_year(aw):
    cw = cw_.build_c_j1_j2(aw, with_contract=False)
    cw.contract = cw_.register_tiu_contract(cw, expected_completion_on=None)
    schedule = retention.retention_schedule(cw.session, cw.contract.id, cw.reporting_date)
    for tranche in schedule.tranches:
        assert tranche.expected_date is None and tranche.expected_date_note
    assert schedule.due_after_more_than_one_year_minor == 0
    assert schedule.due_within_one_year_minor == schedule.held_minor


def test_add_months_clamps_to_the_end_of_a_short_month():
    assert retention.add_months(date(2027, 8, 31), 6) == date(2028, 2, 29)
    assert retention.add_months(date(2026, 11, 20), 12) == date(2027, 11, 20)
    assert retention.add_months(date(2026, 11, 20), 0) == date(2026, 11, 20)


def test_foreign_currency_customer_cannot_prepare_or_approve_a_release(aw):
    cw = cw_.build_c_j1_j2(aw)
    cw.customer.currency_code = "EUR"  # GBP contract, EUR customer
    cw.session.flush()
    with pytest.raises(DocumentError) as info:
        prepare(cw)
    assert code_of(info) == "retention_currency_unsupported" and info.value.http_status == 422
    cw.session.rollback()
    row = prepare(cw)  # prepared while the customer was in GBP
    cw.customer.currency_code = "EUR"
    cw.session.flush()
    with pytest.raises(DocumentError) as info:
        retention.approve_retention_release(cw.session, cw.uid(cw_.APPROVER), row.id)
    assert code_of(info) == "retention_currency_unsupported"
    cw.session.rollback()
    assert cw.session.get(type(row), row.id).status == "pending_approval"


def test_foreign_currency_contract_cannot_prepare_a_release(aw):
    cw = cw_.build_c_j1_j2(aw, with_contract=False)
    contract = cw_.register_tiu_contract(cw)
    contract.currency_code = "EUR"
    cw.contract = contract
    with pytest.raises(DocumentError) as info:
        prepare(cw)
    assert code_of(info) == "retention_currency_unsupported"
    cw.session.rollback()


# --- contract extension (AC2) -----


def contract_data(cw, **overrides) -> dict:
    data = {
        "company_id": cw.aw.mcuk,
        "contract_number": "CT-UK-2026-050",
        "customer_id": cw.customer.id,
        "project_id": cw.project.id,
        "title": "Test contract",
        "currency_code": "GBP",
        "contract_value_minor": 1_000_000,
        "signed_on": "2026-10-05",
        "milestones": [
            {
                "code": "M1",
                "description": "first",
                "share_percent": "40.00",
                "amount_minor": 400_000,
            },
            {
                "code": "M2",
                "description": "second",
                "share_percent": "60.00",
                "amount_minor": 600_000,
            },
        ],
    }
    data.update(overrides)
    return data


def make(cw, **overrides) -> Contract:
    contract = create_contract(cw.session, cw.uid(cw_.PREPARER), contract_data(cw, **overrides))
    cw.session.commit()
    return contract


def refused(cw, **overrides) -> str:
    with pytest.raises(DocumentError) as info:
        create_contract(cw.session, cw.uid(cw_.PREPARER), contract_data(cw, **overrides))
    cw.session.rollback()
    return code_of(info)


def test_day_5_caller_gets_day_5_behaviour_and_defaults(aw):
    cw = cw_.CWorld(aw, cw_.bar_c())
    contract = make(cw)
    assert (contract.billing_basis, contract.retention_rate) == ("milestones", "0.00")
    assert (contract.retention_release_1_share, contract.defects_period_months) == ("50.00", 12)
    assert contract.expected_completion_on is None
    milestones = list(
        cw.session.scalars(
            select(ContractMilestone).where(ContractMilestone.contract_id == contract.id)
        )
    )
    assert [m.planned_on for m in milestones] == [None, None]
    assert refused(cw, contract_number="CT-UK-2026-051", milestones=None) == "milestones_required"
    assert refused(cw, contract_number="CT-UK-2026-052", milestones=[]) == "milestones_required"
    bad_shares = contract_data(cw)["milestones"]
    bad_shares[1]["share_percent"] = "50.00"
    assert refused(cw, contract_number="CT-UK-2026-053", milestones=bad_shares) == (
        "milestone_shares_invalid"
    )
    bad_amounts = contract_data(cw)["milestones"]
    bad_amounts[1]["amount_minor"] = 1
    assert refused(cw, contract_number="CT-UK-2026-054", milestones=bad_amounts) == (
        "milestone_amounts_invalid"
    )
    duplicate = contract_data(cw)["milestones"]
    duplicate[1]["code"] = "M1"
    assert refused(cw, contract_number="CT-UK-2026-055", milestones=duplicate) == (
        "milestone_code_duplicate"
    )
    detail = cw.session.scalars(select(AuditLog).where(AuditLog.action == "contract.created")).one()
    assert (
        '"milestones": 2' in detail.detail_json
        and '"contract_number": "CT-UK-2026-050"' in detail.detail_json
    )


def test_applications_basis_allows_no_milestones_but_validates_those_given(aw):
    cw = cw_.CWorld(aw, cw_.bar_c())
    contract = make(cw, billing_basis="applications", milestones=None)
    assert contract.billing_basis == "applications"
    assert (
        cw.session.scalars(
            select(ContractMilestone).where(ContractMilestone.contract_id == contract.id)
        ).first()
        is None
    )
    make(cw, contract_number="CT-UK-2026-051", billing_basis="applications", milestones=[])
    bad = contract_data(cw)["milestones"]
    bad[1]["share_percent"] = "50.00"
    assert refused(
        cw, contract_number="CT-UK-2026-052", billing_basis="applications", milestones=bad
    ) == ("milestone_shares_invalid")
    duplicate = contract_data(cw)["milestones"]
    duplicate[1]["code"] = "M1"
    assert (
        refused(
            cw, contract_number="CT-UK-2026-053", billing_basis="applications", milestones=duplicate
        )
        == "milestone_code_duplicate"
    )
    ok = make(cw, contract_number="CT-UK-2026-054", billing_basis="applications")
    assert (
        len(
            list(
                cw.session.scalars(
                    select(ContractMilestone).where(ContractMilestone.contract_id == ok.id)
                )
            )
        )
        == 2
    )


def test_retention_terms_and_planned_dates_are_validated_and_stored(aw):
    cw = cw_.CWorld(aw, cw_.bar_c())
    milestones = contract_data(cw)["milestones"]
    milestones[0]["planned_on"] = "2026-12-01"
    contract = make(
        cw,
        milestones=milestones,
        retention_rate="7.5",
        retention_release_1_share="60",
        defects_period_months=24,
        expected_completion_on="2027-03-31",
    )
    assert contract.retention_rate == "7.50" and contract.retention_release_1_share == "60.00"
    assert contract.defects_period_months == 24
    assert contract.expected_completion_on == date(2027, 3, 31)
    planned = [m.planned_on for m in retention_milestones(cw, contract)]
    assert planned == [date(2026, 12, 1), None]
    audit = cw.session.scalars(select(AuditLog).where(AuditLog.action == "contract.created")).one()
    assert '"retention_rate": "7.50"' in audit.detail_json

    n = iter(range(60, 99))

    def number() -> str:
        return f"CT-UK-2026-0{next(n)}"

    assert refused(cw, contract_number=number(), billing_basis="stages") == "invalid_billing_basis"
    for bad in ("20.01", "-1", "abc", "5.555", 5.0, True):
        assert (
            refused(cw, contract_number=number(), retention_rate=bad) == "invalid_retention_rate"
        ), bad
    for bad in ("0", "0.00", "100", "100.00", "x", 50.0):
        assert refused(cw, contract_number=number(), retention_release_1_share=bad) == (
            "invalid_release_share"
        ), bad
    for bad in (-1, 61, 12.0, "12", True):
        assert refused(cw, contract_number=number(), defects_period_months=bad) == (
            "invalid_defects_period"
        ), bad
    assert (
        refused(cw, contract_number=number(), expected_completion_on="31/03/2027") == "invalid_date"
    )
    bad_planned = contract_data(cw)["milestones"]
    bad_planned[0]["planned_on"] = "soon"
    assert refused(cw, contract_number=number(), milestones=bad_planned) == "invalid_date"
    edge = make(
        cw,
        contract_number=number(),
        retention_rate="20",
        retention_release_1_share="99.99",
        defects_period_months=0,
    )
    assert (edge.retention_rate, edge.retention_release_1_share, edge.defects_period_months) == (
        "20.00",
        "99.99",
        0,
    )
    zero = make(cw, contract_number=number(), retention_rate="0")
    assert zero.retention_rate == "0.00"


def retention_milestones(cw, contract):
    return list(
        cw.session.scalars(
            select(ContractMilestone)
            .where(ContractMilestone.contract_id == contract.id)
            .order_by(ContractMilestone.id)
        )
    )


# --- release invoices elsewhere ---------------------------------------------------------------


def test_a_release_invoice_cannot_be_linked_to_a_milestone(aw):
    cw = cw_.build_c_j1_j2(aw)
    row = cw_.prepare_and_approve(cw, cw_.release_data(cw, "retention_release_1", PC))
    release = cw_.release_invoice(cw, row)
    other = make(
        cw,
        contract_number="CT-UK-2026-060",
        contract_value_minor=release.gross_minor,
        milestones=[
            {
                "code": "M1",
                "description": "only",
                "share_percent": "100.00",
                "amount_minor": release.gross_minor,
            }
        ],
    )
    (milestone,) = retention_milestones(cw, other)
    with pytest.raises(DocumentError) as info:
        link_milestone_invoice(cw.session, cw.uid(cw_.PREPARER), other.id, milestone.id, release.id)
    assert code_of(info) == "invoice_kind_not_linkable"


def _gl_and_subledger_1110(cw, as_at):
    company = cw.session.get(Company, cw.aw.mcuk)
    account = cw.session.scalars(select(ChartOfAccount).where(ChartOfAccount.code == "1110")).one()
    period = cw.session.scalars(
        select(FinancialPeriod).where(
            FinancialPeriod.company_id == company.id,
            FinancialPeriod.start_date <= as_at,
            FinancialPeriod.end_date >= as_at,
        )
    ).one()
    support = balance_sheet.account_support(cw.session, company, account, period)
    return support["gl_balance_minor"], support["supporting_balance_minor"], support


def test_balance_sheet_1110_reconciles_after_a_release(aw):
    cw = cw_.build_c_j1_j2(aw)
    held = cw.figures["retention_held_2026_10_31_minor"]
    gl, sub, support = _gl_and_subledger_1110(cw, cw.reporting_date)
    assert (gl, sub, support["difference_minor"]) == (held, held, 0)
    cw_.prepare_and_approve(cw, cw_.release_data(cw, "retention_release_1", PC))
    gl, sub, support = _gl_and_subledger_1110(cw, cw.after_release_1)
    assert gl == sub == cw.figures["retention_held_after_release_1_minor"]
    assert support["difference_minor"] == 0
    # The earlier period still shows the original retention on both sides.
    gl, sub, support = _gl_and_subledger_1110(cw, cw.reporting_date)
    assert (gl, sub, support["difference_minor"]) == (held, held, 0)
