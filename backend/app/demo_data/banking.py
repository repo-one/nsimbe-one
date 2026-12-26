"""Day 4 bank accounts, their matching rules and their statement CSV mappings (seed `day04.1`).

15 synthetic bank accounts (docs/architecture/day-04-plan.md, "Bank accounts and GL accounts"),
each with one `reconciliation_rules` row holding the bar values (tolerance 3 days, fee keywords
FEE,CHARGE, fee account 6500, suspense account 2900) and one standard CSV mapping. The rows are
created through the banking engine (`create_bank_account`, `create_mapping`) so the seed passes
the same validation as the app. Bank names are synthetic, account numbers are masked
`SYN-****NNNN`; nothing here is a real bank detail.

The seed stores no bank statements, bank transactions, reconciliation sessions or journals: the
ledger stays empty (the Day 2 trial balance and scenario H depend on it).
"""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.demo_data import SEED_TIMESTAMP
from app.engines.banking import accounts
from app.models import (
    AuditLog,
    BankAccount,
    Company,
    ReconciliationRule,
    StatementImportMapping,
    User,
)

STANDARD_MAPPING_NAME = "Standard CSV (Transaction ID, Date, Reference, Amount)"
STANDARD_MAPPING = {
    "name": STANDARD_MAPPING_NAME,
    "has_header": True,
    "delimiter": ",",
    "date_format": "YYYY-MM-DD",
    "col_bank_txn_id": "Transaction ID",
    "col_date": "Date",
    "col_reference": "Reference",
    "col_amount": "Amount",
}
# The bar matching rules (scenario-D.md section 1), written out so the seed does not depend on the
# engine's defaults staying the same.
BAR_RULES = {
    "date_tolerance_days": 3,
    "fee_keywords": "FEE,CHARGE",
    "fee_account_code": "6500",
    "suspense_account_code": "2900",
}
SEED_ACTOR = "harriet.lowe"  # only the actor the engine's audit rows name; those rows are dropped

BANK_NAMES = {
    "MCUK": "Synthetic Bank plc (demo)",
    "MIEG": "Synthetische Bank AG (demo)",
    "MPME": "Synthetic Gulf Bank PJSC (demo)",
}

# (company, code, currency, purpose, GL account code, masked number)
BANK_ACCOUNTS = (
    ("MCUK", "BA-UK-GBP-01", "GBP", "operating", "1010", "SYN-****1001"),  # the bar account
    ("MCUK", "BA-UK-GBP-02", "GBP", "payroll", "1011", "SYN-****1002"),
    ("MCUK", "BA-UK-GBP-03", "GBP", "deposit", "1012", "SYN-****1003"),
    ("MCUK", "BA-UK-EUR-01", "EUR", "foreign_currency", "1020", "SYN-****1004"),  # H's EUR account
    ("MCUK", "BA-UK-USD-01", "USD", "foreign_currency", "1040", "SYN-****1005"),
    ("MIEG", "BA-EU-EUR-01", "EUR", "operating", "1020", "SYN-****2001"),
    ("MIEG", "BA-EU-EUR-02", "EUR", "payroll", "1021", "SYN-****2002"),
    ("MIEG", "BA-EU-EUR-03", "EUR", "deposit", "1022", "SYN-****2003"),
    ("MIEG", "BA-EU-GBP-01", "GBP", "foreign_currency", "1010", "SYN-****2004"),
    ("MIEG", "BA-EU-USD-01", "USD", "foreign_currency", "1040", "SYN-****2005"),
    ("MPME", "BA-ME-AED-01", "AED", "operating", "1030", "SYN-****3001"),
    ("MPME", "BA-ME-AED-02", "AED", "payroll", "1031", "SYN-****3002"),
    ("MPME", "BA-ME-USD-01", "USD", "foreign_currency", "1040", "SYN-****3003"),
    ("MPME", "BA-ME-EUR-01", "EUR", "foreign_currency", "1020", "SYN-****3004"),
    ("MPME", "BA-ME-GBP-01", "GBP", "foreign_currency", "1010", "SYN-****3005"),
)

_PURPOSE_LABELS = {
    "operating": "operating account",
    "payroll": "payroll account",
    "deposit": "deposit account",
    "foreign_currency": "foreign currency account",
}


def account_name(company: str, currency: str, purpose: str) -> str:
    return f"{company} {currency} {_PURPOSE_LABELS[purpose]}"


def insert_bank_accounts(session: Session) -> None:
    """Create the 15 bank accounts, rules and standard mappings. Companies, users, the chart and
    currencies must already exist. Writes no audit rows and fixes every timestamp so that two seed
    runs give identical rows."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    actor_id = session.scalar(select(User.id).where(User.username == SEED_ACTOR))
    first_audit_id = (session.scalar(select(func.max(AuditLog.id))) or 0) + 1
    for company, code, currency, purpose, gl_code, masked in BANK_ACCOUNTS:
        bank_account = accounts.create_bank_account(
            session,
            actor_id,
            {
                "company_id": company_ids[company],
                "code": code,
                "name": account_name(company, currency, purpose),
                "bank_name": BANK_NAMES[company],
                "masked_account_number": masked,
                "currency_code": currency,
                "purpose": purpose,
                "gl_account_code": gl_code,
                "rules": BAR_RULES,
            },
        )
        accounts.create_mapping(session, actor_id, bank_account.id, STANDARD_MAPPING)
    session.flush()
    # The engine audits the actions of a user; the seed is a baseline, not user actions.
    session.execute(AuditLog.__table__.delete().where(AuditLog.id >= first_audit_id))
    for model, columns in (
        (BankAccount, ("created_at", "updated_at")),
        (ReconciliationRule, ("updated_at",)),
        (StatementImportMapping, ("created_at", "updated_at")),
    ):
        session.execute(update(model).values({column: SEED_TIMESTAMP for column in columns}))
    session.flush()
    session.expire_all()
