"""Day 3 piece P0: `post_subledger_journal`, the sub-ledger posting entry point.

The bar journals A-J1, A-J2, B-J1, B-J2, C-J1 and C-J2 are posted from inputs read out of the
frozen bar YAML at run time (docs/financial-rules/bar, never edited) and every line, rate,
functional amount, dimension and total is compared with the YAML's expected journal. No bar
figure is copied into this file. `bank_ref` dimensions belong to Day 4 and are not asserted.
"""

import json
from datetime import date
from pathlib import Path

import gl_world  # noqa: E402
import pytest
import yaml
from gl_world import line, set_period_status
from sqlalchemy import func, select, text

from app.engines.ledger import service
from app.engines.ledger.service import JournalError, JournalInput
from app.engines.ledger.subledger import (
    RESIDUE_DESCRIPTION,
    SUBLEDGER_SOURCES,
    SubledgerLine,
    post_subledger_journal,
)
from app.models import AuditLog, JournalHeader, JournalLine, JournalSequence, LedgerEntry, Project

world_template = gl_world.world_template
world = gl_world.world

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"


# --- reading the bar -----------------------------------------------------------------------


def _scenario(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


def _expected(scenario: dict, journal_id: str) -> dict:
    (journal,) = [j for j in scenario["expected"]["journals"] if j["id"] == journal_id]
    return journal


def _source_reference(scenario: dict, journal_id: str) -> str:
    inputs = scenario["inputs"]
    return {
        "A-J1": lambda: inputs["supplier_invoice"]["id"],
        "A-J2": lambda: inputs["payment"]["id"],
        "B-J1": lambda: inputs["payable_document"]["id"],
        "B-J2": lambda: inputs["payment"]["id"],
        "C-J1": lambda: inputs["invoice"]["id"],
        "C-J2": lambda: "RCT-UK-0001",  # the bar names no receipt number; the app issues one
    }[journal_id]()


COUNTERPARTY_DIMENSIONS = ("supplier", "contractor", "customer")


def _bar_line(expected_line: dict) -> SubledgerLine:
    """The document's input for one journal line: everything except the functional amount."""
    dims = expected_line["dimensions"]
    counterparty = next((kind for kind in COUNTERPARTY_DIMENSIONS if kind in dims), None)
    return SubledgerLine(
        account_code=expected_line["account"],
        side=expected_line["side"],
        currency_code=expected_line["txn_currency"],
        transaction_amount_minor=expected_line["txn_amount_minor"],
        exchange_rate=expected_line["rate"],
        project_code=dims.get("project"),
        counterparty_type=counterparty,
        counterparty_code=dims[counterparty] if counterparty else None,
        reference=dims.get("invoice"),  # `bank_ref` is Day 4's and is deliberately not mapped
    )


def _post_bar_journal(world, scenario, journal_id, source):
    expected = _expected(scenario, journal_id)
    journal = post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source=source,
        source_reference=_source_reference(scenario, journal_id),
        gl_date=date.fromisoformat(expected["gl_date"]),
        description=expected["description"],
        lines=[_bar_line(expected_line) for expected_line in expected["lines"]],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.poster,
    )
    world.session.commit()
    return journal, expected


def _lines_of(world, journal_id):
    return list(
        world.session.scalars(
            select(JournalLine)
            .where(JournalLine.journal_id == journal_id)
            .order_by(JournalLine.line_number)
        )
    )


