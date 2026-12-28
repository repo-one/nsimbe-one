"""Cost to complete, project margin, the project finance summary, cost report and portfolio
(Day 6 AC9, AC10, AC13).

The arithmetic is in `margin_math` (pure integers and exact fractions, re-exported here):
EAC = actual + committed + uncommitted; ETC = EAC - actual; forecast overrun = EAC - original
budget; original margin = original contract value - original budget; revised margin = revised
contract value - EAC; margin erosion = original - revised margin (pp from the unrounded
percentages); overrun flag = actual + committed > original budget; onerous provision =
max(0, EAC - revised contract value) (display only, NOT posted); cost-to-cost % complete =
actual / EAC capped at 100 %; earned revenue = HALF_UP(revised contract x actual / EAC), computed
from the exact fraction; contract position = earned - billed. Division by zero gives None with a
reason in `reasons`, never 0.

`project_finance_summary(session, project_id, as_at)` returns `figures` (every scenario-F key with
the bar's names, plus `current_budget_minor` and `actual_plus_committed_over_current_budget_minor`),
`reasons`, the breakdowns, the contract / revenue figures and the statements that must be shown.
Reporting currency = the company's functional currency. Illustrative revenue recognition only
(PART 8.5), onerous provision and WIP are not posted. Reads only.
"""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.projects._common import load_project
from app.engines.projects.actuals import calculate_project_actuals
from app.engines.projects.billing import calculate_contract_value, calculate_project_billing
from app.engines.projects.budgets import calculate_project_budget
from app.engines.projects.categories import BUDGET_CATEGORIES, CATEGORY_LABELS, COST_CATEGORIES
from app.engines.projects.commitments import STATEMENT as COMMITTED_STATEMENT
from app.engines.projects.commitments import calculate_project_commitments
from app.engines.projects.forecasts import forecast_uncommitted
from app.engines.projects.margin_math import (  # noqa: F401  (re-exported)
    earned_revenue,
    half_up,
    margin_figures,
    pct_text,
    percent_complete_exact,
    ratio_pct,
)
from app.models import Company, Project

POC_STATEMENT = (
    "Illustrative only, not a full IFRS 15 implementation. Cost-to-cost percentage of completion: "
    "% complete = actual cost / revised estimated total cost (EAC), capped at 100%. No cost is "
    "excluded from progress (wasted cost and uninstalled materials are not modelled)."
)
NOT_POSTED_STATEMENT = (
    "The onerous-contract provision and the work-in-progress valuation are shown for information "
    "only. No journal is posted for them on Day 6."
)
ACTUAL_VS_COMMITTED_STATEMENT = (
    "Actual cost is posted cost. Committed cost is approved purchase-order value that is not in "
    "the ledger; 'actual + committed' is a labelled sum, never actual cost."
)


def calculate_cost_to_complete(
    session: Session, project_id: int, as_at: date, *, forecast_id: int | None = None
) -> dict:
    """EAC and ETC with their components (actual, committed, uncommitted), by category."""
    project = load_project(session, project_id)
    actuals = calculate_project_actuals(session, project.id, as_at)
    commitments = calculate_project_commitments(session, project.id, as_at)
    forecast = forecast_uncommitted(session, project.id, as_at, forecast_id)
    committed = commitments["total_minor"]
    uncommitted = forecast["total_minor"]
    eac_by_category = {
        category: actuals["by_category"].get(category, 0)
        + commitments["by_category"].get(category, 0)
        + forecast["by_category"].get(category, 0)
        for category in BUDGET_CATEGORIES
    }
    eac = actuals["total_minor"] + committed + uncommitted
    return {
        "project_id": project.id,
        "as_at": as_at,
        "actual_minor": actuals["total_minor"],
        "committed_minor": committed,
        "uncommitted_minor": uncommitted,
        "eac_minor": eac,
        "etc_minor": eac - actuals["total_minor"],
        "eac_by_category": eac_by_category,
        "forecast": forecast,
        "actuals": actuals,
        "commitments": commitments,
    }


def _inputs(session: Session, project: Project, as_at: date, forecast_id: int | None) -> dict:
    ctc = calculate_cost_to_complete(session, project.id, as_at, forecast_id=forecast_id)
    contract = calculate_contract_value(session, project.id, as_at)
    budget = calculate_project_budget(session, project.id, as_at)
    billing = calculate_project_billing(session, project.id, as_at)
    return {
        "ctc": ctc,
        "contract": contract,
        "budget": budget,
        "billing": billing,
        "args": {
            "contract_original": contract["original_minor"],
            "contract_revised": contract["revised_minor"],
            "original_budget": budget["original_minor"],
            "actual": ctc["actual_minor"],
            "committed": ctc["committed_minor"],
            "uncommitted": ctc["uncommitted_minor"],
            "billed": billing["billed_minor"],
            "current_budget": budget["current_minor"],
        },
    }


def calculate_project_margin(
    session: Session, project_id: int, as_at: date, *, forecast_id: int | None = None
) -> dict:
    """Every scenario-F figure (bar key names) with `reasons` for any null."""
    project = load_project(session, project_id)
    return margin_figures(**_inputs(session, project, as_at, forecast_id)["args"])


