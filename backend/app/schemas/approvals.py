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
    # Day 6: `counterparty` is the project code and `project_id` the project to open it under.
    # `project_budget` id = budget id; `project_take_on` id = take-on id (number = its
    # reference); `project_variation` id = variation id (number VO-...); `project_forecast` id =
    # forecast id; `work_in_progress` id = valuation id; `retention_release` id = release id
    # (number = the certificate number).
    "project_budget",
    "project_take_on",
    "project_variation",
    "project_forecast",
    "work_in_progress",
    "retention_release",
    # Day 7: `payroll_run` id = run id (number = run number, counterparty = pay group, amount = the
    # employer cost the approval posts); `expense_claim` id = claim id (action `manager_approve`
    # for the claimant's line manager, `finance_approve` for finance; counterparty = the
    # employee); `expense_reimbursement` id = batch id; `purchase_requisition` id = requisition id
    # (counterparty = the requester).
    "payroll_run",
    "expense_claim",
    "expense_reimbursement",
    "purchase_requisition",
]
ApprovalAction = Literal[
    "approve", "release", "sign_off", "review", "manager_approve", "finance_approve"
]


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
    project_id: int | None = None  # the project of a Day 6 project finance item

    @model_serializer(mode="wrap")
    def _omit_empty_period(self, handler):
        """Only a `bsr_review` item carries `period_id` and only a project item `project_id`;
        every other item keeps its Day 3 shape."""
        data = handler(self)
        for key in ("period_id", "project_id"):
            if data.get(key) is None:
                data.pop(key, None)
        return data


class ApprovalQueue(BaseModel):
    company_id: int
    items: list[ApprovalItem]
    total: int
