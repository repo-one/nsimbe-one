"""Day 7 expense categories (docs/architecture/day-07-plan.md, AC8): six categories per company,
each mapped to one of the new expense accounts 6200 (travel and subsistence), 6210 (mileage) and
6220 (tools, PPE and site sundries).

The policy limits and the mileage rate are ILLUSTRATIVE demonstration values (`is_illustrative`
is 1), not a real expense policy and not HMRC rates. Amounts are in the company's functional
currency: the GBP figures scaled by 100 % (MCUK, GBP), 110 % (MIEG, EUR) and 450 % (MPME, AED),
rounded to a whole major unit; the mileage rate is per mile in minor units.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChartOfAccount, Company, ExpenseCategory

# (code, name, account, policy limit in GBP major units or None, per)
CATEGORIES = (
    ("TRAVEL", "Travel (rail, air, taxi)", "6200", 250, "item"),
    ("ACCOMMODATION", "Accommodation", "6200", 150, "day"),
    ("SUBSISTENCE", "Subsistence (meals)", "6200", 35, "day"),
    ("PARKING", "Parking and tolls", "6200", 25, "item"),
    ("MILEAGE", "Business mileage", "6210", None, "mile"),
    ("TOOLS", "Tools, PPE and site sundries", "6220", 150, "item"),
)
MILEAGE_RATE_GBP_MINOR = 40  # illustrative, per mile
CURRENCY_PERCENT = {"MCUK": 100, "MIEG": 110, "MPME": 450}


def category_rows(company_code: str) -> list[dict]:
    percent = CURRENCY_PERCENT[company_code]
    return [
        {
            "code": code,
            "name": name,
            "account": account,
            "policy_limit_minor": ((limit_major * percent + 50) // 100) * 100
            if limit_major
            else None,
            "per": per,
            "mileage_rate_minor": MILEAGE_RATE_GBP_MINOR * percent // 100
            if per == "mile"
            else None,
        }
        for code, name, account, limit_major, per in CATEGORIES
    ]


def insert_expense_categories(session: Session) -> None:
    """Companies and the chart of accounts must already exist."""
    company_ids = dict(session.execute(select(Company.code, Company.id)).all())
    accounts = dict(session.execute(select(ChartOfAccount.code, ChartOfAccount.id)).all())
    for company_code in ("MCUK", "MIEG", "MPME"):
        for row in category_rows(company_code):
            session.add(
                ExpenseCategory(
                    company_id=company_ids[company_code],
                    code=row["code"],
                    name=row["name"],
                    account_id=accounts[row["account"]],
                    policy_limit_minor=row["policy_limit_minor"],
                    per=row["per"],
                    mileage_rate_minor=row["mileage_rate_minor"],
                    is_illustrative=True,
                    is_active=True,
                )
            )
    session.flush()
