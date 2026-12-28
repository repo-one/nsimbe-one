"""The caller's approval queue."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, model_serializer

ApprovalType = Literal[
    "purchase_order",
    "supplier_invoice",
    "supplier_credit_note",
    "payment_batch",
    "timesheet",
    "customer_invoice",
    "customer_receipt",
    # Day 4. For `bank_adjustment` and `reconciliation_signoff` the id is the reconciliation id and
    # the number its session number; `suspense_clearance` id = suspense item id;
    # `opening_balance_journal` id = journal id; `bsr_review` id = the balance sheet
    # reconciliation id (and `period_id` is set).
    "bank_adjustment",
    "reconciliation_signoff",
    "suspense_clearance",
    "opening_balance_journal",
    "bsr_review",
    # Day 5: `fx_revaluation` id = revaluation id (number FXR-..., currency = the functional
    # currency, amount = the journal total); `fx_transaction` id = FX transaction id (sell
    # currency and amount); `intercompany_transaction` id = record id (transaction currency and
    # amount).
    "fx_revaluation",
    "fx_transaction",
    "intercompany_transaction",
]
ApprovalAction = Literal["approve", "release", "sign_off", "review"]


class ApprovalItem(BaseModel):
    type: ApprovalType
    id: int
    number: str
    counterparty: str
    amount_minor: int
    currency_code: str
    submitted_at: datetime | None
    action: ApprovalAction
    period_id: int | None = None  # the financial period of a `bsr_review` item

    @model_serializer(mode="wrap")
    def _omit_empty_period(self, handler):
        """Only a `bsr_review` item carries `period_id`; every other item keeps its Day 3 shape."""
        data = handler(self)
        if data.get("period_id") is None:
            data.pop("period_id", None)
        return data


class ApprovalQueue(BaseModel):
    company_id: int
    items: list[ApprovalItem]
    total: int
