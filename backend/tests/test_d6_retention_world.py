"""Helpers for the Day 6 contracts and retention tests (no tests in this module).

Builds scenario C's state in an isolated database the way the Day 3 AR tests do: C-J1 (invoice with
5% retention) and C-J2 (receipt) through the AR engine, the TIU contract registered with the demo
terms from `fixtures/day6_demo.yaml`. Every bar input is read from the frozen YAML at run time.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import ar_world
import gl_world
import yaml
from ar_world import AW, scenario
from sqlalchemy import func, select

from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.projects import retention
from app.engines.treasury import create_contract
from app.models import (
    Contract,
    Customer,
    CustomerInvoice,
    CustomerReceipt,
    Project,
    ReceiptAllocation,
)

DEMO_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "day6_demo.yaml"
PREPARER = "emma.whitfield"
APPROVER = "james.holloway"
RECEIPT_APPROVER = "richard.ashworth"

aw = ar_world.aw
world = ar_world.world
world_template = ar_world.world_template


def tiu_demo() -> dict:
    return yaml.safe_load(DEMO_FIXTURE.read_text(encoding="utf-8"))["tiu"]


def bar_c() -> dict:
    return scenario("C")


def journal_of(c: dict, journal_id: str) -> dict:
    (journal,) = [j for j in c["expected"]["journals"] if j["id"] == journal_id]
    return journal


@dataclass
class CWorld:
    aw: AW
    c: dict
    invoice: CustomerInvoice | None = None
    contract: Contract | None = None

    @property
    def session(self):
        return self.aw.session

    @property
    def inputs(self) -> dict:
        return self.c["inputs"]

    @property
    def figures(self) -> dict:
        return self.c["expected"]["figures"]

    def uid(self, username: str) -> int:
        return self.aw.uid(username)

    @property
    def reporting_date(self) -> date:
        """The disclosure date: the end of the month of the C-J2 receipt."""
        return month_end(self.inputs["receipt"]["date"])

    @property
    def after_release_1(self) -> date:
        return month_end(self.inputs["retention_release_1"]["certificate_date"])

    @property
    def after_receipt_1(self) -> date:
        return month_end(self.inputs["retention_release_1"]["received_date"])

    @property
    def after_receipt_2(self) -> date:
        return month_end(self.inputs["retention_release_2"]["received_date"])

    @property
    def future_period_names(self) -> tuple[str, ...]:
        """Periods holding C-J4, C-J5 and C-J6 (certificate/received dates from the YAML)."""
        r1, r2 = self.inputs["retention_release_1"], self.inputs["retention_release_2"]
        dates = [r1["received_date"], r2["certificate_date"], r2["received_date"]]
        return tuple(dict.fromkeys(period_name(date.fromisoformat(d)) for d in dates))

    @property
    def customer(self) -> Customer:
        code = self.inputs["customer"]["code"]
        return self.session.scalars(select(Customer).where(Customer.code == code)).one()

    @property
    def project(self) -> Project:
        code = self.inputs["project"]["code"]
        return self.session.scalars(select(Project).where(Project.code == code)).one()


def register_tiu_contract(cw: CWorld, **overrides) -> Contract:
    """The TIU contract with the demo terms (billing basis applications, no milestones)."""
    demo = tiu_demo()["contract"]
    data = {
        "company_id": cw.aw.mcuk,
        "contract_number": cw.inputs["project"]["contract"],
        "customer_id": cw.customer.id,
        "project_id": cw.project.id,
        "title": "Thames Infrastructure Upgrade",
        "currency_code": "GBP",
        "contract_value_minor": demo["contract_value_minor"],
        "signed_on": demo["signed_on"],
        "billing_basis": demo["billing_basis"],
        "retention_rate": demo["retention_rate"],
        "retention_release_1_share": demo["retention_release_1_share"],
        "defects_period_months": demo["defects_period_months"],
        "expected_completion_on": demo["expected_completion_on"],
    }
    data.update(overrides)
    contract = create_contract(cw.session, cw.uid(PREPARER), data)
    cw.session.commit()
    return contract


def standard_invoice(
    cw: CWorld,
    *,
    number: str | None,
    invoice_date: str,
    gross_minor: int,
    retention_rate: str = "5",
):
    """A standard TIU application invoice with retention, approved (posts)."""
    inputs = cw.inputs
    draft = create_customer_invoice_draft(
        cw.session,
        cw.uid(PREPARER),
        {
            "company_id": cw.aw.mcuk,
            "customer_code": inputs["customer"]["code"],
            "invoice_date": invoice_date,
            "project_code": inputs["project"]["code"],
            "contract_reference": inputs["project"]["contract"],
            "description": "interim application",
            "retention_rate": retention_rate,
            "number": number,
            "lines": [
                {
                    "description": "interim application",
                    "project_code": inputs["project"]["code"],
                    "amount_minor": gross_minor,
                }
            ],
        },
    )
    submit_customer_invoice(cw.session, cw.uid(PREPARER), draft.id)
    approve_customer_invoice(cw.session, cw.uid(APPROVER), draft.id)
    cw.session.commit()
    return draft


def receive(cw: CWorld, invoice: CustomerInvoice, receipt_date: str, amount_minor: int, ref: str):
    """A receipt allocated to one invoice through the Day 3 receipt flow (recorded and approved)."""
    receipt = create_receipt_draft(
        cw.session,
        cw.uid(PREPARER),
        {
            "company_id": cw.aw.mcuk,
            "customer_code": cw.inputs["customer"]["code"],
            "receipt_date": receipt_date,
            "amount_minor": amount_minor,
            "currency_code": "GBP",
            "payer_reference": ref,
            "allocations": [{"invoice_id": invoice.id, "amount_minor": amount_minor}],
        },
    )
    submit_receipt(cw.session, cw.uid(PREPARER), receipt.id)
    approve_receipt(cw.session, cw.uid(RECEIPT_APPROVER), receipt.id)
    cw.session.commit()
    return receipt


def build_c_j1_j2(aw: AW, *, with_contract: bool = True) -> CWorld:
    """C-J1 (invoice INV-UK-1195 with 5% retention) and C-J2 (its receipt), and the contract."""
    cw = CWorld(aw, bar_c())
    inputs = cw.inputs
    cw.invoice = standard_invoice(
        cw,
        number=inputs["invoice"]["id"],
        invoice_date=inputs["invoice"]["gl_date"],
        gross_minor=inputs["invoice"]["gross_value_minor"],
        retention_rate=inputs["retention"]["rate_pct"],
    )
    receive(
        cw,
        cw.invoice,
        inputs["receipt"]["date"],
        inputs["receipt"]["amount_minor"],
        inputs["receipt"]["customer_reference"],
    )
    if with_contract:
        cw.contract = register_tiu_contract(cw)
    return cw


def open_periods(aw: AW, *names: str) -> None:
    for name in names:
        gl_world.set_period_status(aw.world, "MCUK", name, "open")
    aw.session.commit()


def release_data(cw: CWorld, key: str, certificate_type: str, **overrides) -> dict:
    """Release inputs from the YAML block `retention_release_1` or `_2`."""
    block = cw.inputs[key]
    data = {
        "contract_id": cw.contract.id,
        "certificate_type": certificate_type,
        "certificate_number": block["certificate"],
        "certificate_date": block["certificate_date"],
        "release_invoice_number": block["release_invoice"],
    }
    data.update(overrides)
    return data


def prepare_and_approve(cw: CWorld, data: dict):
    row = retention.prepare_retention_release(cw.session, cw.uid(PREPARER), data)
    cw.session.commit()
    row = retention.approve_retention_release(cw.session, cw.uid(APPROVER), row.id)
    cw.session.commit()
    return row


def release_invoice(cw: CWorld, row) -> CustomerInvoice:
    return cw.session.get(CustomerInvoice, row.customer_invoice_id)


def cash_received_for(cw: CWorld, invoices: list[CustomerInvoice]) -> int:
    """Approved receipt allocations to exactly these invoices."""
    ids = [invoice.id for invoice in invoices]
    return int(
        cw.session.scalar(
            select(func.coalesce(func.sum(ReceiptAllocation.amount_minor), 0))
            .join(CustomerReceipt, CustomerReceipt.id == ReceiptAllocation.customer_receipt_id)
            .where(
                ReceiptAllocation.customer_invoice_id.in_(ids),
                CustomerReceipt.status == "approved",
            )
        )
    )


def to_date(text: str) -> date:
    return date.fromisoformat(text)


def month_end(text: str) -> date:
    """The last day of the month of an ISO date (a reporting date derived from a bar date)."""
    day = date.fromisoformat(text)
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def period_name(day: date) -> str:
    """The MCUK period name of a date, e.g. `Dec 2026`."""
    return f"{calendar.month_abbr[day.month]} {day.year}"


def days_before(text: str, days: int) -> date:
    return date.fromisoformat(text) - timedelta(days=days)
