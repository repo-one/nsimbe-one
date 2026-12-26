"""Day 4 ledger (P0): opening-balance journal, bank sources with bank_ref, balances query.

Bar inputs are read from the frozen YAML at run time (`scenario-H.yaml` opening trial balance,
`scenario-D.yaml` D-J1 / D-J2); no bar figure is copied into this file.
"""

import re
from datetime import date

import gl_world
import pytest
import yaml
from gl_world import BAR, DEMO_DATE, line
from sqlalchemy import select, text

from app.engines.ledger import queries, service
from app.engines.ledger.service import JournalError, JournalInput, LineInput
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import (
    ChartOfAccount,
    Customer,
    ExchangeRate,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    Supplier,
)

world_template = gl_world.world_template
world = gl_world.world

OPENING_DATE = date(2026, 9, 30)
MONEY = re.compile(r"[£€]([\d,]+\.\d{2})")


def _load(letter):
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


def _minor(text_amount: str) -> int:
    return int(text_amount.replace(",", "").replace(".", ""))


def _h_opening():
    return _load("H")["inputs"]["opening_trial_balance"]


def _add_parties(world):
    """Master data for the 1100 / 2100 opening lines (names from the YAML detail)."""
    session, mcuk = world.session, world.mcuk
    session.add(
        Customer(
            company_id=mcuk,
            code="CUS-UK-HARBOUR",
            name="Harbour Retail Ltd",
            country_code="GB",
            currency_code="GBP",
            payment_terms_days=30,
        )
    )
    for code in ("SUP-UK-OB1", "SUP-UK-OB2", "SUP-UK-OB3"):
        session.add(
            Supplier(
                company_id=mcuk,
                code=code,
                name=f"Opening supplier {code}",
                country_code="GB",
                currency_code="GBP",
                payment_terms_days=30,
                supplier_type="materials",
            )
        )
    session.flush()


def _add_rate(world, rate: str, on: date = OPENING_DATE):
    if world.session.scalar(
        select(ExchangeRate.id).where(
            ExchangeRate.from_currency == "EUR", ExchangeRate.rate_date == on
        )
    ):
        return
    world.session.add(ExchangeRate(from_currency="EUR", to_currency="GBP", rate_date=on, rate=rate))
    world.session.flush()


def _opening_lines(world, rows=None) -> list[LineInput]:
    """One LineInput set for the YAML rows: 1100 and 2100 split per the detail text, the 1020
    line in EUR (amount from the detail) so the engine must look the rate up."""
    rows = _h_opening()["rows"] if rows is None else rows
    lines: list[LineInput] = []
    for row in rows:
        side = "Dr" if row["dr_minor"] else "Cr"
        amount = row["dr_minor"] or row["cr_minor"]
        account, detail = row["account"], row["detail"]
        if account == "1100":
            amounts = [_minor(m) for m in MONEY.findall(detail)]
            refs = re.findall(r"INV-UK-\d+", detail)
            assert sum(amounts) == amount and len(amounts) == len(refs)
            lines += [
                LineInput(
                    account,
                    side,
                    part,
                    counterparty_type="customer",
                    counterparty_code="CUS-UK-HARBOUR",
                    reference=ref,
                )
                for part, ref in zip(amounts, refs, strict=True)
            ]
        elif account == "2100":
            amounts = [_minor(m) for m in MONEY.findall(detail)]
            assert sum(amounts) == amount
            lines += [
                LineInput(
                    account,
                    side,
                    part,
                    counterparty_type="supplier",
                    counterparty_code=f"SUP-UK-OB{number}",
                )
                for number, part in enumerate(amounts, start=1)
            ]
        elif account == "1020":
            euros = _minor(MONEY.search(detail).group(1))
            rate = re.search(r"closing ([\d.]+)", detail).group(1)
            _add_rate(world, rate)
            lines.append(LineInput(account, side, euros, currency_code="EUR"))
        else:
            lines.append(LineInput(account, side, amount))
    return lines


