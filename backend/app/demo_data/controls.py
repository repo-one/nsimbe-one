"""The Day 9 control register (plan D3): close controls CC1..CC9 and a few manual key controls for
each company, with an idempotent `seed_control_register(session)`.

MCUK's close controls carry the `name` and `pass_condition` text of scenario H section 1.3
(`inputs.close_controls`) exactly; the application never reads the bar folder at run time, so the
strings live here and the tests assert that they equal the YAML. The nine control types are bound
to a company's own bank accounts: CC2 to its operating account in functional currency, CC3 to its
foreign-currency account (MCUK: BA-UK-EUR-01); an entity with no foreign-currency bank account
gets CC3 bound to nothing and the evaluator passes with "no foreign-currency bank account".

The manual key controls (category `key`, type `manual`, no evaluator) are tested and signed off
by people; they never gate a close. Their wording is synthetic and labelled so.
"""

import json
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.models import BankAccount, ChartOfAccount, Company, ControlRegister

SYNTHETIC = "Synthetic demonstration control: "


@dataclass(frozen=True)
class CloseControlSpec:
    code: str
    name: str
    pass_condition: str
    evaluator: str
    owner_role: str
    due_working_day: int
    risk: str


# The nine close controls. `name` and `pass_condition` of MCUK are scenario-H.yaml
# inputs.close_controls `control` / `pass_condition` verbatim.
CLOSE_CONTROLS = (
    CloseControlSpec(
        "CC1",
        "Every posted journal balances",
        "Dr = Cr per journal",
        "journals_balance",
        "FC",
        3,
        "An unbalanced journal would misstate the ledger.",
    ),
    CloseControlSpec(
        "CC2",
        "GBP bank reconciliation 1010",
        "unreconciled difference = 0, signed off",
        "bank_reconciliation_signed_off",
        "FC",
        3,
        "The operating bank account is not agreed to the bank statement.",
    ),
    CloseControlSpec(
        "CC3",
        "EUR bank reconciliation 1020",
        "ledger EUR balance = statement EUR balance",
        "bank_statement_agrees",
        "FC",
        3,
        "The foreign-currency bank account is not agreed to the bank statement.",
    ),
    CloseControlSpec(
        "CC4",
        "AP sub-ledger = 2100 control",
        "difference = 0",
        "ap_subledger_agrees",
        "FC",
        4,
        "The supplier ledger and the trade creditors control account disagree.",
    ),
    CloseControlSpec(
        "CC5",
        "AR sub-ledger = 1100 control",
        "difference = 0",
        "ar_subledger_agrees",
        "FC",
        4,
        "The customer ledger and the trade debtors control account disagree.",
    ),
    CloseControlSpec(
        "CC6",
        "FX revaluation posted",
        "October revaluation journal status = Posted",
        "fx_revaluation_posted",
        "TREASURY_ANALYST",
        5,
        "Foreign-currency balances are carried at stale rates.",
    ),
    CloseControlSpec(
        "CC7",
        "Payroll journal posted",
        "G-J1 posted",
        "payroll_journal_posted",
        "HR_PAYROLL",
        3,
        "Payroll cost and liabilities are missing from the ledger.",
    ),
    CloseControlSpec(
        "CC8",
        "Suspense cleared",
        "2900 balance = 0",
        "suspense_cleared",
        "FC",
        5,
        "Unidentified bank items remain in suspense.",
    ),
    CloseControlSpec(
        "CC9",
        "Trial balance balances",
        "total Dr = total Cr",
        "trial_balance_balances",
        "FC",
        6,
        "The ledger does not balance.",
    ),
)

# Manual key controls (never gate a close): code, name, pass condition, frequency, owner role,
# due working day, risk. Wording is synthetic and says so in the description.
KEY_CONTROLS = (
    (
        "KC1",
        "Quarterly user access review",
        "Access report reviewed and exceptions resolved",
        "quarterly",
        "FC",
        10,
        "Leavers or movers keep access they should not have.",
    ),
    (
        "KC2",
        "Supplier bank-detail change verification",
        "Every bank-detail change verified with the supplier by a second person",
        "monthly",
        "FC",
        5,
        "A fraudulent change redirects supplier payments.",
    ),
    (
        "KC3",
        "Manual journal review",
        "Sample of manual journals reviewed against support",
        "monthly",
        "FC",
        6,
        "Unsupported manual journals reach the ledger.",
    ),
    (
        "KC4",
        "Balance-sheet reconciliation review",
        "Every balance-sheet account reconciled and reviewed",
        "monthly",
        "FD",
        8,
        "Balance-sheet accounts hold unexplained balances.",
    ),
    (
        "KC5",
        "Backup restore test",
        "A backup restored into a temporary database and verified",
        "quarterly",
        "FC",
        10,
        "A backup that cannot be restored is no protection.",
    ),
)

