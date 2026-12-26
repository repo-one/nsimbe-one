"""Shared steps and fixtures of the Day 4 banking workflow tests (no tests in this module).

The workflow of scenario D, from the started reconciliation of `bank_world.recon`: the reconciler
(`harriet.lowe`) confirms the two proposals with the YAML reasons, prepares the fee and suspense
adjustments, the approver (`richard.ashworth`) approves them, the reconciler submits and the
approver signs off. Test modules re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    bank_template = bank_world.bank_template
    recon_template = bank_world.recon_template
    recon = bank_world.recon
    closed_template = helpers.closed_template
    closed = helpers.closed
"""

import shutil
from pathlib import Path

import bank_world
import pytest
from bank_world import scenario_d
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_db_engine
from app.engines.banking import adjustments, close, manual
from app.models import (
    BankStatement,
    ReconciliationException,
    ReconciliationMatch,
    ReconciliationMatchItem,
    ReconciliationSession,
)


def exceptions(bw, exception_type: str, *statuses: str) -> list[ReconciliationException]:
    """The session's exceptions of a type (not superseded unless a status is named)."""
    query = select(ReconciliationException).where(
        ReconciliationException.session_id == bw.rec.id,
        ReconciliationException.exception_type == exception_type,
    )
    if statuses:
        query = query.where(ReconciliationException.status.in_(statuses))
    else:
        query = query.where(ReconciliationException.status != "superseded")
    return list(bw.session.scalars(query.order_by(ReconciliationException.id)))


def proposal_for(bw, row_label: str) -> ReconciliationException:
    """The open R2 proposal of a statement row label (S04 ...)."""
    (found,) = [
        e
        for e in exceptions(bw, "reference_mismatch", "open")
        if e.bank_transaction_id == bw.labels[row_label]
    ]
    return found


def confirm_bar_proposals(bw) -> list[ReconciliationMatch]:
    """Confirm the two bar proposals with the YAML reasons, as the reconciler."""
    matches = []
    for manual_match in scenario_d()["inputs"]["manual_matches"]["matches"]:
        proposal = proposal_for(bw, manual_match["statement_row"])
        assert proposal.ledger_entry_id == bw.labels[manual_match["ledger_id"]]
        matches.append(
            manual.confirm_proposal(
                bw.session, bw.harriet, bw.rec, proposal.id, manual_match["reason"]
            )
        )
    return matches


def post_bar_adjustments(bw) -> dict[str, object]:
    """Prepare (harriet.lowe) and approve (richard.ashworth) the bank charges and suspense
    adjustments."""
    posted = {}
    for kind in ("bank_charges", "suspense"):
        adjustment = adjustments.propose_adjustment(bw.session, bw.harriet, bw.rec, kind)
        posted[kind] = adjustments.approve_adjustment(bw.session, bw.richard, bw.rec, adjustment.id)
    return posted


def finish_bar(bw) -> ReconciliationSession:
    """Everything from the confirmed proposals to the sign-off."""
    confirm_bar_proposals(bw)
    post_bar_adjustments(bw)
    close.submit_reconciliation(bw.session, bw.harriet, bw.rec)
    return close.close_reconciliation(bw.session, bw.richard, bw.rec)


def active_matches(bw, rule: str | None = None) -> list[ReconciliationMatch]:
    query = select(ReconciliationMatch).where(
        ReconciliationMatch.session_id == bw.rec.id, ReconciliationMatch.status == "active"
    )
    if rule:
        query = query.where(ReconciliationMatch.rule == rule)
    return list(bw.session.scalars(query.order_by(ReconciliationMatch.id)))


def match_pair(bw, match: ReconciliationMatch) -> tuple[list[int], list[int]]:
    """(bank transaction ids, ledger entry ids) of the active items of a match."""
    items = list(
        bw.session.scalars(
            select(ReconciliationMatchItem).where(
                ReconciliationMatchItem.match_id == match.id,
                ReconciliationMatchItem.is_active.is_(True),
            )
        )
    )
    return (
        sorted(i.bank_transaction_id for i in items if i.bank_transaction_id),
        sorted(i.ledger_entry_id for i in items if i.ledger_entry_id),
    )


@pytest.fixture(scope="module")
def closed_template(recon_template, tmp_path_factory) -> Path:
    """The bar reconciliation worked through to the sign-off, committed."""
    path = tmp_path_factory.mktemp("closed_world") / "template.sqlite3"
    shutil.copy(recon_template, path)
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        bw = bank_world._make_bank(session)
        bw.rec = session.scalars(select(ReconciliationSession)).one()
        statement = session.get(BankStatement, bw.rec.statement_id)
        bw.labels = {**bank_world.ledger_labels(bw), **bank_world.statement_row_ids(bw, statement)}
        finish_bar(bw)
        session.commit()
    engine.dispose()
    return path


@pytest.fixture
def closed(closed_template, tmp_path):
    """A `Bank` world with the bar reconciliation signed off: `.rec` and `.labels`."""
    path = Path(shutil.copy(closed_template, tmp_path / "closed.sqlite3"))
    engine = create_db_engine(f"sqlite:///{path.as_posix()}")
    with Session(bind=engine) as session:
        bw = bank_world._make_bank(session)
        bw.rec = session.scalars(select(ReconciliationSession)).one()
        statement = session.get(BankStatement, bw.rec.statement_id)
        bw.labels = {**bank_world.ledger_labels(bw), **bank_world.statement_row_ids(bw, statement)}
        yield bw
    engine.dispose()