def _assert_matches_the_bar(world, journal, expected, source, number_prefix):
    session = world.session
    assert journal.status == "posted" == expected["status"].lower()
    assert journal.gl_date == date.fromisoformat(expected["gl_date"])
    assert journal.source == source
    assert journal.journal_number.startswith(number_prefix)
    assert journal.currency_code == "GBP"
    assert journal.total_debit_minor == expected["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == expected["totals"]["cr_functional_minor"]

    lines = _lines_of(world, journal.id)
    assert len(lines) == len(expected["lines"])  # no rounding residue line in a bar journal
    projects = dict(session.execute(select(Project.id, Project.code)).all())
    for actual, bar in zip(lines, expected["lines"], strict=True):
        label = f"{expected['id']} line {bar['line']}"
        assert actual.line_number == bar["line"], label
        assert session.get(service.ChartOfAccount, actual.account_id).code == bar["account"], label
        assert actual.side == bar["side"], label
        assert actual.currency_code == bar["txn_currency"], label
        assert actual.transaction_amount_minor == bar["txn_amount_minor"], label
        assert actual.exchange_rate == bar["rate"], label
        assert actual.functional_amount_minor == bar["functional_amount_minor"], label
        dims = bar["dimensions"]
        assert projects.get(actual.project_id) == dims.get("project"), label
        counterparty = next((kind for kind in COUNTERPARTY_DIMENSIONS if kind in dims), None)
        assert actual.counterparty_type == counterparty, label
        assert actual.counterparty_code == (dims[counterparty] if counterparty else None), label
        assert actual.reference == dims.get("invoice"), label

    entries = list(
        session.scalars(
            select(LedgerEntry).where(LedgerEntry.journal_id == journal.id).order_by(LedgerEntry.id)
        )
    )
    assert len(entries) == len(lines)
    for entry, actual in zip(entries, lines, strict=True):
        assert entry.debit_minor == (actual.functional_amount_minor if actual.side == "Dr" else 0)
        assert entry.credit_minor == (actual.functional_amount_minor if actual.side == "Cr" else 0)
        assert entry.counterparty_type == actual.counterparty_type
        assert entry.counterparty_code == actual.counterparty_code
        assert entry.gl_date == journal.gl_date and entry.journal_line_id == actual.id


# --- the bar journals ----------------------------------------------------------------------


def test_bar_scenario_a_posts_a_j1_and_a_j2_exactly(world):
    scenario = _scenario("A")
    j1, e1 = _post_bar_journal(world, scenario, "A-J1", "ap_invoice")
    _assert_matches_the_bar(world, j1, e1, "ap_invoice", "AP-UK-2026-10-")
    j2, e2 = _post_bar_journal(world, scenario, "A-J2", "ap_payment")
    _assert_matches_the_bar(world, j2, e2, "ap_payment", "AP-UK-2026-10-")
    assert (j1.journal_number, j2.journal_number) == ("AP-UK-2026-10-0001", "AP-UK-2026-10-0002")
    assert (j1.source_reference, j2.source_reference) == (
        scenario["inputs"]["supplier_invoice"]["id"],
        scenario["inputs"]["payment"]["id"],
    )
    # The figures the table in the Day 3 plan names, read from the ledger.
    figures = scenario["expected"]["figures"]
    session = world.session
    assert (
        session.scalar(
            select(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor))
            .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
            .join(Project, Project.id == LedgerEntry.project_id)
            .where(service.ChartOfAccount.code == "5100", Project.code == "LCT")
        )
        == figures["project_lct_materials_cost_minor"]
    )
    assert (
        session.scalar(
            select(func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor))
            .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
            .where(
                service.ChartOfAccount.code == "2100",
                LedgerEntry.counterparty_code == scenario["inputs"]["supplier"]["code"],
            )
        )
        == figures["supplier_balance_after_payment_minor"]
    )
    realised_fx = session.scalar(
        select(func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor))
        .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
        .where(service.ChartOfAccount.code == "7100")
    )
    assert realised_fx == figures["realised_fx_minor"]


def test_bar_scenario_b_posts_b_j1_and_b_j2_exactly(world):
    scenario = _scenario("B")
    j1, e1 = _post_bar_journal(world, scenario, "B-J1", "ap_invoice")
    _assert_matches_the_bar(world, j1, e1, "ap_invoice", "AP-UK-2026-10-")
    j2, e2 = _post_bar_journal(world, scenario, "B-J2", "ap_payment")
    _assert_matches_the_bar(world, j2, e2, "ap_payment", "AP-UK-2026-10-")
    assert {line.counterparty_type for line in _lines_of(world, j1.id)} == {None, "contractor"}
    figures = scenario["expected"]["figures"]
    session = world.session
    assert (
        session.scalar(
            select(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor))
            .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
            .join(Project, Project.id == LedgerEntry.project_id)
            .where(service.ChartOfAccount.code == "5200", Project.code == "LCT")
        )
        == figures["project_lct_subcontractor_cost_minor"]
    )
    assert (
        session.scalar(
            select(func.sum(LedgerEntry.credit_minor - LedgerEntry.debit_minor))
            .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
            .where(
                service.ChartOfAccount.code == "2100",
                LedgerEntry.counterparty_code == scenario["inputs"]["contractor"]["code"],
            )
        )
        == figures["contractor_balance_after_payment_minor"]
    )


