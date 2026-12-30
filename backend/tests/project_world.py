"""Helpers for the Day 6 project finance engine tests (no tests in this module).

Builds on `ap_world` (migrated temp database with the demo actors) and adds what scenario F needs:
the F bar file (read at run time), the demo inputs from `fixtures/day6_demo.yaml`, the BTH
customer, the two PO suppliers, and builders that walk the F state through the real engines:

    build_f_take_on_path(pw)   take-on of the history, budget, contract, two POs, forecast
    build_f_ledger_path(pw)    no take-on: the cost posted as October 2026 journals with the project
                               and the £7.5m billed through approved AR invoices (equivalence, D1)

Test modules re-export the fixtures:

    world_template = gl_world.world_template
    ap_template = ap_world.ap_template
    ap = ap_world.ap

Contract registration: `create_contract` is called with the billing basis and retention terms of
the demo fixture when the function accepts them (P3's Day 6 extension), else with the Day 5
signature and one 100% milestone; `Pw.contract_mode` records which was used.
"""

import inspect
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml
from ap_world import Ap
from approval_world import grant_roles
from gl_world import BAR
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines import ap as ap_engine
from app.engines.ar import (
    approve_customer_invoice,
    create_customer_invoice_draft,
    submit_customer_invoice,
)
from app.engines.ledger import service
from app.engines.ledger.service import JournalInput, LineInput
from app.engines.projects import actuals, budgets, forecasts, take_on
from app.engines.projects.categories import COST_CATEGORIES
from app.engines.treasury import create_contract
from app.models import Customer, Department, JournalHeader, Project, Supplier, User

DEMO_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "day6_demo.yaml"
ACCOUNT_FOR_CATEGORY = {
    "materials": "5100",
    "subcontract": "5200",
    "labour": "6000",
    "plant_and_preliminaries": "6300",
}
EXTRA_USERS = ("rachel.stanton",)


def bar_f() -> dict:
    return yaml.safe_load((BAR / "scenario-F.yaml").read_text(encoding="utf-8"))


def demo() -> dict:
    return yaml.safe_load(DEMO_FIXTURE.read_text(encoding="utf-8"))


def f_inputs() -> dict:
    return bar_f()["inputs"]


def f_figures() -> dict:
    return bar_f()["expected"]["figures"]


def reporting_date() -> date:
    return date.fromisoformat(f_inputs()["reporting_date"])


@dataclass
class Pw:
    """The AP world plus the Day 6 helpers."""

    ap: Ap
    contract_mode: str = "not_registered"

    @property
    def session(self) -> Session:
        return self.ap.session

    def u(self, username: str) -> int:
        return self.ap.u(username)

    @property
    def mcuk(self) -> int:
        return self.ap.mcuk

    def project_id(self, code: str = "BTH") -> int:
        return self.session.scalars(select(Project.id).where(Project.code == code)).one()


def make_pw(ap: Ap) -> Pw:
    """Add the users, customer and suppliers the demo fixture needs."""
    session = ap.session
    department = session.scalars(select(Department.id)).first()
    for username in EXTRA_USERS:
        if username not in ap.user_ids:
            user = User(
                username=username,
                email=f"{username}@marrenby-construction.example",
                full_name=username.replace(".", " ").title(),
                job_title="Test user",
                home_company_id=ap.mcuk,
                department_id=department,
                password_hash="x",
            )
            session.add(user)
            session.flush()
            ap.user_ids[username] = user.id
    grant_roles(session)  # Day 9 P4: approver roles for the new users
    customer = f_inputs()["project"]
    if not session.scalars(
        select(Customer.id).where(Customer.code == customer["customer_code"])
    ).first():
        session.add(
            Customer(
                company_id=ap.mcuk,
                code=customer["customer_code"],
                name=customer["customer"],
                country_code="GB",
                currency_code="GBP",
                payment_terms_days=30,
            )
        )
    for po in demo()["bth"]["purchase_orders"]:
        if not session.scalars(
            select(Supplier.id).where(Supplier.code == po["supplier_code"])
        ).first():
            session.add(
                Supplier(
                    company_id=ap.mcuk,
                    code=po["supplier_code"],
                    name=f"Demo supplier {po['supplier_code']}",
                    country_code="GB",
                    currency_code="GBP",
                    payment_terms_days=30,
                    supplier_type="subcontractor" if po["account_code"] == "5200" else "materials",
                )
            )
    session.flush()
    return Pw(ap)


