"""FP&A (Day 8): budgets, budget versus actual, forecast versions and what-if scenarios.

The engines (`engines.fpa`) enforce the workflows (draft -> submitted -> approved / rejected;
approver != preparer, 403 `segregation_of_duties`; approved records immutable), compute every
actual figure live from `ledger_entries` and write the audit rows. This module judges
permissions per company (404 inaccessible, 403 `forbidden`), runs the engine under the
transaction contract (`services.documents.run` commits on success), computes `allowed_actions`
for the caller (what the
server would accept now) and shapes the response. Nothing here posts a journal.

Permissions: `budgets.read` / `forecasts.read` (also scenarios) to read, `budgets.manage` /
`forecasts.manage` to create, edit, import, copy and submit, `budgets.approve` / `forecasts.approve`
to approve or reject.
"""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.engines.fpa import budgets as budgets_engine
from app.engines.fpa import forecasts as forecasts_engine
from app.engines.fpa import scenarios as scenarios_engine
from app.engines.fpa import variance
from app.engines.fpa._common import fiscal_periods, period_key, require_status
from app.models import Budget, Company, ForecastScenario, ForecastVersion
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas import fpa as schemas
from app.services.documents import Users, load_row, require_any, run
from app.services.errors import ApiError
from app.services.reports import SYNTHETIC_BUDGET

SCENARIO_NOTE = scenarios_engine.SCENARIO_LABEL


def _held(access: AccessContext, company_id: int) -> frozenset[str]:
    return access.permissions_for(company_id)


def _company_code(db: Session, company_id: int) -> str:
    return db.get(Company, company_id).code


def _refs(users: Users, row: Any) -> dict:
    return {
        "prepared_by": users.ref(row.prepared_by_user_id),
        "prepared_at": row.prepared_at,
        "submitted_by": users.ref(row.submitted_by_user_id),
        "submitted_at": row.submitted_at,
        "approved_by": users.ref(row.approved_by_user_id),
        "approved_at": row.approved_at,
        "rejected_by": users.ref(row.rejected_by_user_id),
        "rejected_at": row.rejected_at,
        "reject_reason": row.reject_reason,
    }


# --- budgets ---------------------------------------------------------------------------------


def budget_actions(db: Session, access: AccessContext, budget: Budget) -> list[str]:
    permissions = _held(access, budget.company_id)
    actions: list[str] = []
    if budget.status == "draft" and codes.BUDGETS_MANAGE in permissions:
        actions += ["edit_lines", "import", "submit"]
    if (
        budget.status == "submitted"
        and codes.BUDGETS_APPROVE in permissions
        and budget.prepared_by_user_id != access.user.id
    ):
        other = budgets_engine.approved_budget(db, budget.company_id, budget.fiscal_year)
        if other is None or other.id == budget.id:
            actions.append("approve")
        actions.append("reject")
    return actions


def _budget_header(db: Session, access: AccessContext, users: Users, budget: Budget) -> dict:
    return {
        "id": budget.id,
        "company_id": budget.company_id,
        "company_code": _company_code(db, budget.company_id),
        "fiscal_year": budget.fiscal_year,
        "code": budget.code,
        "name": budget.name,
        "status": budget.status,
        **_refs(users, budget),
        "labels": [SYNTHETIC_BUDGET],
        "allowed_actions": budget_actions(db, access, budget),
    }


def budget_detail(db: Session, access: AccessContext, budget_id: int) -> dict:
    budget = load_row(db, access, Budget, budget_id, codes.BUDGETS_READ)
    detail = run(db, lambda: budgets_engine.budget_detail(db, budget_id))
    periods = fiscal_periods(db, budget.company_id, budget.fiscal_year)
    return {
        **_budget_header(db, access, Users(db), budget),
        "currency_code": db.get(Company, budget.company_id).functional_currency_code,
        "months": [period_key(p) for p in periods],
        "lines": detail["lines"],
        "totals_by_account": detail["totals_by_account"],
        "note": detail["note"],
    }