def test_bar_scenario_c_posts_c_j1_and_c_j2_exactly(world):
    scenario = _scenario("C")
    j1, e1 = _post_bar_journal(world, scenario, "C-J1", "ar_invoice")
    _assert_matches_the_bar(world, j1, e1, "ar_invoice", "AR-UK-2026-10-")
    j2, e2 = _post_bar_journal(world, scenario, "C-J2", "ar_receipt")
    _assert_matches_the_bar(world, j2, e2, "ar_receipt", "AR-UK-2026-10-")
    assert (j1.journal_number, j2.journal_number) == ("AR-UK-2026-10-0001", "AR-UK-2026-10-0002")
    figures = scenario["expected"]["figures"]
    session = world.session

    def balance(code):
        return session.scalar(
            select(func.sum(LedgerEntry.debit_minor - LedgerEntry.credit_minor))
            .join(service.ChartOfAccount, service.ChartOfAccount.id == LedgerEntry.account_id)
            .where(
                service.ChartOfAccount.code == code,
                LedgerEntry.counterparty_code == scenario["inputs"]["customer"]["code"],
            )
        )

    assert balance("1100") == figures["trade_debtor_inv_uk_1195_after_receipt_minor"]
    assert balance("1110") == figures["retention_held_2026_10_31_minor"]
    invoice_line = _lines_of(world, j2.id)[1]
    assert invoice_line.reference == scenario["inputs"]["invoice"]["id"]


# --- audit rows, states, transaction ownership ---------------------------------------------


def _audit_rows(world, journal_id):
    return list(
        world.session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "journal", AuditLog.entity_id == str(journal_id))
            .order_by(AuditLog.id)
        )
    )


def test_three_audit_rows_name_the_actors_and_carry_source_and_reference(world):
    journal, _ = _post_bar_journal(world, _scenario("A"), "A-J1", "ap_invoice")
    rows = _audit_rows(world, journal.id)
    assert [row.action for row in rows] == [
        "journal.created",
        "journal.approved",
        "journal.posted",
    ]
    assert [row.actor_user_id for row in rows] == [world.preparer, world.approver, world.poster]
    for row in rows:
        detail = json.loads(row.detail_json)
        assert detail["source"] == "ap_invoice"
        assert detail["source_reference"] == journal.source_reference
        assert row.company_id == world.mcuk
    assert json.loads(rows[2].detail_json)["journal_number"] == journal.journal_number


def test_the_journal_walks_the_real_states_and_records_who_and_when(world):
    journal, _ = _post_bar_journal(world, _scenario("A"), "A-J1", "ap_invoice")
    assert journal.prepared_by_user_id == world.preparer
    assert journal.approved_by_user_id == world.approver
    assert journal.posted_by_user_id == world.poster
    assert journal.submitted_at and journal.approved_at and journal.posted_at
    assert journal.prepared_at <= journal.submitted_at <= journal.approved_at <= journal.posted_at
    assert journal.journal_type == "standard" and journal.reference is None


def test_the_entry_point_never_commits(world):
    _post_bar_journal_uncommitted(world)
    world.session.rollback()
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == 0
    assert world.session.scalar(select(func.count()).select_from(LedgerEntry)) == 0
    assert world.session.scalar(select(func.count()).select_from(JournalSequence)) == 0


def _post_bar_journal_uncommitted(world):
    expected = _expected(_scenario("A"), "A-J1")
    return post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source="ap_invoice",
        source_reference="RB-TEST-1",
        gl_date=date.fromisoformat(expected["gl_date"]),
        description="Supplier invoice RB-TEST-1",
        lines=[_bar_line(expected_line) for expected_line in expected["lines"]],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.poster,
    )


# --- numbering -----------------------------------------------------------------------------


def _simple_lines(source: str, amount: int = 1000) -> list[SubledgerLine]:
    if source.startswith("ap_"):
        return [
            SubledgerLine("5100", "Dr", "GBP", amount, "1.0000", project_code="LCT"),
            SubledgerLine(
                "2100",
                "Cr",
                "GBP",
                amount,
                "1.0000",
                counterparty_type="supplier",
                counterparty_code="SUP-UK-TEST",
            ),
        ]
    return [
        SubledgerLine(
            "1100",
            "Dr",
            "GBP",
            amount,
            "1.0000",
            counterparty_type="customer",
            counterparty_code="CUS-UK-TEST",
        ),
        SubledgerLine("4000", "Cr", "GBP", amount, "1.0000", project_code="TIU"),
    ]