def _opening_input(world, lines=None, *, gl_date=OPENING_DATE, company="MCUK") -> JournalInput:
    return JournalInput(
        company_id=world.company_ids[company],
        journal_type="standard",
        gl_date=gl_date,
        description="Opening balances (take-on)",
        reference="OPENING-2026-09-30",
        source="opening_balance",
        lines=_opening_lines(world) if lines is None else lines,
    )


def _post_opening(world, data=None):
    session = world.session
    journal = service.create_draft(session, world.preparer, data or _opening_input(world))
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    session.commit()
    return journal


def _expect(code, status, call, *args, **kwargs):
    with pytest.raises(JournalError) as caught:
        call(*args, **kwargs)
    assert (caught.value.code, caught.value.http_status) == (code, status), caught.value
    return caught.value


def _open_sep(world):
    gl_world.set_period_status(world, "MCUK", "Sep 2026", "open")


def _post_manual_in_september(world):
    """A posted manual journal dated 15 Sep 2026 (period opened for the purpose, closed again)."""
    _open_sep(world)
    session = world.session
    journal = service.create_draft(
        session,
        world.preparer,
        gl_world.journal_input(world, gl_date=date(2026, 9, 15)),
    )
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    gl_world.set_period_status(world, "MCUK", "Sep 2026", "closed")
    session.commit()


# --- opening balances: the H take-on posts and balances ------------------------------------


def test_opening_balances_from_scenario_h_post_and_balance(world):
    _add_parties(world)
    spec = _h_opening()
    journal = _post_opening(world)

    assert (journal.source, journal.status, journal.gl_date) == (
        "opening_balance",
        "posted",
        OPENING_DATE,
    )
    assert journal.journal_number == "OB-UK-2026-09-0001"
    assert journal.total_debit_minor == journal.total_credit_minor
    assert journal.total_debit_minor == spec["totals"]["dr_minor"]
    assert journal.total_credit_minor == spec["totals"]["cr_minor"]
    assert journal.prepared_by_user_id != journal.approved_by_user_id

    balance = queries.trial_balance(world.session, world.mcuk, OPENING_DATE)
    assert balance.is_balanced
    assert balance.total_debit_minor == spec["totals"]["dr_minor"]
    assert balance.total_credit_minor == spec["totals"]["cr_minor"]
    shown = {row.code: (row.debit_minor, row.credit_minor) for row in balance.rows}
    assert shown == {row["account"]: (row["dr_minor"], row["cr_minor"]) for row in spec["rows"]}
    assert len(spec["rows"]) == 11

    # The 1020 line: EUR transaction amount at the looked-up rate, functional from HALF_UP.
    entry = world.session.scalars(
        select(LedgerEntry)
        .join(JournalLine, JournalLine.id == LedgerEntry.journal_line_id)
        .where(LedgerEntry.journal_id == journal.id, JournalLine.currency_code == "EUR")
    ).one()
    eur_row = next(row for row in spec["rows"] if row["account"] == "1020")
    rate = re.search(r"closing ([\d.]+)", eur_row["detail"]).group(1)
    assert entry.transaction_currency_code == "EUR"
    assert entry.debit_minor == eur_row["dr_minor"]
    assert entry.transaction_amount_minor == _minor(MONEY.search(eur_row["detail"]).group(1))
    stored = world.session.scalars(
        select(JournalLine).where(JournalLine.id == entry.journal_line_id)
    ).one()
    assert stored.exchange_rate == rate

    ledger = queries.account_ledger(
        world.session, world.mcuk, _account_id(world, "1010"), None, OPENING_DATE
    )
    assert [e.debit_minor for e in ledger.entries] == [125000000]
    assert ledger.closing_balance_minor == 125000000
    # The Harbour debtor lines carry the invoice references (H detail text).
    refs = world.session.scalars(
        select(LedgerEntry.reference).where(
            LedgerEntry.journal_id == journal.id,
            LedgerEntry.account_id == _account_id(world, "1100"),
        )
    ).all()
    assert sorted(refs) == ["INV-UK-1179", "INV-UK-1187"]


def _account_id(world, code):
    return world.session.scalar(
        text("SELECT id FROM chart_of_accounts WHERE code = :c"), {"c": code}
    )