# --- the F state through the engines -------------------------------------------------------------


def costs_by_category() -> dict[str, int]:
    """The bar's actual cost breakdown keyed by category (from `actual_cost_breakdown`)."""
    raw = f_inputs()["actual_cost_breakdown"]
    return {key.removesuffix("_minor"): value for key, value in raw.items()}


def commitments_by_category() -> dict[str, int]:
    raw = f_inputs()["open_commitments_breakdown"]
    return {key.removesuffix("_minor"): value for key, value in raw.items()}


def register_bth_contract(pw: Pw):
    """The BTH contract: bar number and value, demo signed date and terms (see module docstring)."""
    project = f_inputs()["project"]
    d = demo()["bth"]["contract"]
    customer = pw.session.scalars(
        select(Customer).where(Customer.code == project["customer_code"])
    ).one()
    value = f_inputs()["contract_value_minor"]
    data = {
        "company_id": pw.mcuk,
        "contract_number": project["contract"],
        "customer_id": customer.id,
        "project_id": pw.project_id(project["code"]),
        "title": project["name"],
        "currency_code": "GBP",
        "contract_value_minor": value,
        "signed_on": d["signed_on"],
        "milestones": [
            {
                "code": "M1",
                "description": "Contract value (applications are interim)",
                "share_percent": "100.00",
                "amount_minor": value,
            }
        ],
    }
    if "billing_basis" in inspect.getsource(create_contract):
        data["billing_basis"] = d["billing_basis"]
        data["retention_rate"] = d["retention_rate"]
        pw.contract_mode = "day6_terms"
        if d["billing_basis"] == "applications":
            data["milestones"] = []
    else:
        pw.contract_mode = "day5_one_milestone"
    contract = create_contract(pw.session, pw.u("hannah.doyle"), data)
    pw.session.flush()
    return contract


def create_budget(pw: Pw, *, approve: bool = True):
    d = demo()["bth"]
    budget = budgets.create_original_budget(
        pw.session,
        pw.u(d["demo_users"]["preparer"]),
        {"project_id": pw.project_id(), "lines": d["budget_lines"], "notes": "Original budget"},
    )
    if approve:
        budgets.approve_budget(pw.session, pw.u(d["demo_users"]["budget_approver"]), budget.id)
    return budget


def create_take_on(pw: Pw, *, approve: bool = True):
    d = demo()["bth"]
    record = take_on.prepare_take_on(
        pw.session,
        pw.u(d["demo_users"]["preparer"]),
        {
            "project_id": pw.project_id(),
            "take_on_date": d["take_on"]["take_on_date"],
            "reference": d["take_on"]["reference"],
            "notes": d["take_on"]["notes"],
            "costs": costs_by_category(),
            "billed_minor": f_inputs()["billed_to_date_minor"],
        },
    )
    if approve:
        take_on.approve_take_on(pw.session, pw.u(d["demo_users"]["take_on_approver"]), record.id)
    return record


def create_pos(pw: Pw, *, approve: bool = True) -> list:
    """The two BTH POs: quantity 1.00 each at the demo amount (the bar's commitment amounts)."""
    d = demo()["bth"]
    users = d["demo_users"]
    orders = []
    for spec in d["purchase_orders"]:
        po = ap_engine.create_po_draft(
            pw.session,
            pw.u(users["po_raiser"]),
            {
                "company_id": pw.mcuk,
                "supplier_code": spec["supplier_code"],
                "order_date": spec["order_date"],
                "lines": [
                    {
                        "description": spec["description"],
                        "account_code": spec["account_code"],
                        "project_code": "BTH",
                        "quantity_centi": 100,
                        "unit": "lot",
                        "unit_price_minor": spec["amount_minor"],
                    }
                ],
            },
        )
        if approve:
            ap_engine.submit_po(pw.session, pw.u(users["po_raiser"]), po.id)
            ap_engine.approve_po(pw.session, pw.u(users["po_approver"]), po.id)
        orders.append(po)
    return orders