def _post(world, source="ap_invoice", *, gl_date=date(2026, 10, 12), lines=None, **overrides):
    arguments = {
        "company_id": world.mcuk,
        "source": source,
        "source_reference": f"DOC-{source}",
        "gl_date": gl_date,
        "description": f"Test {source}",
        "lines": lines if lines is not None else _simple_lines(source or "ap_invoice"),
        "prepared_by_user_id": world.preparer,
        "approved_by_user_id": world.approver,
        "posted_by_user_id": world.poster,
    }
    arguments.update(overrides)
    return post_subledger_journal(world.session, **arguments)


def test_ap_sources_share_the_ap_series_and_ar_sources_the_ar_series(world):
    numbers = [
        _post(world, "ap_invoice").journal_number,
        _post(world, "ap_credit_note").journal_number,
        _post(world, "ap_payment").journal_number,
        _post(world, "ar_invoice").journal_number,
        _post(world, "ar_receipt").journal_number,
        _post(world, "ap_invoice").journal_number,
    ]
    assert numbers == [
        "AP-UK-2026-10-0001",
        "AP-UK-2026-10-0002",
        "AP-UK-2026-10-0003",
        "AR-UK-2026-10-0001",
        "AR-UK-2026-10-0002",
        "AP-UK-2026-10-0004",
    ]


def test_numbers_restart_each_calendar_month_of_the_gl_date_and_mj_is_independent(world):
    october = _post(world, gl_date=date(2026, 10, 30)).journal_number
    november = _post(world, gl_date=date(2026, 11, 2)).journal_number
    manual = service.create_draft(
        world.session,
        world.preparer,
        gl_world.journal_input(world, gl_date=date(2026, 10, 12)),
    )
    service.submit(world.session, world.preparer, manual.id)
    assert (october, november) == ("AP-UK-2026-10-0001", "AP-UK-2026-11-0001")
    assert manual.journal_number == "MJ-UK-2026-10-0001"
    assert world.session.scalar(
        select(JournalHeader.source).where(JournalHeader.id == manual.id)
    ) == ("manual")
    assert manual.source_reference is None


def test_the_entity_prefix_comes_from_the_company(world):
    eur_lines = [
        SubledgerLine("5100", "Dr", "EUR", 1000, "1.0000"),
        SubledgerLine(
            "2100",
            "Cr",
            "EUR",
            1000,
            "1.0000",
            counterparty_type="supplier",
            counterparty_code="SUP-IE-TEST",
        ),
    ]
    journal = _post(
        world,
        company_id=world.company_ids["MIEG"],
        lines=eur_lines,
        gl_date=date(2026, 11, 3),
    )
    assert journal.journal_number == "AP-EU-2026-11-0001"
    assert journal.currency_code == "EUR"


# --- refusals: nothing is saved ------------------------------------------------------------


def _assert_nothing_saved(world):
    session = world.session
    for model in (JournalHeader, JournalLine, LedgerEntry, JournalSequence, AuditLog):
        assert session.scalar(select(func.count()).select_from(model)) == 0, model.__name__
    session.rollback()
    for model in (JournalHeader, JournalLine, LedgerEntry, JournalSequence, AuditLog):
        assert session.scalar(select(func.count()).select_from(model)) == 0, model.__name__


def test_the_approver_must_exist_and_differ_from_the_preparer(world):
    with pytest.raises(JournalError) as same:
        _post(world, approved_by_user_id=world.preparer)
    assert (same.value.code, same.value.http_status) == ("segregation_of_duties", 403)
    with pytest.raises(JournalError) as missing:
        _post(world, approved_by_user_id=None)
    assert (missing.value.code, missing.value.http_status) == ("segregation_of_duties", 403)
    _assert_nothing_saved(world)


def test_the_poster_may_be_the_preparer(world):
    journal = _post(world, posted_by_user_id=world.preparer)
    assert journal.status == "posted" and journal.posted_by_user_id == world.preparer


@pytest.mark.parametrize("status", ["closed", "future"])
def test_a_period_that_is_not_open_is_409_period_not_open(world, status):
    set_period_status(world, "MCUK", "Oct 2026", status)
    world.session.commit()
    with pytest.raises(JournalError) as caught:
        _post(world)
    assert (caught.value.code, caught.value.http_status) == ("period_not_open", 409)
    assert caught.value.extra["reasons"][0]["code"] in ("period_closed", "period_future")
    assert not caught.value.state_changed
    _assert_nothing_saved(world)


def test_a_gl_date_outside_every_period_is_422_period_not_found(world):
    with pytest.raises(JournalError) as caught:
        _post(world, gl_date=date(2030, 1, 1))
    assert (caught.value.code, caught.value.http_status) == ("period_not_found", 422)
    _assert_nothing_saved(world)