def test_opening_balance_is_numbered_in_its_own_series_and_audited(world):
    _add_parties(world)
    journal = _post_opening(world)
    actions = world.session.scalars(
        text("SELECT action FROM audit_logs WHERE entity_type = 'journal' ORDER BY id")
    ).all()
    assert actions == ["journal.created", "journal.submitted", "journal.approved", "journal.posted"]
    assert journal.journal_number.startswith("OB-UK-")


# --- opening balances: every refusal ------------------------------------------------------


@pytest.mark.parametrize(
    "gl_date",
    [date(2026, 9, 29), date(2026, 10, 31), date(2026, 11, 30), date(2026, 8, 31)],
    ids=["not-period-end", "open-period-end", "future-period-end", "closed-but-not-latest"],
)
def test_opening_balance_must_be_dated_at_the_end_of_the_last_closed_period(world, gl_date):
    _add_parties(world)
    data = _opening_input(world, gl_date=gl_date)
    error = _expect(
        "opening_balance_date_invalid", 422, service.create_draft, world.session, 1, data
    )
    assert "closed period" in error.message or "closed" in error.message
    assert world.session.scalar(text("SELECT count(*) FROM journal_headers")) == 0


def test_a_later_closed_period_moves_the_take_on_date(world):
    _add_parties(world)
    gl_world.set_period_status(world, "MCUK", "Oct 2026", "closed")
    _expect(
        "opening_balance_date_invalid",
        422,
        service.create_draft,
        world.session,
        world.preparer,
        _opening_input(world),
    )
    # ... and 31 Oct is now the qualifying date (its period is the latest closed one).
    _add_rate(world, "0.8600", date(2026, 10, 31))
    journal = service.create_draft(
        world.session,
        world.preparer,
        _opening_input(world, gl_date=date(2026, 10, 31)),
    )
    assert journal.gl_date == date(2026, 10, 31)


def test_the_closed_period_waiver_is_for_the_opening_balance_only(world):
    # A manual journal in the closed September period is still rejected by the period rule.
    session = world.session
    journal = service.create_draft(
        session, world.preparer, gl_world.journal_input(world, gl_date=date(2026, 9, 15))
    )
    error = _expect("journal_rejected", 422, service.submit, session, world.preparer, journal.id)
    assert error.state_changed
    assert {reason["code"] for reason in error.extra["reasons"]} == {"period_closed"}


def test_opening_balance_refused_when_the_company_already_has_posted_entries(world):
    _add_parties(world)
    _post_manual_in_september(world)
    error = _expect(
        "opening_balance_ledger_not_empty",
        409,
        service.create_draft,
        world.session,
        world.preparer,
        _opening_input(world),
    )
    assert "posted ledger entries" in error.message


def test_entries_after_the_take_on_date_do_not_block_it(world):
    _add_parties(world)
    session = world.session
    journal = service.create_draft(session, world.preparer, gl_world.journal_input(world))
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)  # 10 Nov 2026
    assert _post_opening(world).status == "posted"


def test_another_company_entries_do_not_block_the_take_on(world):
    _add_parties(world)
    _open_sep(world)
    gl_world.set_period_status(world, "MIEG", "Sep 2026", "open")
    session = world.session
    journal = service.create_draft(
        session,
        world.preparer,
        gl_world.journal_input(
            world,
            [line("5100", "Dr", 100), line("2160", "Cr", 100)],
            gl_date=date(2026, 9, 15),
            company="MIEG",
        ),
    )
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    gl_world.set_period_status(world, "MCUK", "Sep 2026", "closed")
    assert _post_opening(world).status == "posted"


def test_the_ledger_rule_is_checked_again_at_approval_and_posting(world):
    _add_parties(world)
    session = world.session
    journal = service.create_draft(session, world.preparer, _opening_input(world))
    service.submit(session, world.preparer, journal.id)
    _post_manual_in_september(world)  # a posting sneaks in before approval
    error = _expect("journal_rejected", 422, service.approve, session, world.approver, journal.id)
    assert error.state_changed
    assert "opening_balance_ledger_not_empty" in {r["code"] for r in error.extra["reasons"]}
    assert session.get(JournalHeader, journal.id).status == "rejected"


