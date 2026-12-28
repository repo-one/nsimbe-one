"""Carrying-amount inputs shared by AR and AP settlement (Day 5, AC4).

A foreign-currency document is carried at its original functional amount, less what earlier
settlements cleared, plus the adjustments of POSTED revaluation lines linked to it
(`fx_revaluation_lines.adjustment_minor`, signed Dr +). A receivable's carrying grows with a
positive adjustment; a payable's grows with a negative one (a credit). The carrying RATE of a
partial settlement is the closing rate of the document's latest posted revaluation, else the
document's own rate.

Only posted revaluations count (a proposed or rejected one has not touched the ledger). Pass
`as_at` to ignore revaluations dated after it (a balance as at an earlier date).
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FxRevaluation, FxRevaluationLine


@dataclass(frozen=True)
class LastRevaluation:
    """The latest posted revaluation of a document: what the API shows as `last_revaluation`."""

    revaluation_id: int
    revaluation_number: str
    revaluation_date: date
    closing_rate: str
    adjustment_minor: int  # this revaluation's adjustment on the document, signed Dr +

    def as_dict(self) -> dict:
        return {
            "revaluation_id": self.revaluation_id,
            "revaluation_number": self.revaluation_number,
            "revaluation_date": self.revaluation_date,
            "closing_rate": self.closing_rate,
            "adjustment_minor": self.adjustment_minor,
        }


def posted_revaluations(
    session: Session,
    *,
    customer_invoice_id: int | None = None,
    supplier_invoice_id: int | None = None,
    supplier_credit_note_id: int | None = None,
    as_at: date | None = None,
) -> tuple[int, LastRevaluation | None]:
    """(sum of `adjustment_minor` Dr +, latest posted revaluation) of the linked document."""
    if customer_invoice_id is not None:
        link = FxRevaluationLine.customer_invoice_id == customer_invoice_id
    elif supplier_invoice_id is not None:
        link = FxRevaluationLine.supplier_invoice_id == supplier_invoice_id
    elif supplier_credit_note_id is not None:
        link = FxRevaluationLine.supplier_credit_note_id == supplier_credit_note_id
    else:
        raise ValueError("name the document: customer_invoice_id, supplier_invoice_id or a note")
    query = (
        select(FxRevaluation, FxRevaluationLine)
        .join(FxRevaluationLine, FxRevaluationLine.revaluation_id == FxRevaluation.id)
        .where(FxRevaluation.status == "posted", link)
        .order_by(FxRevaluation.revaluation_date, FxRevaluation.id, FxRevaluationLine.item_number)
    )
    if as_at is not None:
        query = query.where(FxRevaluation.revaluation_date <= as_at)
    total = 0
    last: LastRevaluation | None = None
    for revaluation, line in session.execute(query):
        total += line.adjustment_minor
        if last is None or last.revaluation_id != revaluation.id:
            last = LastRevaluation(
                revaluation.id,
                revaluation.revaluation_number,
                revaluation.revaluation_date,
                line.closing_rate,
                line.adjustment_minor,
            )
        else:  # two lines of one revaluation on one document: same closing rate, adjustments add
            last = LastRevaluation(
                last.revaluation_id,
                last.revaluation_number,
                last.revaluation_date,
                last.closing_rate,
                last.adjustment_minor + line.adjustment_minor,
            )
    return total, last


def carrying_rate(last: LastRevaluation | None, document_rate: str) -> str:
    """Closing rate of the latest posted revaluation, else the document's own rate."""
    return last.closing_rate if last is not None else document_rate
