"""Helpers for the Day 5 treasury engine tests (no tests in this module).

Builds on `ap_world` (migrated temp database with the demo actors and the bar's EURGBP rates parsed
from CONVENTIONS at run time). Everything that belongs to the bar's EUR 2m contract is read from
`scenario-day5-eur-2m-contract.yaml` at run time; nothing is copied into test code. Test modules
re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    ap = ap_world.ap
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from ap_world import Ap, add_bank_account, add_rate, scenario
from sqlalchemy import select

from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    approve_receipt,
    create_customer,
    create_customer_invoice_draft,
    create_receipt_draft,
    submit_customer_invoice,
    submit_receipt,
)
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.engines.treasury import create_contract
from app.models import (
    BankAccount,
    Contract,
    Customer,
    CustomerInvoice,
    FinancialPeriod,
    Project,
)

BAR_SLUG = "day5-eur-2m-contract"
CONTRACT_USER = "hannah.doyle"
INVOICE_PREPARER, INVOICE_APPROVER = "emma.whitfield", "james.holloway"
RECEIPT_RECORDER, RECEIPT_APPROVER = "emma.whitfield", "richard.ashworth"
REVALUATION_PREPARER, REVALUATION_APPROVER = "harriet.lowe", "richard.ashworth"


def spec() -> dict:
    """The EUR 2m contract scenario, read from the frozen YAML."""
    return scenario(BAR_SLUG)


def half_up(amount: int, rate: str) -> int:
    """HALF_UP(amount x rate) computed independently of the engines (abs value, sign re-applied)."""
    value = int((Decimal(abs(amount)) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -value if amount < 0 else value


def rate_on(on: date) -> str:
    """The bar's EURGBP rate on a date (parsed from CONVENTIONS section 4)."""
    from ap_world import bar_rates

    return dict(bar_rates())[on]


# --- parties, bank accounts, funding -------------------------------------------------------------


def ensure_noordzee(ap: Ap) -> Customer:
    """The contract's customer (code and name from the YAML), created through the AR engine."""
    customer = spec()["inputs"]["customer"]
    found = ap.session.scalars(select(Customer).where(Customer.code == customer["code"])).first()
    if found:
        return found
    return create_customer(
        ap.session,
        ap.u(INVOICE_PREPARER),
        {
            "company_id": ap.mcuk,
            "code": customer["code"],
            "name": customer["name"],
            "country_code": "NL",
            "currency_code": "EUR",
            "payment_terms_days": 30,
        },
    )


def eur_bank(ap: Ap) -> BankAccount:
    """The contract's EUR bank account (code and GL account from the YAML)."""
    receipt = spec()["inputs"]["receipt"]
    found = ap.session.scalars(
        select(BankAccount).where(BankAccount.code == receipt["bank_account"])
    ).first()
    return found or add_bank_account(
        ap.session,
        ap.mcuk,
        code=receipt["bank_account"],
        currency="EUR",
        gl_code=receipt["account"],
    )


def gbp_bank(ap: Ap, company: str = "MCUK") -> BankAccount:
    """The company's GBP operating account (the world's, on 1010)."""
    return ap.session.scalars(
        select(BankAccount).where(
            BankAccount.company_id == ap.company_ids[company],
            BankAccount.currency_code == "GBP",
            BankAccount.is_active,
        )
    ).first()


def fund(ap: Ap, bank: BankAccount, amount_minor: int, on: date) -> None:
    """Put `amount_minor` into a bank account through a real flow.

    A GBP account of MCUK: a manual journal Dr the bank's GL account / Cr 3000 (manual journals are
    GBP only on Day 2). A EUR account of MCUK: an approved EUR invoice to the contract customer and
    a full receipt into the account on the same day (same rate, no realised FX)."""
    from app.models import ChartOfAccount

    if bank.currency_code == "EUR":
        code = spec()["inputs"]["customer"]["code"]
        ensure_noordzee(ap)
        invoice = customer_invoice(ap, customer_code=code, amount_minor=amount_minor, on=on)
        receipt(ap, invoice, bank, amount=amount_minor, on=on)
        return
    code = ap.session.scalars(
        select(ChartOfAccount.code).where(ChartOfAccount.id == bank.gl_account_id)
    ).one()
    journal = service.create_draft(
        ap.session,
        ap.preparer,
        JournalInput(
            company_id=bank.company_id,
            journal_type="standard",
            gl_date=on,
            description="Test funding",
            lines=[LineInput(code, "Dr", amount_minor), LineInput("3000", "Cr", amount_minor)],
        ),
    )
    service.submit(ap.session, ap.preparer, journal.id)
    service.approve(ap.session, ap.approver, journal.id)
    service.post(ap.session, ap.poster, journal.id)
    ap.session.commit()


def foreign_rate(ap: Ap, from_currency: str, to_currency: str, on: date, rate: str) -> None:
    """Insert a (test) rate row for a pair other than the bar's EURGBP."""
    add_rate(ap, on, rate, from_currency=from_currency, to_currency=to_currency)
    ap.session.commit()


# --- the contract and its K journals -----------------------------------------------------------


def contract_data(ap: Ap, **overrides) -> dict:
    """Registration data of the bar's contract, from the YAML (shares and amounts included)."""
    inputs = spec()["inputs"]
    customer = ensure_noordzee(ap)
    project = ap.session.scalars(
        select(Project).where(Project.code == inputs["project"]["code"])
    ).one()
    data = {
        "company_id": ap.mcuk,
        "contract_number": inputs["project"]["contract"],
        "customer_id": customer.id,
        "project_id": project.id,
        "title": inputs["project"]["name"],
        "currency_code": "EUR",
        "contract_value_minor": inputs["project"]["contract_value_eur_minor"],
        "signed_on": inputs["project"]["signed_date"],
        "milestones": [
            {
                "code": m["id"],
                "description": f"Milestone {m['id']}",
                "share_percent": m["share_pct"],
                "amount_minor": m["eur_minor"],
            }
            for m in inputs["milestones"]
        ],
    }
    data.update(overrides)
    return data