def test_posting_rechecks_the_rules_and_changes_nothing_when_refused(world):
    _add_parties(world)
    session = world.session
    journal = service.create_draft(session, world.preparer, _opening_input(world))
    service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    _post_manual_in_september(world)
    _expect(
        "opening_balance_ledger_not_empty", 409, service.post, session, world.poster, journal.id
    )
    assert session.get(JournalHeader, journal.id).status == "approved"
    assert not session.scalars(
        select(LedgerEntry).where(LedgerEntry.journal_id == journal.id)
    ).all()


def test_only_one_live_opening_balance_journal_per_company(world):
    _add_parties(world)
    session = world.session
    first = service.create_draft(session, world.preparer, _opening_input(world))
    error = _expect(
        "opening_balance_exists",
        409,
        service.create_draft,
        session,
        world.preparer,
        _opening_input(world),
    )
    assert "only one" in error.message
    # An update of the live draft itself is not blocked by itself.
    service.update_draft(session, world.preparer, first.id, _opening_input(world))
    # Rejecting it frees the slot; the rejected one is kept for audit.
    service.submit(session, world.preparer, first.id)
    service.reject(session, world.approver, first.id, "Wrong cut-off date")
    second = service.create_draft(session, world.preparer, _opening_input(world))
    assert second.id != first.id
    assert session.get(JournalHeader, first.id).status == "rejected"
    # Another company is unaffected by MCUK's journal.
    mieg = service.create_draft(
        session,
        world.preparer,
        _opening_input(world, [line("1010", "Dr", 100), line("3000", "Cr", 100)], company="MIEG"),
    )
    assert mieg.company_id == world.company_ids["MIEG"]


@pytest.mark.parametrize("account", ["4000", "5100", "6500"])
def test_opening_balance_takes_asset_liability_and_equity_accounts_only(world, account):
    lines = [line("1010", "Dr", 100), line(account, "Cr", 100)]
    error = _expect(
        "opening_balance_account_type",
        422,
        service.create_draft,
        world.session,
        world.preparer,
        _opening_input(world, lines),
    )
    assert f"account {account}" in error.message and "Line 2" in error.message


def test_opening_balance_still_gets_every_other_validation(world):
    _add_parties(world)
    session = world.session
    rows = [row for row in _h_opening()["rows"] if row["account"] != "3100"]  # drop a row
    journal = service.create_draft(
        session, world.preparer, _opening_input(world, _opening_lines(world, rows))
    )
    error = _expect("journal_rejected", 422, service.submit, session, world.preparer, journal.id)
    assert "unbalanced" in {r["code"] for r in error.extra["reasons"]}
    assert error.extra["imbalance_minor"] == 96998000


def test_opening_balance_control_accounts_need_a_counterparty(world):
    session = world.session
    lines = [line("1100", "Dr", 100), line("3000", "Cr", 100)]
    journal = service.create_draft(session, world.preparer, _opening_input(world, lines))
    error = _expect("journal_rejected", 422, service.submit, session, world.preparer, journal.id)
    assert "counterparty_required" in {r["code"] for r in error.extra["reasons"]}


def test_opening_balance_foreign_line_needs_a_rate_for_the_gl_date(world):
    lines = [line("1020", "Dr", 1000, currency_code="EUR"), line("3000", "Cr", 860)]
    error = _expect(
        "rate_not_found", 422, service.create_draft, world.session, 1, _opening_input(world, lines)
    )
    assert "2026-09-30" in error.message and error.extra["line"] == 1


def test_opening_balance_foreign_rate_is_the_table_rate_rounded_half_up(world):
    _add_rate(world, "0.8605")
    lines = [
        line("1020", "Dr", 1001, currency_code="EUR"),  # 861.3605 -> 861
        # supplied but equal to the table rate (any spelling): accepted
        line("1020", "Dr", 1000, currency_code="EUR", exchange_rate="0.86050"),  # 860.5 -> 861
        line("3000", "Cr", 861 + 861),
    ]
    journal = service.create_draft(world.session, world.preparer, _opening_input(world, lines))
    stored = world.session.scalars(
        select(JournalLine).where(JournalLine.journal_id == journal.id).order_by("line_number")
    ).all()
    assert [(r.exchange_rate, r.functional_amount_minor) for r in stored] == [
        ("0.8605", 861),
        ("0.8605", 861),
        ("1.0000", 1722),
    ]
    assert journal.total_debit_minor == journal.total_credit_minor == 1722


