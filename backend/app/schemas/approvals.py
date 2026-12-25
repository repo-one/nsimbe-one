"""The caller's approval queue."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ApprovalType = Literal[
    "purchase_order",
    "supplier_invoice",
    "supplier_credit_note",
    "payment_batch",
    "timesheet",
    "customer_invoice",
    "customer_receipt",
]
ApprovalAction = Literal["approve", "release"]


class ApprovalItem(BaseModel):
    type: ApprovalType
    id: int
    number: str
    counterparty: str
    amount_minor: int
    currency_code: str
    submitted_at: datetime | None
    action: ApprovalAction


class ApprovalQueue(BaseModel):
    company_id: int
    items: list[ApprovalItem]
    total: int