@pytest.mark.parametrize("source", ["manual", "opening_balance", "bank_import", "", None])
def test_only_the_sub_ledger_sources_are_accepted(world, source):
    with pytest.raises(JournalError) as caught:
        _post(world, source)
    assert (caught.value.code, caught.value.http_status) == ("invalid_source", 422)
    _assert_nothing_saved(world)
    assert set(SUBLEDGER_SOURCES) == {
        "ap_invoice",
        "ap_credit_note",
        "ap_payment",
        "ar_invoice",
        "ar_receipt",
        "bank_charges",
        "bank_suspense",
        "suspense_clearance",
        "fx_revaluation",
        "fx_conversion",
        "intercompany",
        "payroll",
        "expense_claim",
        "expense_reimbursement",
    }


@pytest.mark.parametrize("reference", ["", "   ", "x" * 51, None])
def test_a_source_reference_is_required(world, reference):
    with pytest.raises(JournalError) as caught:
        _post(world, source_reference=reference)
    assert caught.value.code == "invalid_source_reference"
    _assert_nothing_saved(world)


def _invalid(world, lines, *codes):
    with pytest.raises(JournalError) as caught:
        _post(world, lines=lines)
    error = caught.value
    assert (error.code, error.http_status) == ("journal_invalid", 422)
    assert not error.state_changed
    reasons = [reason["code"] for reason in error.extra["reasons"]]
    for code in codes:
        assert code in reasons, reasons
    _assert_nothing_saved(world)
    return error


def test_an_unbalanced_journal_is_journal_invalid_with_the_imbalance(world):
    error = _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "GBP", 1000, "1.0000"),
            SubledgerLine("2160", "Cr", "GBP", 900, "1.0000"),
        ],
        "unbalanced",
    )
    assert error.extra["imbalance_minor"] == 100


def test_a_wrong_functional_amount_is_a_conversion_mismatch(world):
    _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "EUR", 1000, "0.8650", functional_amount_minor=870),
            SubledgerLine("2160", "Cr", "EUR", 1000, "0.8650", functional_amount_minor=870),
        ],
        "conversion_mismatch",
    )


def test_a_control_account_line_needs_the_right_counterparty(world):
    _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "GBP", 1000, "1.0000"),
            SubledgerLine("2100", "Cr", "GBP", 1000, "1.0000"),
        ],
        "counterparty_required",
    )
    _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "GBP", 1000, "1.0000"),
            SubledgerLine(
                "2100",
                "Cr",
                "GBP",
                1000,
                "1.0000",
                counterparty_type="customer",
                counterparty_code="CUS-UK-TEST",
            ),
        ],
        "counterparty_type_mismatch",
    )


def test_a_functional_currency_line_must_carry_the_unit_rate(world):
    _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "GBP", 1000, "1.2000", functional_amount_minor=1200),
            SubledgerLine("2160", "Cr", "GBP", 1000, "1.0000"),
        ],
        "conversion_mismatch",
    )


def test_every_reason_is_reported_not_just_the_first(world):
    error = _invalid(
        world,
        [
            SubledgerLine("5100", "Dr", "GBP", 1000, "1.0000"),
            SubledgerLine("2100", "Cr", "GBP", 900, "1.0000"),
        ],
        "unbalanced",
        "counterparty_required",
    )
    assert len(error.extra["reasons"]) >= 2


@pytest.mark.parametrize(
    ("override", "code"),
    [
        ({"side": "Debit"}, "invalid_side"),
        ({"transaction_amount_minor": 0}, "invalid_amount"),
        ({"transaction_amount_minor": -5}, "invalid_amount"),
        ({"transaction_amount_minor": 1.5}, "invalid_amount"),
        ({"transaction_amount_minor": True}, "invalid_amount"),
        ({"exchange_rate": "0.86505"}, "invalid_rate"),
        ({"exchange_rate": "0"}, "invalid_rate"),
        ({"exchange_rate": "-1.0000"}, "invalid_rate"),
        ({"exchange_rate": 0.865}, "invalid_rate"),
        ({"currency_code": "XXX"}, "unknown_currency"),
        ({"account_code": "9999"}, "unknown_account"),
        ({"project_code": "NOPE"}, "unknown_project"),
        ({"cost_centre_code": "NOPE"}, "unknown_cost_centre"),
        ({"counterparty_type": "agent"}, "invalid_counterparty_type"),
        ({"description": "x" * 201}, "invalid_text"),
    ],
)
def test_structural_errors_use_their_own_codes_and_save_nothing(world, override, code):
    lines = _simple_lines("ap_invoice")
    for key, value in override.items():
        setattr(lines[0], key, value)
    with pytest.raises(JournalError) as caught:
        _post(world, lines=lines)
    assert caught.value.code == code and caught.value.http_status == 422
    _assert_nothing_saved(world)