def list_budgets(
    db: Session, access: AccessContext, company_id: int, fiscal_year: int | None
) -> dict:
    require_any(access, company_id, codes.BUDGETS_READ)
    result = run(db, lambda: budgets_engine.list_budgets(db, company_id, fiscal_year))
    users = Users(db)
    items = [_budget_header(db, access, users, db.get(Budget, i["id"])) for i in result["items"]]
    return {"items": items, "total": result["total"]}


def create_budget(db: Session, access: AccessContext, body: schemas.BudgetCreate) -> dict:
    require_any(access, body.company_id, codes.BUDGETS_MANAGE)
    budget = run(
        db,
        lambda: budgets_engine.create_budget(
            db, access.user.id, body.company_id, body.fiscal_year, body.name, code=body.code
        ),
    )
    return budget_detail(db, access, budget.id)


def set_budget_lines(
    db: Session, access: AccessContext, budget_id: int, body: schemas.LinesBody
) -> dict:
    load_row(db, access, Budget, budget_id, codes.BUDGETS_MANAGE)
    run(
        db,
        lambda: budgets_engine.set_budget_lines(
            db,
            access.user.id,
            budget_id,
            [line.model_dump() for line in body.lines],
            replace=body.replace,
        ),
    )
    return budget_detail(db, access, budget_id)


def import_budget(
    db: Session, access: AccessContext, budget_id: int, body: schemas.BudgetImport
) -> dict:
    budget = load_row(db, access, Budget, budget_id, codes.BUDGETS_MANAGE)
    if body.validate_only:

        def check() -> dict:
            require_status(budget, "draft", "budget")
            return budgets_engine.validate_budget_csv(
                db, budget.company_id, budget.fiscal_year, body.csv_text
            )

        result = run(db, check)
        return {
            "budget_id": budget.id,
            "valid": not result["errors"],
            "imported": 0,
            "row_count": result["row_count"],
            "errors": result["errors"],
            "budget": None,
        }
    result = run(
        db, lambda: budgets_engine.import_budget_csv(db, access.user.id, budget_id, body.csv_text)
    )
    return {
        "budget_id": budget_id,
        "valid": True,
        "imported": result["imported"],
        "row_count": result["imported"],
        "errors": [],
        "budget": budget_detail(db, access, budget_id),
    }


def budget_step(
    db: Session, access: AccessContext, budget_id: int, step: str, reason: str | None = None
) -> dict:
    needs = codes.BUDGETS_MANAGE if step == "submit" else codes.BUDGETS_APPROVE
    load_row(db, access, Budget, budget_id, needs)
    user = access.user.id
    if step == "submit":
        run(db, lambda: budgets_engine.submit_budget(db, user, budget_id))
    elif step == "approve":
        run(db, lambda: budgets_engine.approve_budget(db, user, budget_id))
    else:
        run(db, lambda: budgets_engine.reject_budget(db, user, budget_id, reason or ""))
    return budget_detail(db, access, budget_id)


def budget_variance(
    db: Session,
    access: AccessContext,
    company_id: int,
    budget_id: int,
    date_from: date | None,
    date_to: date | None,
    include_zero: bool,
) -> dict:
    require_any(access, company_id, codes.BUDGETS_READ)
    if date_from is None or date_to is None:
        raise ApiError(422, "validation_error", "date_from and date_to are required.")
    result = run(
        db,
        lambda: variance.generate_budget_variance(
            db, company_id, budget_id, date_from, date_to, include_zero=include_zero
        ),
    )
    actions = ["drill"]
    if codes.REPORTS_EXPORT in _held(access, company_id):
        actions.append("export")
    return {
        **result,
        "company_code": _company_code(db, company_id),
        "labels": [SYNTHETIC_BUDGET],
        "allowed_actions": actions,
    }


# --- forecasts -------------------------------------------------------------------------------


