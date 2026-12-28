"""Billing, contract value and ledger revenue of a project (Day 6 AC10).

`calculate_project_billing(session, project_id, as_at)`:
    billed to date = approved take-on billed (take-on date <= as_at) + the functional amount of
    every line of an APPROVED customer invoice of kind `standard` that carries the project, with
    invoice (GL) date <= as_at. Retention-release invoices are not billing. Lines are listed
    (invoice number, id, date, customer, amount) so billing traces to its invoices.
    `ledger_revenue_minor` is shown separately: posted income-account (4000) entries with the
    project (credit less debit), GL date <= as_at. The entries themselves are returned as
    `revenue_lines` (GL date, journal number, line) so ledger revenue traces to the ledger.
`calculate_contract_value(session, project_id, as_at)`: original = sum of the project's active
    contracts signed on or before as_at (functional currency; a foreign-currency contract is
    converted at its signing rate); revised = original + approved variations' revenue change
    (effective date <= as_at).
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.ledger.money import convert_half_up
from app.engines.projects._common import load_project
from app.engines.projects.actuals import approved_take_on
from app.engines.projects.variations import approved_revenue_change
from app.models import (
    ChartOfAccount,
    Company,
    Contract,
    Customer,
    CustomerInvoice,
    CustomerInvoiceLine,
    JournalHeader,
    JournalLine,
    LedgerEntry,
    ProjectRevenue,
)


def calculate_contract_value(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    functional = session.get(Company, project.company_id).functional_currency_code
    contracts = []
    original = 0
    for contract in session.scalars(
        select(Contract)
        .where(
            Contract.project_id == project.id,
            Contract.status == "active",
            Contract.signed_on <= as_at,
        )
        .order_by(Contract.contract_number)
    ):
        value = (
            contract.contract_value_minor
            if contract.currency_code == functional
            else convert_half_up(contract.contract_value_minor, contract.signing_rate)
        )
        original += value
        contracts.append(
            {
                "contract_id": contract.id,
                "contract_number": contract.contract_number,
                "currency_code": contract.currency_code,
                "contract_value_minor": contract.contract_value_minor,
                "functional_value_minor": value,
                "signed_on": contract.signed_on,
            }
        )
    variations = approved_revenue_change(session, project.id, as_at)
    return {
        "contracts": contracts,
        "original_minor": original,
        "variation_revenue_change_minor": variations,
        "revised_minor": original + variations,
    }


def calculate_project_billing(session: Session, project_id: int, as_at: date) -> dict:
    project = load_project(session, project_id)
    lines: list[dict] = []
    take_on_billed = 0
    take_on = approved_take_on(session, project.id, as_at)
    if take_on is not None:
        for revenue in session.scalars(
            select(ProjectRevenue).where(
                ProjectRevenue.take_on_id == take_on.id, ProjectRevenue.kind == "billed"
            )
        ):
            take_on_billed += revenue.amount_minor
            lines.append(
                {
                    "source": "take_on",
                    "take_on_id": take_on.id,
                    "invoice_id": None,
                    "invoice_number": None,
                    "invoice_date": take_on.take_on_date,
                    "customer_code": None,
                    "reference": take_on.reference,
                    "amount_minor": revenue.amount_minor,
                }
            )
    invoiced = 0
    rows = session.execute(
        select(CustomerInvoice, CustomerInvoiceLine, Customer.code)
        .join(CustomerInvoiceLine, CustomerInvoiceLine.customer_invoice_id == CustomerInvoice.id)
        .join(Customer, Customer.id == CustomerInvoice.customer_id)
        .where(
            CustomerInvoice.company_id == project.company_id,
            CustomerInvoice.status == "approved",
            CustomerInvoice.invoice_kind == "standard",
            CustomerInvoice.invoice_date <= as_at,
            CustomerInvoiceLine.project_id == project.id,
        )
        .order_by(CustomerInvoice.invoice_date, CustomerInvoice.invoice_number)
    ).all()
    for invoice, line, customer_code in rows:
        invoiced += line.functional_amount_minor
        lines.append(
            {
                "source": "invoice",
                "take_on_id": None,
                "invoice_id": invoice.id,
                "invoice_number": invoice.invoice_number,
                "invoice_date": invoice.invoice_date,
                "customer_code": customer_code,
                "reference": invoice.invoice_number,
                "amount_minor": line.functional_amount_minor,
            }
        )
    revenue_rows = session.execute(
        select(LedgerEntry, JournalHeader, JournalLine, ChartOfAccount)
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .join(JournalHeader, JournalHeader.id == LedgerEntry.journal_id)
        .join(JournalLine, JournalLine.id == LedgerEntry.journal_line_id)
        .where(
            LedgerEntry.project_id == project.id,
            LedgerEntry.company_id == project.company_id,
            LedgerEntry.gl_date <= as_at,
            ChartOfAccount.account_type == "income",
        )
        .order_by(
            LedgerEntry.gl_date,
            JournalHeader.journal_number,
            JournalLine.line_number,
            LedgerEntry.id,
        )
    ).all()
    revenue_lines = [
        {
            "journal_id": journal.id,
            "journal_number": journal.journal_number,
            "gl_date": entry.gl_date,
            "line_number": journal_line.line_number,
            "account_code": account.code,
            "account_name": account.name,
            "description": journal_line.description,
            "customer_code": (
                entry.counterparty_code if entry.counterparty_type == "customer" else None
            ),
            "amount_minor": entry.credit_minor - entry.debit_minor,
        }
        for entry, journal, journal_line, account in revenue_rows
    ]
    return {
        "project_id": project.id,
        "as_at": as_at,
        "billed_minor": take_on_billed + invoiced,
        "take_on_billed_minor": take_on_billed,
        "invoiced_minor": invoiced,
        "ledger_revenue_minor": sum(line["amount_minor"] for line in revenue_lines),
        "lines": lines,
        "revenue_lines": revenue_lines,
        "note": (
            "Billed to date counts approved standard customer invoices only; retention-release "
            "invoices are reclassifications, not billing. Ledger revenue is shown separately."
        ),
    }
