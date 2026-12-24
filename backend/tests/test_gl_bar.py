"""BAR ACCEPTANCE at engine level: every expected number comes from the frozen bar YAML."""

from datetime import date
from pathlib import Path

import pytest
import yaml
from gl_world import World, journal_input, line
from sqlalchemy import func, select

from app.engines.ledger import service
from app.engines.ledger.queries import trial_balance
from app.models import AuditLog, ChartOfAccount, JournalHeader, JournalLine, LedgerEntry

BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"
SCENARIO = yaml.safe_load(
    (BAR / "scenario-day2-materials-journal.yaml").read_text(encoding="utf-8")
)

import gl_world  # noqa: E402

world_template = gl_world.world_template
world = gl_world.world
EXPECTED = SCENARIO["expected"]
JOURNALS = {journal["id"]: journal for journal in EXPECTED["journals"]}
MJ1 = JOURNALS["MJ-UK-2026-11-0001"]
MJ2 = JOURNALS["MJ-UK-2026-11-0002"]
FIGURES = EXPECTED["figures"]
JOURNAL_TYPE = SCENARIO["inputs"]["journal"]["type"].split("type")[1].strip().lower()
GL_DATE = date.fromisoformat(MJ1["gl_date"])


def lines_from(expected_journal: dict):
    result = []
    for expected in expected_journal["lines"]:
        dims = expected["dimensions"]
        result.append(
            line(
                expected["account"],
                expected["side"],
                expected["txn_amount_minor"],
                currency_code=expected["txn_currency"],
                project_code=dims.get("project"),
                reference=dims.get("grn"),
            )
        )
    return result


def make_journal(world: World, expected_journal: dict):
    data = journal_input(
        world,
        lines_from(expected_journal),
        gl_date=date.fromisoformat(expected_journal["gl_date"]),
        journal_type=JOURNAL_TYPE,
        description=expected_journal["description"],
    )
    return service.create_draft(world.session, world.preparer, data)


def tb_pairs(tb):
    return {row.code: (row.debit_minor, row.credit_minor) for row in tb.rows}


def expected_tb():
    return {row["account"]: (row["dr_minor"], row["cr_minor"]) for row in EXPECTED["trial_balance"]}


def post_mj1(world: World):
    session = world.session
    journal = make_journal(world, MJ1)
    submitted = service.submit(session, world.preparer, journal.id)
    service.approve(session, world.approver, journal.id)
    service.post(session, world.poster, journal.id)
    session.commit()
    return journal, submitted


def test_mj_0001_draft_to_posted_matches_the_bar(world):
    session = world.session
    journal = make_journal(world, MJ1)
    assert journal.status == "draft" and journal.journal_number is None

    service.submit(session, world.preparer, journal.id)
    assert journal.journal_number == MJ1["id"]
    assert journal.status == "pending_approval"

    service.approve(session, world.approver, journal.id)
    assert journal.status == "approved"
    assert journal.approved_by_user_id != journal.prepared_by_user_id

    service.post(session, world.poster, journal.id)
    session.commit()

    assert journal.status == MJ1["status"].lower() == "posted"
    assert journal.journal_number == MJ1["id"]
    assert journal.gl_date == GL_DATE
    assert journal.description == MJ1["description"]
    assert journal.total_debit_minor == MJ1["totals"]["dr_functional_minor"]
    assert journal.total_credit_minor == MJ1["totals"]["cr_functional_minor"]
    assert journal.total_debit_minor == FIGURES["mj_0001_total_debits_minor"]
    assert journal.total_credit_minor == FIGURES["mj_0001_total_credits_minor"]


def test_mj_0001_lines_and_ledger_entries_match_the_bar(world):
    journal, _ = post_mj1(world)
    session = world.session
    accounts = dict(session.execute(select(ChartOfAccount.id, ChartOfAccount.code)).all())

    stored = session.scalars(
        select(JournalLine)
        .where(JournalLine.journal_id == journal.id)
        .order_by(JournalLine.line_number)
    ).all()
    assert len(stored) == len(MJ1["lines"])
    for row, expected in zip(stored, MJ1["lines"], strict=True):
        assert row.line_number == expected["line"]
        assert accounts[row.account_id] == expected["account"]
        assert row.side == expected["side"]
        assert row.currency_code == expected["txn_currency"]
        assert row.transaction_amount_minor == expected["txn_amount_minor"]
        assert row.exchange_rate == expected["rate"]
        assert row.functional_amount_minor == expected["functional_amount_minor"]
        assert row.reference == expected["dimensions"].get("grn")

    entries = session.scalars(select(LedgerEntry).order_by(LedgerEntry.id)).all()
    assert len(entries) == len(MJ1["lines"])
    for entry, expected in zip(entries, MJ1["lines"], strict=True):
        assert accounts[entry.account_id] == expected["account"]
        amount = expected["functional_amount_minor"]
        assert (entry.debit_minor, entry.credit_minor) == (
            (amount, 0) if expected["side"] == "Dr" else (0, amount)
        )
        assert entry.gl_date == GL_DATE
        assert entry.currency_code == SCENARIO["functional_currency"]
        assert entry.transaction_amount_minor == expected["txn_amount_minor"]
    project_codes = {e["dimensions"].get("project") for e in MJ1["lines"]} - {None}
    assert len(project_codes) == 1  # the project dimension travels onto the first ledger entry
    assert entries[0].project_id is not None and entries[1].project_id is None