def test_opening_balance_supplied_rate_must_equal_the_table_rate(world):
    _add_rate(world, "0.8605")
    for wrong in ("0.8650", "0.8600"):
        lines = [
            line("1020", "Dr", 1000, currency_code="EUR", exchange_rate=wrong),
            line("3000", "Cr", 861),
        ]
        error = _expect(
            "exchange_rate_mismatch",
            422,
            service.create_draft,
            world.session,
            world.preparer,
            _opening_input(world, lines),
        )
        assert error.extra["line"] == 1 and error.extra["rate"] == "0.8605"
    # a supplied rate never stands in for a missing table row
    lines = [
        line("1040", "Dr", 1000, currency_code="USD", exchange_rate="0.8605"),
        line("3000", "Cr", 861),
    ]
    _expect(
        "rate_not_found",
        422,
        service.create_draft,
        world.session,
        world.preparer,
        _opening_input(world, lines),
    )
    assert world.session.scalar(text("SELECT count(*) FROM journal_headers")) == 0


def test_manual_journals_stay_functional_currency_only(world):
    for lines, code in (
        (
            [line("5100", "Dr", 100, currency_code="EUR"), line("2160", "Cr", 100)],
            "foreign_currency_not_supported",
        ),
        (
            [LineInput("5100", "Dr", 100, exchange_rate="1.0000"), line("2160", "Cr", 100)],
            "exchange_rate_not_supported",
        ),
    ):
        _expect(
            code, 422, service.create_draft, world.session, 1, gl_world.journal_input(world, lines)
        )


def test_a_journal_cannot_change_its_source_and_unknown_sources_are_refused(world):
    manual = service.create_draft(world.session, 1, gl_world.journal_input(world))
    data = gl_world.journal_input(world)
    data.source = "opening_balance"
    _expect("source_mismatch", 422, service.update_draft, world.session, 1, manual.id, data)
    for source in ("bank_charges", "ap_invoice", "bogus"):
        data.source = source
        _expect("invalid_source", 422, service.create_draft, world.session, 1, data)


def test_opening_balance_segregation_of_duties(world):
    _add_parties(world)
    session = world.session
    journal = service.create_draft(session, world.preparer, _opening_input(world))
    service.submit(session, world.preparer, journal.id)
    _expect("segregation_of_duties", 403, service.approve, session, world.preparer, journal.id)
    _expect(
        "segregation_of_duties", 403, service.reject, session, world.preparer, journal.id, "mine"
    )
    service.approve(session, world.approver, journal.id)
    assert session.get(JournalHeader, journal.id).approved_by_user_id == world.approver


def test_a_posted_opening_balance_cannot_be_changed_or_deleted(world):
    _add_parties(world)
    journal = _post_opening(world)
    with pytest.raises(Exception, match="cannot be changed"):
        world.session.execute(
            text("UPDATE journal_headers SET description = 'x' WHERE id = :i"), {"i": journal.id}
        )
    world.session.rollback()
    with pytest.raises(Exception, match="immutable"):
        world.session.execute(text("DELETE FROM ledger_entries"))
    world.session.rollback()


# --- reversal refused for the new sources --------------------------------------------------


def _bank_journal(world, source="bank_charges", number=1, *, bank_ref="BT-1"):
    return post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source=source,
        source_reference=f"ADJ-{number}",
        gl_date=date(2026, 10, 31),
        description="Bank charges",
        lines=[
            SubledgerLine("6500", "Dr", "GBP", 2500, "1.0000", bank_ref=bank_ref),
            SubledgerLine("1010", "Cr", "GBP", 2500, "1.0000", bank_ref=bank_ref),
        ],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.approver,
    )


@pytest.mark.parametrize("source", ["bank_charges", "bank_suspense", "suspense_clearance"])
def test_bank_journals_cannot_be_reversed_through_the_manual_path(world, source):
    journal = _bank_journal(world, source)
    error = _expect(
        "subledger_journal",
        409,
        service.create_reversal,
        world.session,
        world.preparer,
        journal.id,
        date(2026, 11, 2),
        "Wrong account",
    )
    assert error.extra["source"] == source