def forecast_actions(access: AccessContext, version: ForecastVersion) -> list[str]:
    permissions = _held(access, version.company_id)
    actions: list[str] = []
    manage = codes.FORECASTS_MANAGE in permissions
    if version.status == "draft" and manage:
        actions += ["edit_lines", "submit"]
    if (
        version.status == "submitted"
        and codes.FORECASTS_APPROVE in permissions
        and version.prepared_by_user_id != access.user.id
    ):
        actions += ["approve", "reject"]
    if manage:
        actions.append("copy")
    if codes.REPORTS_EXPORT in permissions:
        actions.append("export")
    return actions


def _forecast_header(
    db: Session, access: AccessContext, users: Users, version: ForecastVersion, through: str
) -> dict:
    budget = db.get(Budget, version.base_budget_id)
    return {
        "id": version.id,
        "company_id": version.company_id,
        "company_code": _company_code(db, version.company_id),
        "fiscal_year": version.fiscal_year,
        "code": version.code,
        "name": version.name,
        "status": version.status,
        "base_budget_id": version.base_budget_id,
        "base_budget_code": budget.code,
        "copied_from_id": version.copied_from_id,
        "actuals_through": through,
        **_refs(users, version),
        "labels": [SYNTHETIC_BUDGET, forecasts_engine.OUTTURN_NOTE],
        "allowed_actions": forecast_actions(access, version),
    }


def forecast_detail(db: Session, access: AccessContext, version_id: int) -> dict:
    version = load_row(db, access, ForecastVersion, version_id, codes.FORECASTS_READ)
    outturn = run(db, lambda: forecasts_engine.forecast_outturn(db, version_id))
    through = outturn["version"]["actuals_through"]
    return {
        **_forecast_header(db, access, Users(db), version, through),
        "currency_code": outturn["currency_code"],
        "months": outturn["months"],
        "editable_months": [m["period"] for m in outturn["months"] if m["source"] == "forecast"],
        "accounts": outturn["accounts"],
        "profit": outturn["profit"],
        "assumptions": outturn["assumptions"],
        "sign_convention": outturn["sign_convention"],
        "notes": outturn["notes"],
    }


def list_forecasts(
    db: Session, access: AccessContext, company_id: int, fiscal_year: int | None
) -> dict:
    require_any(access, company_id, codes.FORECASTS_READ)
    result = run(db, lambda: forecasts_engine.list_forecast_versions(db, company_id, fiscal_year))
    users = Users(db)
    items = [
        _forecast_header(db, access, users, db.get(ForecastVersion, i["id"]), i["actuals_through"])
        for i in result["items"]
    ]
    return {"items": items, "total": result["total"]}


def create_forecast(db: Session, access: AccessContext, body: schemas.ForecastCreate) -> dict:
    require_any(access, body.company_id, codes.FORECASTS_MANAGE)
    version = run(
        db,
        lambda: forecasts_engine.create_forecast_version(
            db,
            access.user.id,
            body.company_id,
            body.name,
            body.base_budget_id,
            body.actuals_through,
            code=body.code,
        ),
    )
    return forecast_detail(db, access, version.id)


def set_forecast_lines(
    db: Session, access: AccessContext, version_id: int, body: schemas.LinesBody
) -> dict:
    load_row(db, access, ForecastVersion, version_id, codes.FORECASTS_MANAGE)
    run(
        db,
        lambda: forecasts_engine.set_forecast_lines(
            db,
            access.user.id,
            version_id,
            [line.model_dump() for line in body.lines],
            replace=body.replace,
        ),
    )
    return forecast_detail(db, access, version_id)


def copy_forecast(
    db: Session, access: AccessContext, version_id: int, body: schemas.ForecastCopy
) -> dict:
    load_row(db, access, ForecastVersion, version_id, codes.FORECASTS_MANAGE)
    copy = run(
        db,
        lambda: forecasts_engine.copy_forecast_version(
            db,
            access.user.id,
            version_id,
            body.name,
            actuals_through=body.actuals_through,
            code=body.code,
        ),
    )
    return forecast_detail(db, access, copy.id)


