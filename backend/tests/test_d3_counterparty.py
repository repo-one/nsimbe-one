"""Day 3 piece P1: a journal line's counterparty code must exist in master data of the journal's
company (closes the Day 2 promise), for manual journals and for sub-ledger journals.
"""

from datetime import date

import gl_world
import pytest
import yaml
from gl_world import BAR, journal_input, line
from sqlalchemy import func, select

from app.engines.ledger import service
from app.engines.ledger.subledger import SubledgerLine, post_subledger_journal
from app.models import AuditLog, JournalHeader, JournalLine, LedgerEntry

world_template = gl_world.world_template
world = gl_world.world


def _bar_codes() -> dict[str, str]:
    inputs = {
        letter: yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))[
            "inputs"
        ]
        for letter in "ABC"
    }
    return {
        "supplier": inputs["A"]["supplier"]["code"],
        "contractor": inputs["B"]["contractor"]["code"],
        "customer": inputs["C"]["customer"]["code"],
    }


def _counts(world) -> tuple[int, int, int, int]:
    session = world.session
    return tuple(
        session.scalar(select(func.count()).select_from(model))
        for model in (JournalHeader, JournalLine, LedgerEntry, AuditLog)
    )


def _manual(world, kind: str, code: str | None, *, company: str = "MCUK"):
    project = lambda name: name if company == "MCUK" else None  # noqa: E731  (MCUK projects only)
    account, side_account = ("2100", "5100") if kind != "customer" else ("1100", "4000")
    if kind == "customer":
        lines = [
            line(account, "Dr", 500, counterparty_type=kind, counterparty_code=code),
            line(side_account, "Cr", 500, project_code=project("TIU")),
        ]
    else:
        lines = [
            line(side_account, "Dr", 500, project_code=project("LCT")),
            line(account, "Cr", 500, counterparty_type=kind, counterparty_code=code),
        ]
    return journal_input(world, lines, company=company)


def _refused(world, data, *, update_of: int | None = None, expect_line: int = 2):
    before = _counts(world)
    with pytest.raises(service.JournalError) as caught:
        if update_of is None:
            service.create_draft(world.session, world.preparer, data)
        else:
            service.update_draft(world.session, world.preparer, update_of, data)
    error = caught.value
    assert (error.code, error.http_status, error.state_changed) == (
        "unknown_counterparty",
        422,
        False,
    )
    assert error.extra == {"line": expect_line}
    world.session.rollback()
    assert _counts(world) == before  # nothing saved, no audit row
    return error


# --- manual journals ------------------------------------------------------------


@pytest.mark.parametrize("kind", ["supplier", "contractor", "customer"])
def test_a_real_counterparty_of_the_journals_company_is_accepted(world, kind):
    codes = {"supplier": "SUP-UK-TEST", "contractor": "CON-UK-TEST", "customer": "CUS-UK-TEST"}
    expect_line = 1 if kind == "customer" else 2
    journal = service.create_draft(world.session, world.preparer, _manual(world, kind, codes[kind]))
    stored = world.session.scalars(
        select(JournalLine).where(
            JournalLine.journal_id == journal.id, JournalLine.line_number == expect_line
        )
    ).one()
    assert (stored.counterparty_type, stored.counterparty_code) == (kind, codes[kind])


@pytest.mark.parametrize("kind", ["supplier", "contractor", "customer"])
def test_the_bar_party_codes_read_from_the_yaml_are_accepted(world, kind):
    code = _bar_codes()[kind]
    assert service.create_draft(world.session, world.preparer, _manual(world, kind, code)).id


@pytest.mark.parametrize("kind", ["supplier", "contractor", "customer"])
def test_an_unknown_code_is_refused_at_create_and_nothing_is_saved(world, kind):
    _refused(world, _manual(world, kind, "SUP-UK-NOPE"), expect_line=1 if kind == "customer" else 2)


def test_a_code_of_another_type_is_refused(world):
    # CUS-UK-TEST exists, but as a customer: it is not a supplier.
    _refused(world, _manual(world, "supplier", "CUS-UK-TEST"))
    _refused(world, _manual(world, "contractor", "SUP-UK-TEST"))
    _refused(world, _manual(world, "customer", "CON-UK-TEST"), expect_line=1)


def test_another_companys_code_is_refused_both_ways(world):
    # SUP-IE-TEST belongs to MIEG, SUP-UK-TEST to MCUK.
    _refused(world, _manual(world, "supplier", "SUP-IE-TEST"))
    _refused(world, _manual(world, "supplier", "SUP-UK-TEST", company="MIEG"))
    # In its own company the Irish supplier is accepted.
    own = service.create_draft(
        world.session, world.preparer, _manual(world, "supplier", "SUP-IE-TEST", company="MIEG")
    )
    assert own.company_id == world.company_ids["MIEG"]