def test_a_dimension_of_another_company_is_refused(world):
    # CC-MIEG belongs to MIEG, the journal is MCUK's.
    lines = _simple_lines("ap_invoice")
    lines[0].cost_centre_code = "CC-MIEG"
    with pytest.raises(JournalError) as caught:
        _post(world, lines=lines)
    assert caught.value.code == "dimension_wrong_company"
    _assert_nothing_saved(world)


@pytest.mark.parametrize("lines", [[], "too many"])
def test_the_number_of_lines_is_bounded(world, lines):
    lines = [] if lines == [] else _simple_lines("ap_invoice") * 101
    with pytest.raises(JournalError) as caught:
        _post(world, lines=lines)
    assert caught.value.code == "invalid_lines"
    _assert_nothing_saved(world)


def test_a_failure_after_a_success_leaves_only_the_success(world):
    first = _post(world)
    world.session.commit()
    with pytest.raises(JournalError):
        _post(
            world,
            lines=[
                SubledgerLine("5100", "Dr", "GBP", 1000, "1.0000"),
                SubledgerLine("2160", "Cr", "GBP", 1, "1.0000"),
            ],
        )
    world.session.rollback()
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == 1
    assert world.session.scalar(select(func.count()).select_from(LedgerEntry)) == 2
    # The number of the failed attempt was not consumed: the next one is 0002.
    assert _post(world).journal_number == "AP-UK-2026-10-0002"
    assert first.journal_number == "AP-UK-2026-10-0001"


# --- foreign currency and the rounding residue ---------------------------------------------


def test_a_foreign_currency_journal_converts_each_line_half_up(world):
    journal = _post(
        world,
        lines=[
            SubledgerLine("5100", "Dr", "EUR", 12_500_000, "0.8650", project_code="LCT"),
            SubledgerLine(
                "2100",
                "Cr",
                "EUR",
                12_500_000,
                "0.8650",
                counterparty_type="supplier",
                counterparty_code="SUP-DE-TEST",
            ),
        ],
    )
    first, second = _lines_of(world, journal.id)
    assert first.functional_amount_minor == second.functional_amount_minor == 10_812_500
    assert first.currency_code == "EUR" and journal.currency_code == "GBP"


def _residue_lines():
    # At 0.5000 each of the two EUR 0.03 debits converts 1.5 -> 2 (HALF_UP): debits 4, but the
    # EUR 0.06 credit converts to 3. Transaction currencies balance (6 = 6), functional does not.
    return [
        SubledgerLine("5100", "Dr", "EUR", 3, "0.5000", project_code="LCT"),
        SubledgerLine("5100", "Dr", "EUR", 3, "0.5000", project_code="LCT"),
        SubledgerLine(
            "2100",
            "Cr",
            "EUR",
            6,
            "0.5000",
            counterparty_type="supplier",
            counterparty_code="SUP-DE-TEST",
            reference="RB-1",
        ),
    ]


def test_a_one_minor_unit_rounding_residue_gets_its_own_line(world):
    journal = _post(world, lines=_residue_lines())
    lines = _lines_of(world, journal.id)
    assert [item.functional_amount_minor for item in lines] == [2, 2, 3, 1]
    residue = lines[3]
    chart = world.session.get(service.ChartOfAccount, residue.account_id)
    largest = lines[2]
    assert residue.line_number == 4
    assert chart.code == "2100" and residue.account_id == largest.account_id
    assert residue.side == "Cr"  # the side that balances: debits exceeded credits
    assert (residue.currency_code, residue.exchange_rate) == ("EUR", "0.5000")
    assert residue.transaction_amount_minor == 0
    assert residue.description == RESIDUE_DESCRIPTION == "Rounding residue (CONVENTIONS §6)"
    assert (residue.counterparty_type, residue.counterparty_code) == ("supplier", "SUP-DE-TEST")
    assert (journal.total_debit_minor, journal.total_credit_minor) == (4, 4)
    assert journal.status == "posted"
    entries = world.session.scalars(
        select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
    ).all()
    assert len(entries) == 4
    assert sum(entry.debit_minor for entry in entries) == sum(
        entry.credit_minor for entry in entries
    )