def forecast_step(
    db: Session, access: AccessContext, version_id: int, step: str, reason: str | None = None
) -> dict:
    needs = codes.FORECASTS_MANAGE if step == "submit" else codes.FORECASTS_APPROVE
    load_row(db, access, ForecastVersion, version_id, needs)
    user = access.user.id
    if step == "submit":
        run(db, lambda: forecasts_engine.submit_forecast(db, user, version_id))
    elif step == "approve":
        run(db, lambda: forecasts_engine.approve_forecast(db, user, version_id))
    else:
        run(db, lambda: forecasts_engine.reject_forecast(db, user, version_id, reason or ""))
    return forecast_detail(db, access, version_id)


# --- scenarios -------------------------------------------------------------------------------


def _scenario_header(
    db: Session, access: AccessContext, users: Users, row: ForecastScenario
) -> dict:
    manage = codes.FORECASTS_MANAGE in _held(access, row.company_id)
    return {
        "id": row.id,
        "company_id": row.company_id,
        "company_code": _company_code(db, row.company_id),
        "code": row.code,
        "name": row.name,
        "base_version_id": row.base_version_id,
        "base_version_code": db.get(ForecastVersion, row.base_version_id).code,
        "created_by": users.ref(row.created_by_user_id),
        "created_at": row.created_at,
        "label": SCENARIO_NOTE,
        "allowed_actions": ["edit_assumptions", "create_version"] if manage else [],
    }


def scenario_detail(db: Session, access: AccessContext, scenario_id: int) -> dict:
    row = load_row(db, access, ForecastScenario, scenario_id, codes.FORECASTS_READ)
    result = run(db, lambda: scenarios_engine.scenario_result(db, scenario_id))
    return {
        **_scenario_header(db, access, Users(db), row),
        "currency_code": result["currency_code"],
        "base_version": result["base_version"],
        "assumptions": result["assumptions"],
        "months": result["months"],
        "accounts": result["accounts"],
        "by_driver": result["by_driver"],
        "profit": result["profit"],
        "notes": result["notes"],
        "labels": [SCENARIO_NOTE, SYNTHETIC_BUDGET],
    }


def list_scenarios(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.FORECASTS_READ)
    result = run(db, lambda: scenarios_engine.list_scenarios(db, company_id))
    users = Users(db)
    items = [
        _scenario_header(db, access, users, db.get(ForecastScenario, i["id"]))
        for i in result["items"]
    ]
    return {"items": items, "total": result["total"]}


def create_scenario(db: Session, access: AccessContext, body: schemas.ScenarioCreate) -> dict:
    require_any(access, body.company_id, codes.FORECASTS_MANAGE)
    row = run(
        db,
        lambda: scenarios_engine.create_scenario(
            db, access.user.id, body.company_id, body.base_version_id, body.name, code=body.code
        ),
    )
    return scenario_detail(db, access, row.id)


def set_assumptions(
    db: Session, access: AccessContext, scenario_id: int, body: schemas.AssumptionsBody
) -> dict:
    load_row(db, access, ForecastScenario, scenario_id, codes.FORECASTS_MANAGE)
    run(
        db,
        lambda: scenarios_engine.set_scenario_assumptions(
            db, access.user.id, scenario_id, [a.model_dump() for a in body.assumptions]
        ),
    )
    return scenario_detail(db, access, scenario_id)


def create_version(
    db: Session, access: AccessContext, scenario_id: int, body: schemas.ScenarioVersion
) -> dict:
    load_row(db, access, ForecastScenario, scenario_id, codes.FORECASTS_MANAGE)
    version = run(
        db,
        lambda: scenarios_engine.create_version_from_scenario(
            db, access.user.id, scenario_id, body.name, code=body.code
        ),
    )
    return forecast_detail(db, access, version.id)