def test_a_code_without_a_type_is_refused(world):
    data = journal_input(
        world,
        [
            line("5100", "Dr", 500, project_code="LCT"),
            line("2100", "Cr", 500, counterparty_code="SUP-UK-TEST"),
        ],
    )
    _refused(world, data)


def test_a_line_without_a_code_is_left_to_the_journal_validation(world):
    # Day 2 behaviour: a control account without a counterparty is rejected at submit, not create.
    data = journal_input(
        world,
        [line("5100", "Dr", 500, project_code="LCT"), line("2100", "Cr", 500)],
    )
    journal = service.create_draft(world.session, world.preparer, data)
    with pytest.raises(service.JournalError) as caught:
        service.submit(world.session, world.preparer, journal.id)
    assert caught.value.code == "journal_rejected"


def test_the_check_applies_at_update_and_keeps_the_old_lines(world):
    journal = service.create_draft(
        world.session, world.preparer, _manual(world, "supplier", "SUP-UK-TEST")
    )
    world.session.commit()
    _refused(world, _manual(world, "supplier", "SUP-UK-NOPE"), update_of=journal.id)
    kept = world.session.scalars(
        select(JournalLine.counterparty_code).where(JournalLine.journal_id == journal.id)
    ).all()
    assert "SUP-UK-TEST" in kept
    # A valid replacement is accepted.
    service.update_draft(
        world.session, world.preparer, journal.id, _manual(world, "contractor", "CON-UK-TEST")
    )
    codes = set(
        world.session.scalars(
            select(JournalLine.counterparty_code).where(JournalLine.journal_id == journal.id)
        )
    )
    assert "CON-UK-TEST" in codes


def test_a_valid_manual_journal_still_goes_all_the_way_to_posted(world):
    data = _manual(world, "supplier", "SUP-UK-TEST")
    journal = service.create_draft(world.session, world.preparer, data)
    service.submit(world.session, world.preparer, journal.id)
    service.approve(world.session, world.approver, journal.id)
    service.post(world.session, world.poster, journal.id)
    assert journal.status == "posted"


def test_check_counterparty_is_callable_directly(world):
    service.check_counterparty(world.session, world.mcuk, 1, None, None)  # nothing to check
    service.check_counterparty(world.session, world.mcuk, 1, "supplier", "SUP-UK-TEST")
    with pytest.raises(service.JournalError) as caught:
        service.check_counterparty(world.session, world.mcuk, 3, "supplier", "SUP-UK-NOPE")
    assert caught.value.code == "unknown_counterparty"
    assert caught.value.extra == {"line": 3}
    assert "Line 3" in caught.value.message and "SUP-UK-NOPE" in caught.value.message


# --- sub-ledger journals --------------------------------------------------------


def _subledger(world, code: str | None, kind: str = "supplier", *, company: str = "MCUK"):
    currency = "EUR" if company == "MIEG" else "GBP"
    return post_subledger_journal(
        world.session,
        company_id=world.company_ids[company],
        source="ap_invoice",
        source_reference="DOC-1",
        gl_date=date(2026, 11, 3),
        description="Supplier invoice DOC-1",
        lines=[
            SubledgerLine(
                "5100",
                "Dr",
                currency,
                1000,
                "1.0000",
                project_code="LCT" if currency == "GBP" else None,
            ),
            SubledgerLine(
                "2100",
                "Cr",
                currency,
                1000,
                "1.0000",
                counterparty_type=kind,
                counterparty_code=code,
            ),
        ],
        prepared_by_user_id=world.preparer,
        approved_by_user_id=world.approver,
        posted_by_user_id=world.poster,
    )


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        ("supplier", "SUP-UK-NOPE"),  # unknown
        ("supplier", "CUS-UK-TEST"),  # a customer, not a supplier
        ("contractor", "SUP-UK-TEST"),  # a supplier, not a contractor
        ("supplier", "SUP-IE-TEST"),  # another company's supplier
    ],
)
def test_a_sub_ledger_journal_with_an_unknown_counterparty_is_refused_and_saves_nothing(
    world, kind, code
):
    before = _counts(world)
    with pytest.raises(service.JournalError) as caught:
        _subledger(world, code, kind)
    error = caught.value
    assert (error.code, error.http_status, error.state_changed) == (
        "unknown_counterparty",
        422,
        False,
    )
    assert error.extra == {"line": 2}
    world.session.rollback()
    assert _counts(world) == before


def test_a_sub_ledger_journal_with_real_parties_posts_and_the_number_is_not_consumed_by_a_refusal(
    world,
):
    with pytest.raises(service.JournalError):
        _subledger(world, "SUP-UK-NOPE")
    journal = _subledger(world, "SUP-UK-TEST")
    assert journal.status == "posted"
    assert journal.journal_number == "AP-UK-2026-11-0001"
    eur = _subledger(world, "SUP-IE-TEST", company="MIEG")
    assert eur.status == "posted"