def test_the_residue_goes_on_the_largest_line_and_ties_pick_the_lowest_line_number(world):
    # Every converted line is 1 minor unit at 0.5000 (0.5 -> 1): the largest is a three-way tie.
    journal = _post(
        world,
        lines=[
            SubledgerLine("5100", "Dr", "EUR", 1, "0.5000", project_code="LCT"),
            SubledgerLine("5200", "Dr", "EUR", 1, "0.5000", project_code="LCT"),
            SubledgerLine(
                "2100",
                "Cr",
                "EUR",
                2,
                "0.5000",
                counterparty_type="supplier",
                counterparty_code="SUP-DE-TEST",
            ),
        ],
    )
    lines = _lines_of(world, journal.id)
    residue = lines[-1]
    assert world.session.get(service.ChartOfAccount, residue.account_id).code == "5100"
    assert (residue.side, residue.functional_amount_minor, residue.project_id) == (
        "Cr",
        1,
        lines[0].project_id,
    )
    assert (journal.total_debit_minor, journal.total_credit_minor) == (2, 2)


def test_a_residue_on_the_debit_side_when_credits_exceed(world):
    # Dr EUR 5 -> 3 (2.5 up); Cr EUR 1 -> 1 (0.5 up), Cr EUR 1 -> 1, Cr EUR 3 -> 2 (1.5 up).
    journal = _post(
        world,
        lines=[
            SubledgerLine("5100", "Dr", "EUR", 5, "0.5000", project_code="LCT"),
            SubledgerLine("2160", "Cr", "EUR", 1, "0.5000"),
            SubledgerLine("2160", "Cr", "EUR", 1, "0.5000"),
            SubledgerLine("2160", "Cr", "EUR", 3, "0.5000"),
        ],
    )
    lines = _lines_of(world, journal.id)
    assert [item.functional_amount_minor for item in lines] == [3, 1, 1, 2, 1]
    assert (lines[4].side, lines[4].transaction_amount_minor) == ("Dr", 0)
    assert world.session.get(service.ChartOfAccount, lines[4].account_id).code == "5100"
    assert (journal.total_debit_minor, journal.total_credit_minor) == (4, 4)


def test_no_residue_line_is_added_when_every_bar_style_journal_already_balances(world):
    journal = _post(world, lines=_simple_lines("ap_invoice"))
    assert len(_lines_of(world, journal.id)) == 2


def test_an_imbalance_that_is_not_rounding_is_refused_not_absorbed(world):
    # EUR credits are 1 minor unit short in transaction currency: a real error, not rounding.
    with pytest.raises(JournalError) as caught:
        _post(
            world,
            lines=[
                SubledgerLine("5100", "Dr", "EUR", 1000, "0.8650", project_code="LCT"),
                SubledgerLine("2160", "Cr", "EUR", 999, "0.8650"),
            ],
        )
    assert caught.value.code == "journal_invalid"
    assert {reason["code"] for reason in caught.value.extra["reasons"]} >= {
        "unbalanced",
        "currency_unbalanced",
    }
    _assert_nothing_saved(world)


def test_different_rates_in_one_currency_are_not_treated_as_rounding(world):
    # A real FX difference (0.8650 against 0.8700 on EUR 100,000.00) is far beyond rounding.
    with pytest.raises(JournalError) as caught:
        _post(
            world,
            lines=[
                SubledgerLine("5100", "Dr", "EUR", 10_000_000, "0.8650", project_code="LCT"),
                SubledgerLine("2160", "Cr", "EUR", 10_000_000, "0.8700"),
            ],
        )
    assert caught.value.code == "journal_invalid"
    assert "unbalanced" in {reason["code"] for reason in caught.value.extra["reasons"]}
    _assert_nothing_saved(world)


def test_a_residue_never_lands_on_a_functional_currency_line(world):
    # The largest line overall is the GBP credit, but a transaction-0 line is only legal in a
    # foreign currency (B2-P1-1), so the residue goes to the largest EUR line.
    journal = _post(
        world,
        lines=[
            SubledgerLine("5100", "Dr", "EUR", 3, "0.5000", project_code="LCT"),
            SubledgerLine("5100", "Dr", "EUR", 3, "0.5000", project_code="LCT"),
            SubledgerLine("1010", "Dr", "GBP", 1_000, "1.0000"),
            SubledgerLine("1010", "Cr", "GBP", 1_000, "1.0000"),
            SubledgerLine("2160", "Cr", "EUR", 6, "0.5000"),
        ],
    )
    lines = _lines_of(world, journal.id)
    residue = lines[-1]
    assert residue.currency_code == "EUR" and residue.transaction_amount_minor == 0
    assert residue.functional_amount_minor == 1 and residue.side == "Cr"


