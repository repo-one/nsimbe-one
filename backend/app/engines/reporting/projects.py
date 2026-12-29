"""Project profitability report (Day 8 AC4, bar item F1): `generate_project_profitability`.

One row per project of the company, as at a date. The arithmetic is Day 6's and ONLY Day 6's:
each row carries `engines.projects.margin.portfolio`'s row for the project and
`project_finance_summary`'s figures and breakdowns unchanged (the 24 scenario-F keys, the actual
cost breakdown and the open commitments breakdown); this module adds no calculation of those
figures. What it adds is presentation and checking:

  * `tie_out`: an independent read of the ledger for the project (not Day 6's code path):
    posted actual cost = sum of ledger entries (debit less credit) on cost-of-sales and expense
    accounts carrying the project, GL date <= as_at; posted revenue = sum of 4000 entries (credit
    less debit) carrying the project. Each is compared with Day 6's ledger figure and `agrees`
    says whether they match (a difference is shown, never hidden).
  * `take_on`: the Day 6 take-on amounts (cost and billing brought forward) shown separately,
    labelled "pre-ledger take-on — not posted to this ledger". Actual cost to date = ledger +
    take-on; the row says so.
  * WIP: earned revenue, contract asset or liability and the onerous provision are labelled
    illustrative and not posted (Day 6 statements are passed through).
  * `link`: `/projects/<id>`.

Nothing is stored and nothing is posted; reads only. Money is integer minor units in the company's
functional currency.
"""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.projects import margin
from app.engines.projects.actuals import COST_ACCOUNT_TYPES
from app.engines.treasury._common import as_date
from app.models import ChartOfAccount, Company, LedgerEntry

TAKE_ON_LABEL = "pre-ledger take-on — not posted to this ledger"
WIP_LABEL = "Illustrative work-in-progress — not posted to the ledger"
REVENUE_ACCOUNT_CODE = "4000"
REPORT_NOTES = (
    "Figures are Day 6's project finance engine; this report adds no calculation to them.",
    "Actual cost is posted cost (ledger) plus any take-on brought forward; committed cost is "
    "approved purchase-order value that is not in the ledger and is never added to actual cost.",
    "Earned revenue, contract asset and the onerous-contract provision are illustrative (cost-to-"
    "cost, not a full IFRS 15 implementation) and are not posted.",
)


def _ledger_cost(session: Session, company_id: int, project_id: int, as_at: date) -> int:
    debit, credit = session.execute(
        select(
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        )
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.project_id == project_id,
            LedgerEntry.gl_date <= as_at,
            ChartOfAccount.account_type.in_(COST_ACCOUNT_TYPES),
        )
    ).one()
    return debit - credit


def _ledger_revenue(session: Session, company_id: int, project_id: int, as_at: date) -> int:
    debit, credit = session.execute(
        select(
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
            func.coalesce(func.sum(LedgerEntry.credit_minor), 0),
        )
        .join(ChartOfAccount, ChartOfAccount.id == LedgerEntry.account_id)
        .where(
            LedgerEntry.company_id == company_id,
            LedgerEntry.project_id == project_id,
            LedgerEntry.gl_date <= as_at,
            ChartOfAccount.code == REVENUE_ACCOUNT_CODE,
        )
    ).one()
    return credit - debit


def generate_project_profitability(session: Session, company_id: int, as_at: date | str) -> dict:
    """One row per project of the company (code order) with Day 6's figures, the ledger tie-out
    and the separately shown take-on amounts. Raises 404 `not_found` for an unknown company."""
    as_at = as_date(as_at, "as_at")
    company = session.get(Company, company_id) if isinstance(company_id, int) else None
    if company is None:
        raise DocumentError("not_found", "Company not found.", 404)
    day6 = margin.portfolio(session, company.id, as_at)
    rows = []
    for item in day6["items"]:
        summary = margin.project_finance_summary(session, item["project_id"], as_at)
        ledger_cost = _ledger_cost(session, company.id, item["project_id"], as_at)
        ledger_revenue = _ledger_revenue(session, company.id, item["project_id"], as_at)
        cost_diff = ledger_cost - summary["actual_ledger_minor"]
        revenue_diff = ledger_revenue - summary["ledger_revenue_minor"]
        rows.append(
            {
                **item,
                "link": f"/projects/{item['project_id']}",
                "figures": summary["figures"],
                "reasons": summary["reasons"],
                "contract_value_revised_minor": summary["contract_value_revised_minor"],
                "actual_cost_breakdown": summary["actual_cost_breakdown"],
                "open_commitments_breakdown": summary["open_commitments_breakdown"],
                "uncommitted_breakdown": summary["uncommitted_breakdown"],
                "contract_position": summary["contract_position"],
                "flags": summary["flags"],
                "take_on": {
                    "label": TAKE_ON_LABEL,
                    "actual_cost_minor": summary["actual_take_on_minor"],
                    "billed_minor": summary["billed_take_on_minor"],
                },
                "tie_out": {
                    "posted_actual_cost_minor": ledger_cost,
                    "day6_ledger_cost_minor": summary["actual_ledger_minor"],
                    "cost_difference_minor": cost_diff,
                    "posted_revenue_minor": ledger_revenue,
                    "day6_ledger_revenue_minor": summary["ledger_revenue_minor"],
                    "revenue_difference_minor": revenue_diff,
                    "actual_cost_equals_ledger_plus_take_on": (
                        summary["figures"]["actual_cost_to_date_minor"]
                        == ledger_cost + summary["actual_take_on_minor"]
                    ),
                    "agrees": cost_diff == 0 and revenue_diff == 0,
                },
                "wip": {
                    "label": WIP_LABEL,
                    "illustrative": True,
                    "posted": False,
                    "revenue_method": summary["statements"]["revenue_method"],
                    "not_posted": summary["statements"]["not_posted"],
                },
            }
        )
    return {
        "company_id": company.id,
        "company_code": company.code,
        "currency_code": company.functional_currency_code,
        "as_at": as_at,
        "items": rows,
        "total": len(rows),
        "tie_out_agrees": all(r["tie_out"]["agrees"] for r in rows),
        "labels": {"take_on": TAKE_ON_LABEL, "wip": WIP_LABEL},
        "notes": list(REPORT_NOTES),
    }