def create_forecast(pw: Pw, *, approve: bool = True):
    d = demo()["bth"]
    users = d["demo_users"]
    forecast = forecasts.prepare_forecast(
        pw.session,
        pw.u(users["preparer"]),
        {
            "project_id": pw.project_id(),
            "forecast_date": d["forecast"]["forecast_date"],
            "commentary": d["forecast"]["commentary"],
            "lines": d["forecast"]["lines"],
        },
    )
    if approve:
        forecasts.approve_forecast(pw.session, pw.u(users["forecast_approver"]), forecast.id)
    return forecast


def build_f_take_on_path(pw: Pw) -> dict:
    """Contract, budget, take-on, POs, forecast. Returns the created records."""
    contract = register_bth_contract(pw)
    budget = create_budget(pw)
    record = create_take_on(pw)
    orders = create_pos(pw)
    forecast = create_forecast(pw)
    pw.session.flush()
    return {
        "contract": contract,
        "budget": budget,
        "take_on": record,
        "orders": orders,
        "forecast": forecast,
    }


def journal_count(session: Session) -> int:
    return len(session.scalars(select(JournalHeader.id)).all())


def post_cost_journal(
    pw: Pw, category: str, amount: int, *, gl_date: date, reference: str | None = None
) -> JournalHeader:
    """A manual accrual journal: Dr a category account with the project BTH / Cr 2160, posted
    (hannah prepares, richard approves, james posts)."""
    lines = [
        LineInput(
            ACCOUNT_FOR_CATEGORY[category], "Dr", amount, project_code="BTH", reference=reference
        ),
        LineInput("2160", "Cr", amount),
    ]
    journal = service.create_draft(
        pw.session,
        pw.u("hannah.doyle"),
        JournalInput(
            company_id=pw.mcuk,
            journal_type="accrual",
            gl_date=gl_date,
            description=f"BTH {category} cost",
            lines=lines,
        ),
    )
    service.submit(pw.session, pw.u("hannah.doyle"), journal.id)
    service.approve(pw.session, pw.u("richard.ashworth"), journal.id)
    service.post(pw.session, pw.u("james.holloway"), journal.id)
    return journal


def bill_through_ar(pw: Pw, amount: int, *, on: date, number: str | None = None):
    """One approved standard AR invoice for BTH (emma prepares, james approves)."""
    project = f_inputs()["project"]
    invoice = create_customer_invoice_draft(
        pw.session,
        pw.u("emma.whitfield"),
        {
            "company_id": pw.mcuk,
            "customer_code": project["customer_code"],
            "invoice_date": on,
            "project_code": project["code"],
            "contract_reference": project["contract"],
            "description": "Application for payment",
            "number": number,
            "lines": [
                {
                    "description": "Gross application",
                    "project_code": project["code"],
                    "amount_minor": amount,
                }
            ],
        },
    )
    submit_customer_invoice(pw.session, pw.u("emma.whitfield"), invoice.id)
    approve_customer_invoice(pw.session, pw.u("james.holloway"), invoice.id)
    return invoice


def build_f_ledger_path(pw: Pw) -> dict:
    """No take-on: the actual cost is posted by category as October 2026 journals with project BTH
    and the billing is £7.5m of approved AR invoices (two applications)."""
    contract = register_bth_contract(pw)
    budget = create_budget(pw)
    journals = [
        post_cost_journal(
            pw, category, amount, gl_date=date(2026, 10, 15), reference=f"BTH-{category}"
        )
        for category, amount in costs_by_category().items()
    ]
    billed = f_inputs()["billed_to_date_minor"]
    first = billed // 2
    invoices = [
        bill_through_ar(pw, first, on=date(2026, 10, 9)),
        bill_through_ar(pw, billed - first, on=date(2026, 10, 23)),
    ]
    orders = create_pos(pw)
    forecast = create_forecast(pw)
    pw.session.flush()
    return {
        "contract": contract,
        "budget": budget,
        "journals": journals,
        "invoices": invoices,
        "orders": orders,
        "forecast": forecast,
    }


__all__ = [
    "ACCOUNT_FOR_CATEGORY",
    "COST_CATEGORIES",
    "Pw",
    "actuals",
    "bar_f",
    "bill_through_ar",
    "build_f_ledger_path",
    "build_f_take_on_path",
    "commitments_by_category",
    "costs_by_category",
    "create_budget",
    "create_forecast",
    "create_pos",
    "create_take_on",
    "demo",
    "f_figures",
    "f_inputs",
    "journal_count",
    "make_pw",
    "post_cost_journal",
    "register_bth_contract",
    "reporting_date",
]