# Preferred bank accounts per company (CC2 operating account, CC3 foreign-currency account).
# Used when the account exists; otherwise the first matching account of the company is taken.
PREFERRED_BANK_ACCOUNTS = {
    "MCUK": ("BA-UK-GBP-01", "BA-UK-EUR-01"),
    "MIEG": ("BA-EU-EUR-01", "BA-EU-GBP-01"),
    "MPME": ("BA-ME-AED-01", "BA-ME-EUR-01"),
}


def _bank_bindings(session: Session, company: Company) -> tuple[BankAccount | None, ...]:
    """(operating account, foreign-currency account) of a company, or None where it has none."""
    accounts = list(
        session.scalars(
            select(BankAccount)
            .where(BankAccount.company_id == company.id, BankAccount.is_active.is_(True))
            .order_by(BankAccount.code)
        )
    )
    by_code = {account.code: account for account in accounts}
    preferred_operating, preferred_foreign = PREFERRED_BANK_ACCOUNTS.get(company.code, (None, None))
    operating = by_code.get(preferred_operating) or next(
        (
            a
            for a in accounts
            if a.purpose == "operating" and a.currency_code == company.functional_currency_code
        ),
        None,
    )
    foreign = by_code.get(preferred_foreign) or next(
        (
            a
            for a in accounts
            if a.purpose == "foreign_currency"
            and a.currency_code != company.functional_currency_code
        ),
        None,
    )
    return operating, foreign


def _gl_code(session: Session, account: BankAccount) -> str:
    return session.get(ChartOfAccount, account.gl_account_id).code


def close_control_rows(session: Session, company: Company) -> list[dict]:
    """The nine close control rows of a company (column values, ready for ControlRegister)."""
    operating, foreign = _bank_bindings(session, company)
    rows = []
    for order, spec in enumerate(CLOSE_CONTROLS, start=1):
        name, condition = spec.name, spec.pass_condition
        parameters: dict = {}
        description = f"Close control {spec.code} of {company.code}."
        if spec.code == "CC2":
            if operating is not None:
                parameters = {"bank_account": operating.code}
                if company.code != "MCUK":
                    cur, gl = operating.currency_code, _gl_code(session, operating)
                    name = f"{cur} bank reconciliation {gl}"
        elif spec.code == "CC3":
            if foreign is not None:
                parameters = {"bank_account": foreign.code}
                if company.code != "MCUK":
                    cur, gl = foreign.currency_code, _gl_code(session, foreign)
                    name = f"{cur} bank reconciliation {gl}"
                    condition = f"ledger {cur} balance = statement {cur} balance"
            else:
                description += " The entity holds no foreign-currency bank account: it passes."
        elif spec.code == "CC4":
            parameters = {"account": "2100"}
        elif spec.code == "CC5":
            parameters = {"account": "1100"}
        elif spec.code == "CC8":
            parameters = {"account": "2900"}
        rows.append(
            {
                "company_id": company.id,
                "code": spec.code,
                "name": name,
                "pass_condition": condition,
                "description": description,
                "control_type": "automated",
                "category": "close",
                "evaluator": spec.evaluator,
                "parameters": json.dumps(parameters, sort_keys=True),
                "owner_role_code": spec.owner_role,
                "due_working_day": spec.due_working_day,
                "frequency": "monthly",
                "risk": spec.risk,
                "sort_order": order,
                "is_active": True,
                "created_at": SEED_TIMESTAMP,
            }
        )
    return rows


def key_control_rows(company: Company) -> list[dict]:
    rows = []
    for order, (code, name, condition, frequency, owner, due, risk) in enumerate(
        KEY_CONTROLS, start=101
    ):
        rows.append(
            {
                "company_id": company.id,
                "code": code,
                "name": name,
                "pass_condition": condition,
                "description": f"{SYNTHETIC}{name.lower()} for {company.code}. Tested and signed "
                "off by people; it never gates a period close.",
                "control_type": "manual",
                "category": "key",
                "evaluator": None,
                "parameters": "{}",
                "owner_role_code": owner,
                "due_working_day": due,
                "frequency": frequency,
                "risk": risk,
                "sort_order": order,
                "is_active": True,
                "created_at": SEED_TIMESTAMP,
            }
        )
    return rows


def seed_control_register(session: Session) -> int:
    """Insert (or bring up to date) the register of every company. Idempotent: a second call
    changes nothing. Companies and bank accounts must already exist. Returns the number of rows
    inserted or changed."""
    changed = 0
    for company in session.scalars(select(Company).order_by(Company.id)):
        for values in [*close_control_rows(session, company), *key_control_rows(company)]:
            existing = session.scalars(
                select(ControlRegister).where(
                    ControlRegister.company_id == company.id,
                    ControlRegister.code == values["code"],
                )
            ).first()
            if existing is None:
                session.add(ControlRegister(**values))
                changed += 1
                continue
            differing = {k: v for k, v in values.items() if getattr(existing, k) != v}
            if differing:
                for key, value in differing.items():
                    setattr(existing, key, value)
                changed += 1
    session.flush()
    return changed