def register_contract(ap: Ap, **overrides) -> Contract:
    contract = create_contract(ap.session, ap.u(CONTRACT_USER), contract_data(ap, **overrides))
    ap.session.commit()
    return contract


def customer_invoice(
    ap: Ap,
    *,
    customer_code: str,
    amount_minor: int,
    on: date,
    number: str | None = None,
    due: date | None = None,
    approve: bool = True,
    contract_reference: str | None = None,
) -> CustomerInvoice:
    """A project CBE invoice of one line (account 4000 as the AR engine posts it), approved by
    default (the preparer and approver differ)."""
    invoice = create_customer_invoice_draft(
        ap.session,
        ap.u(INVOICE_PREPARER),
        {
            "company_id": ap.mcuk,
            "customer_code": customer_code,
            "invoice_date": on,
            "due_date": due,
            "project_code": spec()["inputs"]["project"]["code"],
            "contract_reference": contract_reference,
            "description": "Test invoice",
            "number": number,
            "lines": [
                {
                    "description": "Test invoice line",
                    "project_code": spec()["inputs"]["project"]["code"],
                    "amount_minor": amount_minor,
                }
            ],
        },
    )
    if approve:
        submit_customer_invoice(ap.session, ap.u(INVOICE_PREPARER), invoice.id)
        approve_customer_invoice(ap.session, ap.u(INVOICE_APPROVER), invoice.id)
    ap.session.commit()
    return invoice


def k_invoice(ap: Ap) -> CustomerInvoice:
    """K-J1: milestone 1's invoice, the amount, date and number from the YAML."""
    inputs = spec()["inputs"]
    m1 = inputs["m1_invoice"]
    ensure_noordzee(ap)
    return customer_invoice(
        ap,
        customer_code=inputs["customer"]["code"],
        amount_minor=m1["eur_minor"],
        on=date.fromisoformat(m1["gl_date"]),
        number=m1["id"],
        contract_reference=inputs["project"]["contract"],
    )


def receipt(ap: Ap, invoice: CustomerInvoice, bank: BankAccount, *, amount: int, on: date | str):
    """A receipt allocated to one invoice into `bank` (emma records, richard approves)."""
    receipt_ = create_receipt_draft(
        ap.session,
        ap.u(RECEIPT_RECORDER),
        {
            "company_id": ap.mcuk,
            "customer_code": spec()["inputs"]["customer"]["code"],
            "receipt_date": on,
            "amount_minor": amount,
            "currency_code": invoice.currency_code,
            "bank_account_id": bank.id,
            "payer_reference": "NOORDZEE M1",
            "allocations": [{"invoice_id": invoice.id, "amount_minor": amount}],
        },
    )
    submit_receipt(ap.session, ap.u(RECEIPT_RECORDER), receipt_.id)
    approve_receipt(ap.session, ap.u(RECEIPT_APPROVER), receipt_.id)
    ap.session.commit()
    return receipt_


def k_receipt(ap: Ap, invoice: CustomerInvoice, bank: BankAccount):
    """K-J2: the part receipt of the contract, amount and date from the YAML."""
    data = spec()["inputs"]["receipt"]
    return receipt(ap, invoice, bank, amount=data["eur_minor"], on=data["date"])


def contract_world(ap: Ap, *, link: bool = True, receive: bool = True):
    """The contract registered, K-J1 posted, M1 linked, K-J2 received into the EUR bank account.
    Returns `(contract, invoice, bank, receipt)` (receipt None when not received)."""
    from app.engines.treasury import link_milestone_invoice, list_milestones

    contract = register_contract(ap)
    invoice = k_invoice(ap)
    bank = eur_bank(ap)
    if link:
        first = list_milestones(ap.session, contract.id)[0]
        link_milestone_invoice(ap.session, ap.u(CONTRACT_USER), contract.id, first.id, invoice.id)
        ap.session.commit()
    received = k_receipt(ap, invoice, bank) if receive else None
    return contract, invoice, bank, received


def period_id(ap: Ap, company: str, on: date) -> int:
    return ap.session.scalars(
        select(FinancialPeriod.id).where(
            FinancialPeriod.company_id == ap.company_ids[company],
            FinancialPeriod.start_date <= on,
            FinancialPeriod.end_date >= on,
        )
    ).one()


def approved_supplier_invoice(
    ap: Ap, *, amount_minor: int, on: date, due: date, supplier: str = "SUP-UK-TEST", number: str
):
    """An approved AP invoice with an explicit due date (sophie prepares, james approves)."""
    invoice = ap_engine.create_invoice_draft(
        ap.session,
        ap.u("sophie.hartley"),
        {
            "company_id": ap.mcuk,
            "invoice_type": "standard",
            "counterparty_code": supplier,
            "supplier_invoice_number": number,
            "invoice_date": on,
            "due_date": due,
            "lines": [
                {
                    "account_code": "5100",
                    "description": "Test materials",
                    "project_code": "LCT",
                    "amount_minor": amount_minor,
                }
            ],
        },
    )
    ap_engine.submit_invoice(ap.session, ap.u("sophie.hartley"), invoice.id)
    ap_engine.approve_invoice(ap.session, ap.u("james.holloway"), invoice.id)
    ap.session.commit()
    return invoice


def day(on: date, days: int) -> date:
    return on + timedelta(days=days)