def test_a_posted_opening_balance_cannot_be_reversed(world):
    _add_parties(world)
    journal = _post_opening(world)
    error = _expect(
        "subledger_journal",
        409,
        service.create_reversal,
        world.session,
        world.preparer,
        journal.id,
        date(2026, 11, 2),
        "Wrong figures",
    )
    assert error.extra["source"] == "opening_balance"


# --- bank sources with bank_ref: D-J1 and D-J2 line by line -------------------------------


def _d_journal(letter_id):
    return next(j for j in _load("D")["expected"]["journals"] if j["id"] == letter_id)


def _sub_lines(spec):
    return [
        SubledgerLine(
            row["account"],
            row["side"],
            row["txn_currency"],
            row["txn_amount_minor"],
            row["rate"],
            row["functional_amount_minor"],
            bank_ref=row["dimensions"]["bank_ref"],
        )
        for row in spec["lines"]
    ]


@pytest.mark.parametrize(
    ("journal_id", "source"), [("D-J1", "bank_charges"), ("D-J2", "bank_suspense")]
)
def test_bank_source_journals_equal_the_bar_d_journals_line_by_line(world, journal_id, source):
    spec = _d_journal(journal_id)
    journal = post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source=source,
        source_reference=f"ADJ-{journal_id}",
        gl_date=date.fromisoformat(spec["gl_date"]),
        description=spec["description"],
        lines=_sub_lines(spec),
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.approver,
    )
    world.session.commit()

    assert spec["status"] == "Posted" and journal.status == "posted"
    assert journal.gl_date == date.fromisoformat(spec["gl_date"])
    assert journal.journal_number == "BK-UK-2026-10-0001"
    assert journal.approved_by_user_id != journal.prepared_by_user_id
    assert journal.total_debit_minor == spec["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == spec["totals"]["cr_functional_minor"]

    lines = world.session.execute(
        select(JournalLine, LedgerEntry, ChartOfAccount.code)
        .join(LedgerEntry, LedgerEntry.journal_line_id == JournalLine.id)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(JournalLine.journal_id == journal.id)
        .order_by(JournalLine.line_number)
    ).all()
    assert len(lines) == len(spec["lines"])
    for (stored, entry, code), row in zip(lines, spec["lines"], strict=True):
        assert stored.line_number == row["line"]
        assert code == row["account"] and stored.side == row["side"]
        assert stored.currency_code == row["txn_currency"]
        assert stored.transaction_amount_minor == row["txn_amount_minor"]
        assert stored.exchange_rate == row["rate"]
        assert stored.functional_amount_minor == row["functional_amount_minor"]
        assert stored.bank_ref == row["dimensions"]["bank_ref"]
        # the engine copied it to the ledger entry
        assert entry.bank_ref == row["dimensions"]["bank_ref"]
        assert entry.transaction_amount_minor == row["txn_amount_minor"]


def test_bank_journals_number_in_the_bk_series_for_all_three_sources(world):
    numbers = [
        _bank_journal(world, source, number, bank_ref=f"BT-{number}").journal_number
        for number, source in enumerate(
            ("bank_charges", "bank_suspense", "suspense_clearance"), start=1
        )
    ]
    assert numbers == ["BK-UK-2026-10-0001", "BK-UK-2026-10-0002", "BK-UK-2026-10-0003"]


def test_bank_ref_is_only_for_bank_journals_and_must_be_1_to_30_characters(world):
    def post(source, bank_ref):
        return post_subledger_journal(
            world.session,
            company_id=world.mcuk,
            source=source,
            source_reference="X-1",
            gl_date=date(2026, 10, 31),
            description="d",
            lines=[
                SubledgerLine("6500", "Dr", "GBP", 100, "1.0000", bank_ref=bank_ref),
                SubledgerLine("1010", "Cr", "GBP", 100, "1.0000"),
            ],
            prepared_by_user_id=world.preparer,
            approved_by_user_id=world.approver,
            posted_by_user_id=world.approver,
        )

    _expect("bank_ref_not_allowed", 422, post, "ap_invoice", "BT-1")
    for bad in ("", "   ", "B" * 31):
        _expect("invalid_bank_ref", 422, post, "bank_charges", bad)
    assert world.session.scalar(text("SELECT count(*) FROM journal_headers")) == 0
    assert post("bank_charges", "B" * 30).status == "posted"


def test_opening_balance_is_not_postable_through_the_sub_ledger_entry_point(world):
    _expect(
        "invalid_source",
        422,
        post_subledger_journal,
        world.session,
        company_id=world.mcuk,
        source="opening_balance",
        source_reference="X",
        gl_date=OPENING_DATE,
        description="d",
        lines=[
            SubledgerLine("1010", "Dr", "GBP", 100, "1.0000"),
            SubledgerLine("3000", "Cr", "GBP", 100, "1.0000"),
        ],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.approver,
    )


# --- account_balance ----------------------------------------------------------------------


def test_account_balance_is_signed_cumulative_and_company_scoped(world):
    _bank_journal(world, number=1)  # Dr 6500 / Cr 1010 2500 on 31 Oct
    session = world.session
    assert queries.account_balance(session, world.mcuk, "1010", date(2026, 10, 31)) == -2500
    assert queries.account_balance(session, world.mcuk, "6500", date(2026, 10, 31)) == 2500
    assert queries.account_balance(session, world.mcuk, "1010", date(2026, 10, 30)) == 0
    assert queries.account_balance(session, world.company_ids["MIEG"], "1010", DEMO_DATE) == 0
    assert queries.account_balance(session, world.mcuk, "1100", DEMO_DATE) == 0
    _expect("not_found", 404, queries.account_balance, session, world.mcuk, "9999", DEMO_DATE)


def test_account_balance_can_exclude_journals(world):
    first = _bank_journal(world, number=1, bank_ref="BT-1")
    second = _bank_journal(world, number=2, bank_ref="BT-2")
    as_at = date(2026, 10, 31)
    session = world.session
    assert queries.account_balance(session, world.mcuk, "1010", as_at) == -5000
    assert (
        queries.account_balance(session, world.mcuk, "1010", as_at, exclude_journal_ids=[first.id])
        == -2500
    )
    assert (
        queries.account_balance(
            session, world.mcuk, "1010", as_at, exclude_journal_ids=(first.id, second.id)
        )
        == 0
    )


def test_account_balance_by_transaction_currency_sums_transaction_amounts(world):
    _add_parties(world)
    _post_opening(world)
    session = world.session
    # 1020 holds EUR 250,000.00 (transaction) = GBP 215,000.00 (functional)
    assert queries.account_balance(session, world.mcuk, "1020", OPENING_DATE) == 21500000
    assert (
        queries.account_balance(
            session, world.mcuk, "1020", OPENING_DATE, transaction_currency="EUR"
        )
        == 25000000
    )
    assert (
        queries.account_balance(
            session, world.mcuk, "1020", OPENING_DATE, transaction_currency="GBP"
        )
        == 0
    )
    # Credits are negative in both views.
    assert queries.account_balance(session, world.mcuk, "3000", OPENING_DATE) == -100000000
    assert (
        queries.account_balance(
            session, world.mcuk, "3000", OPENING_DATE, transaction_currency="GBP"
        )
        == -100000000
    )
    # A functional-currency account in its own currency equals its functional balance.
    assert queries.account_balance(
        session, world.mcuk, "1010", OPENING_DATE, transaction_currency="GBP"
    ) == queries.account_balance(session, world.mcuk, "1010", OPENING_DATE)


def test_account_balance_ignores_transaction_zero_revaluation_lines(world):
    _add_rate(world, "0.8600", date(2026, 10, 31))
    post_subledger_journal(
        world.session,
        company_id=world.mcuk,
        source="ar_invoice",
        source_reference="REVAL-1",
        gl_date=date(2026, 10, 31),
        description="Revaluation shaped",
        lines=[
            SubledgerLine("1020", "Dr", "EUR", 1000, "0.8600"),
            SubledgerLine("1020", "Dr", "EUR", 0, "0.8600", functional_amount_minor=40),
            SubledgerLine("4000", "Cr", "GBP", 900, "1.0000"),
        ],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.approver,
    )
    session = world.session
    as_at = date(2026, 10, 31)
    assert queries.account_balance(session, world.mcuk, "1020", as_at) == 900
    assert (
        queries.account_balance(session, world.mcuk, "1020", as_at, transaction_currency="EUR")
        == 1000
    )


# --- ledger queries expose bank_ref -------------------------------------------------------


def test_the_account_ledger_shows_bank_ref(world):
    _bank_journal(world, number=1, bank_ref="BT-1006")
    ledger = queries.account_ledger(
        world.session, world.mcuk, _account_id(world, "1010"), None, None
    )
    assert [e.bank_ref for e in ledger.entries] == ["BT-1006"]
    manual = service.create_draft(world.session, 1, gl_world.journal_input(world))
    service.submit(world.session, 1, manual.id)
    service.approve(world.session, 2, manual.id)
    service.post(world.session, 3, manual.id)
    ledger = queries.account_ledger(
        world.session, world.mcuk, _account_id(world, "2160"), None, None
    )
    assert [e.bank_ref for e in ledger.entries] == [None]


# --- the database ties bank_ref (raw SQL probes) ------------------------------------------


def test_the_database_refuses_an_entry_with_another_bank_ref(world):
    session = world.session
    manual = service.create_draft(session, 1, gl_world.journal_input(world))
    session.execute(
        text(
            "UPDATE journal_lines SET bank_ref = 'BT-1' WHERE journal_id = :j AND line_number = 1"
        ),
        {"j": manual.id},
    )
    service.submit(session, 1, manual.id)
    service.approve(session, 2, manual.id)
    session.flush()
    insert = (
        "INSERT INTO ledger_entries (company_id, journal_id, journal_line_id, account_id, "
        "period_id, gl_date, debit_minor, credit_minor, currency_code, transaction_currency_code, "
        "transaction_amount_minor, bank_ref, posted_at) "
        "SELECT h.company_id, h.id, l.id, l.account_id, h.period_id, h.gl_date, "
        "l.functional_amount_minor, 0, 'GBP', 'GBP', l.transaction_amount_minor, :b, '2026-11-10' "
        "FROM journal_headers h JOIN journal_lines l ON l.journal_id = h.id "
        "WHERE h.id = :j AND l.line_number = 1"
    )
    for wrong in ("BT-2", None):
        with pytest.raises(Exception, match="must equal a line of an approved journal"):
            session.execute(text(insert), {"j": manual.id, "b": wrong})
        session.rollback()
        # rollback discarded the uncommitted setup; rebuild it for the next probe
        manual = service.create_draft(session, 1, gl_world.journal_input(world))
        session.execute(
            text(
                "UPDATE journal_lines SET bank_ref = 'BT-1' WHERE journal_id = :j "
                "AND line_number = 1"
            ),
            {"j": manual.id},
        )
        service.submit(session, 1, manual.id)
        service.approve(session, 2, manual.id)
        session.flush()
    session.execute(text(insert), {"j": manual.id, "b": "BT-1"})  # the equal one is accepted
    assert (
        session.scalar(
            text("SELECT bank_ref FROM ledger_entries WHERE journal_id = :j"), {"j": manual.id}
        )
        == "BT-1"
    )


def test_the_database_refuses_two_live_opening_balance_journals(world):
    session = world.session
    insert = (
        "INSERT INTO journal_headers (company_id, source, journal_type, gl_date, period_id, "
        "description, currency_code, status, prepared_by_user_id, prepared_at, created_at, "
        "updated_at) SELECT :c, 'opening_balance', 'standard', '2026-09-30', id, 'ob', 'GBP', "
        "'draft', 1, '2026-11-10', '2026-11-10', '2026-11-10' FROM financial_periods "
        "WHERE company_id = :c AND name = 'Sep 2026'"
    )
    session.execute(text(insert), {"c": world.mcuk})
    with pytest.raises(Exception, match="UNIQUE|uq_journal_headers_opening_balance_live"):
        session.execute(text(insert), {"c": world.mcuk})
    session.rollback()