def project_finance_summary(
    session: Session, project_id: int, as_at: date, *, forecast_id: int | None = None
) -> dict:
    project = load_project(session, project_id)
    company = session.get(Company, project.company_id)
    data = _inputs(session, project, as_at, forecast_id)
    figures = margin_figures(**data["args"])
    reasons = figures.pop("reasons")
    ctc, contract, budget, billing = data["ctc"], data["contract"], data["budget"], data["billing"]
    flags = list(ctc["commitments"]["flags"])
    if not budget["has_approved_budget"]:
        flags.append("No approved original budget: original budget is 0.")
    if not contract["contracts"]:
        flags.append("No active contract signed on or before the as-at date: contract value is 0.")
    if ctc["forecast"]["note"]:
        flags.append(ctc["forecast"]["note"])
    return {
        "project_id": project.id,
        "project_code": project.code,
        "project_name": project.name,
        "company_id": project.company_id,
        "as_at": as_at,
        "currency_code": company.functional_currency_code,
        "figures": figures,
        "reasons": reasons,
        "contract_value_revised_minor": contract["revised_minor"],
        "variation_revenue_change_minor": contract["variation_revenue_change_minor"],
        "contracts": contract["contracts"],
        "current_budget_minor": budget["current_minor"],
        "variation_cost_change_minor": budget["variation_cost_change_minor"],
        "actual_cost_breakdown": {c: ctc["actuals"]["by_category"][c] for c in COST_CATEGORIES},
        "open_commitments_breakdown": ctc["commitments"]["by_category"],
        "uncommitted_breakdown": ctc["forecast"]["by_category"],
        "eac_by_category": ctc["eac_by_category"],
        "actual_take_on_minor": ctc["actuals"]["take_on_minor"],
        "actual_ledger_minor": ctc["actuals"]["ledger_minor"],
        "billed_take_on_minor": billing["take_on_billed_minor"],
        "billed_invoiced_minor": billing["invoiced_minor"],
        "ledger_revenue_minor": billing["ledger_revenue_minor"],
        "contract_position": (
            None
            if figures["contract_asset_under_billed_minor"] is None
            else (
                "contract_asset"
                if figures["contract_asset_under_billed_minor"] > 0
                else "contract_liability"
                if figures["contract_asset_under_billed_minor"] < 0
                else "balanced"
            )
        ),
        "forecast_id": ctc["forecast"]["forecast_id"],
        "forecast_date": ctc["forecast"]["forecast_date"],
        "commitments_excluded_count": ctc["commitments"]["excluded_count"],
        "flags": flags,
        "statements": {
            "revenue_method": POC_STATEMENT,
            "not_posted": NOT_POSTED_STATEMENT,
            "actual_vs_committed": ACTUAL_VS_COMMITTED_STATEMENT,
            "committed": COMMITTED_STATEMENT,
        },
    }


def cost_report(session: Session, project_id: int, as_at: date) -> dict:
    """Per category: original and current budget, actual, committed, uncommitted, EAC, variance
    (EAC - current budget; positive = over budget). Approved variations change the current budget
    in total only, so the category rows carry the original budget and a `variations` row carries
    the cost change; the total row's current budget includes it."""
    project = load_project(session, project_id)
    ctc = calculate_cost_to_complete(session, project.id, as_at)
    budget = calculate_project_budget(session, project.id, as_at)
    rows = []
    for category in BUDGET_CATEGORIES:
        original = budget["original_by_category"][category]
        actual = ctc["actuals"]["by_category"].get(category, 0)
        committed = ctc["commitments"]["by_category"].get(category, 0)
        uncommitted = ctc["forecast"]["by_category"].get(category, 0)
        eac = actual + committed + uncommitted
        rows.append(
            {
                "category": category,
                "label": CATEGORY_LABELS[category],
                "original_budget_minor": original,
                "current_budget_minor": original,
                "actual_minor": actual,
                "committed_minor": committed,
                "uncommitted_minor": uncommitted,
                "eac_minor": eac,
                "variance_minor": eac - original,
            }
        )
    variations = budget["variation_cost_change_minor"]
    totals = {
        "original_budget_minor": budget["original_minor"],
        "current_budget_minor": budget["current_minor"],
        "actual_minor": ctc["actual_minor"],
        "committed_minor": ctc["committed_minor"],
        "uncommitted_minor": ctc["uncommitted_minor"],
        "eac_minor": ctc["eac_minor"],
        "variance_minor": ctc["eac_minor"] - budget["current_minor"],
    }
    return {
        "project_id": project.id,
        "as_at": as_at,
        "rows": rows,
        "variations_row": {
            "label": "Approved variations (cost change, not split by category)",
            "current_budget_minor": variations,
        },
        "totals": totals,
        "statement": ACTUAL_VS_COMMITTED_STATEMENT,
    }


def portfolio(session: Session, company_id: int, as_at: date) -> dict:
    """One row per project of the company: status, contract value, budgets, actual, committed,
    EAC, revised margin and %, overrun flag."""
    company = session.get(Company, company_id)
    rows = []
    for project in session.scalars(
        select(Project).where(Project.company_id == company_id).order_by(Project.code)
    ):
        data = _inputs(session, project, as_at, None)
        figures = margin_figures(**data["args"])
        rows.append(
            {
                "project_id": project.id,
                "project_code": project.code,
                "project_name": project.name,
                "status": project.status,
                "contract_value_minor": data["contract"]["revised_minor"],
                "original_budget_minor": figures["original_budget_minor"],
                "current_budget_minor": data["budget"]["current_minor"],
                "actual_cost_to_date_minor": figures["actual_cost_to_date_minor"],
                "open_commitments_minor": figures["open_commitments_minor"],
                "revised_estimated_total_cost_eac_minor": figures[
                    "revised_estimated_total_cost_eac_minor"
                ],
                "revised_forecast_margin_minor": figures["revised_forecast_margin_minor"],
                "revised_margin_pct": figures["revised_margin_pct"],
                "overrun_flag": figures["overrun_flag"],
            }
        )
    return {
        "company_id": company_id,
        "as_at": as_at,
        "currency_code": company.functional_currency_code if company else None,
        "items": rows,
        "total": len(rows),
    }