def test_trial_balance_equals_the_bar_exactly(world):
    post_mj1(world)
    tb = trial_balance(world.session, world.mcuk, GL_DATE)
    assert len(tb.rows) == len(EXPECTED["trial_balance"]) == 2
    assert tb_pairs(tb) == expected_tb()
    assert tb.total_debit_minor == tb.total_credit_minor == FIGURES["tb_totals_dr_eq_cr_minor"]
    assert tb_pairs(tb)["5100"][0] == FIGURES["tb_5100_dr_minor"]
    assert tb_pairs(tb)["2160"][1] == FIGURES["tb_2160_cr_minor"]
    assert tb.is_balanced and tb.currency_code == SCENARIO["functional_currency"]


def test_trial_balance_before_posting_and_in_other_entities_is_empty(world):
    session = world.session
    make_journal(world, MJ1)  # a draft never counts
    session.commit()
    assert trial_balance(session, world.mcuk, GL_DATE).rows == []
    for company in ("MIEG", "MPME"):
        assert trial_balance(session, world.company_ids[company], GL_DATE).rows == []


def test_mj_0002_is_rejected_for_the_bar_imbalance_and_changes_nothing(world):
    session = world.session
    post_mj1(world)
    ledger_before = session.scalar(select(func.count()).select_from(LedgerEntry))
    tb_before = tb_pairs(trial_balance(session, world.mcuk, GL_DATE))

    rejected = make_journal(world, MJ2)
    with pytest.raises(service.JournalError) as caught:
        service.submit(session, world.preparer, rejected.id)
    error = caught.value
    assert error.state_changed is True  # the caller must commit the recorded rejection
    session.commit()

    assert error.code == "journal_rejected" and error.http_status == 422
    expected_difference = FIGURES["mj_0002_imbalance_dr_minus_cr_minor"]
    assert error.extra["imbalance_minor"] == expected_difference
    assert error.extra["journal_id"] == rejected.id
    reason_codes = [reason["code"] for reason in error.extra["reasons"]]
    assert reason_codes == [FIGURES["mj_0002_validation"].split(":")[1].strip()]

    session.refresh(rejected)
    assert rejected.status == MJ2["status"].lower() == "rejected"
    assert rejected.journal_number == MJ2["id"]
    assert rejected.rejection_source == "validation"
    assert rejected.total_debit_minor == MJ2["totals"]["dr_functional_minor"]
    assert rejected.total_credit_minor == MJ2["totals"]["cr_functional_minor"]
    assert rejected.total_debit_minor - rejected.total_credit_minor == expected_difference
    assert service.parse_reasons(rejected) == error.extra["reasons"]
    assert service.imbalance_minor(rejected) == expected_difference

    ledger_after = session.scalar(select(func.count()).select_from(LedgerEntry))
    assert ledger_after - ledger_before == FIGURES["mj_0002_ledger_impact_minor"]
    assert tb_pairs(trial_balance(session, world.mcuk, GL_DATE)) == tb_before == expected_tb()
    assert (
        session.scalar(
            select(func.count()).select_from(AuditLog).where(AuditLog.action == "journal.rejected")
        )
        == 1
    )


def test_a_rejected_journal_cannot_be_approved_or_posted(world):
    session = world.session
    rejected = make_journal(world, MJ2)
    with pytest.raises(service.JournalError):
        service.submit(session, world.preparer, rejected.id)
    session.commit()
    for action in (service.approve, service.post):
        with pytest.raises(service.JournalError) as caught:
            action(session, world.approver, rejected.id)
        assert caught.value.code == "invalid_status" and caught.value.http_status == 409
    assert session.scalar(select(func.count()).select_from(JournalHeader)) == 1