# --- reversal, manual journals and contractor counterparties -------------------------------


@pytest.mark.parametrize("source", ["ap_invoice", "ap_credit_note", "ap_payment", "ar_invoice"])
def test_a_sub_ledger_journal_cannot_be_reversed(world, source):
    journal = _post(world, source)
    world.session.commit()
    with pytest.raises(JournalError) as caught:
        service.create_reversal(
            world.session, world.preparer, journal.id, date(2026, 10, 20), "Entered in error"
        )
    assert (caught.value.code, caught.value.http_status) == ("subledger_journal", 409)
    world.session.rollback()
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == 1


def test_a_manual_journal_can_still_be_reversed_and_stays_manual(world):
    session = world.session
    manual = service.create_draft(
        session, world.preparer, gl_world.journal_input(world, gl_date=date(2026, 10, 12))
    )
    service.submit(session, world.preparer, manual.id)
    service.approve(session, world.approver, manual.id)
    service.post(session, world.poster, manual.id)
    reversal = service.create_reversal(
        session, world.preparer, manual.id, date(2026, 10, 20), "Entered in error"
    )
    assert reversal.source == "manual" and reversal.status == "pending_approval"


def test_a_manual_journal_may_post_to_2100_for_a_contractor(world):
    session = world.session
    data = JournalInput(
        company_id=world.mcuk,
        journal_type="accrual",
        gl_date=date(2026, 10, 12),
        description="Manual contractor accrual",
        lines=[
            line("5200", "Dr", 5000, project_code="LCT"),
            line(
                "2100", "Cr", 5000, counterparty_type="contractor", counterparty_code="CON-UK-TEST"
            ),
        ],
    )
    journal = service.create_draft(session, world.preparer, data)
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    assert journal.status == "posted"
    assert (
        session.scalar(
            text(
                "SELECT counterparty_type FROM ledger_entries "
                "WHERE counterparty_code = 'CON-UK-TEST'"
            )
        )
        == "contractor"
    )


# --- carrying-amount adjustment lines (transaction 0, foreign currency, explicit functional) ---


def _adjustment_lines(adjustment: SubledgerLine) -> list[SubledgerLine]:
    return [
        SubledgerLine(
            "2100",
            "Dr",
            "EUR",
            1000,
            "0.5000",
            counterparty_type="supplier",
            counterparty_code="SUP-DE-TEST",
            reference="RB-1",
        ),
        adjustment,
        SubledgerLine("1010", "Cr", "GBP", 502, "1.0000"),
    ]


def _adjustment(**overrides) -> SubledgerLine:
    fields = {
        "account_code": "2100",
        "side": "Dr",
        "currency_code": "EUR",
        "transaction_amount_minor": 0,
        "exchange_rate": "0.5000",
        "functional_amount_minor": 2,
        "counterparty_type": "supplier",
        "counterparty_code": "SUP-DE-TEST",
        "reference": "RB-1",
    }
    fields.update(overrides)
    return SubledgerLine(**fields)


def test_a_foreign_currency_transaction_zero_adjustment_line_with_functional_posts(world):
    journal = _post(world, "ap_payment", lines=_adjustment_lines(_adjustment()))
    lines = _lines_of(world, journal.id)
    assert [(x.transaction_amount_minor, x.functional_amount_minor) for x in lines] == [
        (1000, 500),
        (0, 2),
        (502, 502),
    ]
    assert lines[1].currency_code == "EUR" and lines[1].exchange_rate == "0.5000"
    assert (journal.total_debit_minor, journal.total_credit_minor) == (502, 502)
    assert journal.status == "posted"


@pytest.mark.parametrize(
    "adjustment",
    [
        _adjustment(currency_code="GBP", exchange_rate="1.0000"),  # functional-currency line
        _adjustment(functional_amount_minor=None),  # no explicit functional amount
        _adjustment(functional_amount_minor=0),  # explicit but not > 0
        _adjustment(transaction_amount_minor=-1),
    ],
)
def test_transaction_zero_is_refused_unless_foreign_currency_with_explicit_functional(
    world, adjustment
):
    with pytest.raises(JournalError) as raised:
        _post(world, "ap_payment", lines=_adjustment_lines(adjustment))
    assert raised.value.code == "invalid_amount"
    assert world.session.scalar(select(func.count()).select_from(JournalHeader)) == 0
