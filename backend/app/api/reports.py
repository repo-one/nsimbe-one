"""Reporting (Day 8): financial statements, trial balance, drill-down, KPIs, project profitability,
exports and the management accounts pack. Every figure is computed live from the ledger."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.errors import PROTECTED, WRITE
from app.api.params import CompanyId, OptionalDate, OptionalId, RowId
from app.database.session import get_db
from app.permissions.access import AccessContext
from app.permissions.dependencies import current_access
from app.schemas import reports as schemas
from app.services import reports as service

router = APIRouter()
Db = Depends(get_db)
Access = Depends(current_access)
ZeroFlag = Annotated[bool, Query(description="Show lines and accounts that are 0.00.")]
FormatParam = Annotated[str, Query(max_length=10, description="`csv` (report) or `zip` (pack).")]
PeriodParam = Annotated[
    str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Month, `YYYY-MM`.")
]
LiveNote = (
    " Computed live from the ledger when asked; no figure is stored. Management information - "
    "unaudited; VAT, CIS and corporation tax out of scope."
)
CSV_RESPONSE = {
    200: {"description": "The CSV file.", "content": {"text/csv": {"schema": {"type": "string"}}}}
}
ZIP_RESPONSE = {
    200: {
        "description": "The ZIP of CSVs.",
        "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
    }
}


def _file(result) -> Response:
    return Response(
        content=result.content,
        media_type=result.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
            "X-Report-Run-Id": str(result.run_id),
            "X-Ledger-Fingerprint": result.ledger_fingerprint,
        },
    )


# --- statements ------------------------------------------------------------------------------


@router.get(
    "/reports/trial-balance",
    response_model=schemas.TrialBalanceColumns,
    tags=["reports"],
    summary="Trial balance with opening, period and closing columns",
    description="Needs `reports.read` in the company. Opening, period debit and credit and closing "
    "columns for `date_from`..`date_to` from `ledger_entries`; the closing column equals Day 2's "
    "trial balance for `date_to` (`trial_balance_matches_ledger`). An account that cleared to "
    "0.00 in the range still shows; `include_zero` adds every other 0.00 account. Carries the "
    "integrity block, the honesty labels and `allowed_actions`." + LiveNote,
    responses=PROTECTED,
)
def trial_balance(
    company_id: CompanyId,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    include_zero: ZeroFlag = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.trial_balance(db, access, company_id, date_from, date_to, include_zero)


@router.get(
    "/reports/profit-and-loss",
    response_model=schemas.Statement,
    tags=["reports"],
    summary="Profit and loss",
    description="Needs `reports.read` (and `budgets.read` with `budget_id`). The period "
    "`date_from`..`date_to` must lie within one financial year (422 "
    "`range_crosses_financial_year`). Each line carries `comparatives.ytd` (financial year "
    "start to `date_to`). With `budget_id` the "
    "response adds `budget`: per line code the month and year-to-date actual, budget, variance, "
    "variance % and favourable / adverse from the variance engine (the range must be whole months "
    "of the budget's year, 422 `range_not_period_aligned`); the integrity block then also checks "
    "that the variance actuals equal the statement. Income is positive, costs negative, FX gains "
    "positive. Policies, labels (incl. the synthetic budget label) and drill parameters per line "
    "are returned." + LiveNote,
    responses=PROTECTED,
)
def profit_and_loss(
    company_id: CompanyId,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    budget_id: OptionalId = None,
    show_zero: ZeroFlag = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.profit_and_loss(db, access, company_id, date_from, date_to, budget_id, show_zero)


@router.get(
    "/reports/balance-sheet",
    response_model=schemas.Statement,
    tags=["reports"],
    summary="Balance sheet",
    description="Needs `reports.read`. As at `as_at`, cumulative from the ledger. Assets positive, "
    "liabilities negative, equity positive; net assets equal total equity. With `compare=true` "
    "each line carries `comparatives.prior_month_end`. `notes."
    "retention_due_after_more_than_one_year_minor` is Day 6's retention disclosure. Unmapped "
    'accounts appear on an "Unmapped accounts" line and fail the integrity block.' + LiveNote,
    responses=PROTECTED,
)
def balance_sheet(
    company_id: CompanyId,
    as_at: OptionalDate = None,
    compare: Annotated[bool, Query(description="Add the prior month-end column.")] = False,
    show_zero: ZeroFlag = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.balance_sheet(db, access, company_id, as_at, compare, show_zero)


@router.get(
    "/reports/cash-flow",
    response_model=schemas.Statement,
    tags=["reports"],
    summary="Cash flow (indirect method)",
    description="Needs `reports.read`. The period must lie within one financial year (422 "
    "`range_crosses_financial_year`). Opening cash + net increase = closing cash; any difference "
    'shows as an "Unclassified movement" line and fails integrity. Inflows positive, outflows '
    "negative. `comparatives.ytd` is the financial year to date." + LiveNote,
    responses=PROTECTED,
)
def cash_flow(
    company_id: CompanyId,
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    show_zero: ZeroFlag = False,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.cash_flow_statement(db, access, company_id, date_from, date_to, show_zero)


@router.get(
    "/reports/drill",
    response_model=schemas.Drill,
    tags=["reports"],
    summary="Drill into a statement line",
    description="Needs `reports.read`. A subtotal drills to its component lines; any other line to "
    "its accounts, and (with `include_entries=true`, or `account_id` for one account) to the "
    "ledger entries behind each account with journal links (`/gl/journals/{id}`) and the source "
    "document (supplier invoice, payment, customer invoice, receipt, payroll run, expense claim) "
    "where one exists. Use the `drill` parameters a statement line returns; add `column=ytd` "
    "(P&L, cash flow) or `column=prior_month_end` (balance sheet) for a comparative. Σ accounts = "
    "the line; Σ components = the subtotal; `sign * entries_total_net_debit_minor = amount_minor`. "
    "Balance sheet: pass `as_at` (or `date_to`); `date_from` is ignored." + LiveNote,
    responses=PROTECTED,
)
def drill(
    company_id: CompanyId,
    statement: Annotated[Literal["pl", "bs", "cf"], Query()],
    line: Annotated[str, Query(min_length=1, max_length=60, description="Statement line code.")],
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    as_at: OptionalDate = None,
    column: Annotated[Literal["amount", "ytd", "prior_month_end"], Query()] = "amount",
    include_entries: Annotated[bool, Query()] = False,
    account_id: OptionalId = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.drill(
        db,
        access,
        company_id,
        statement,
        line,
        date_from,
        date_to,
        as_at,
        column,
        include_entries,
        account_id,
    )


@router.get(
    "/reports/kpis",
    response_model=schemas.Kpis,
    tags=["reports"],
    summary="Management KPIs for a month",
    description="Needs `reports.read`. Revenue, gross margin %, operating margin %, cash and net "
    "current assets for the month `period` (`YYYY-MM`), each with its stated formula and drill "
    "parameters. Percentages are 2-dp strings, null with a reason when revenue is 0. 404 for a "
    "month the company has no period for." + LiveNote,
    responses=PROTECTED,
)
def kpis(
    company_id: CompanyId,
    period: PeriodParam = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.kpis(db, access, company_id, period)


@router.get(
    "/reports/project-profitability",
    response_model=schemas.ProjectProfitability,
    tags=["reports"],
    summary="Project profitability",
    description="Needs `reports.projects.read` (project managers hold it; they do not hold "
    "`reports.read`, so they get 403 on the statements). One row per project as at "
    "`as_at`: Day 6's portfolio row and `project_finance_summary` figures unchanged (`figures` = "
    "the 24 scenario-F keys, plus the actual cost and open commitments breakdowns), the ledger "
    "tie-out per project "
    'and the take-on shown separately ("pre-ledger take-on - not posted to this ledger"). '
    "Work-in-progress, earned revenue and the onerous provision are illustrative and not posted. "
    "Rows link to `/projects/{id}`." + LiveNote,
    responses=PROTECTED,
)
def project_profitability(
    company_id: CompanyId,
    as_at: OptionalDate = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    return service.project_profitability(db, access, company_id, as_at)


# --- exports ---------------------------------------------------------------------------------


@router.get(
    "/reports/{kind}/export",
    response_class=Response,
    tags=["reports"],
    summary="Export a report as CSV",
    description="Needs `reports.export` plus the read permission of the report. `kind`: "
    "trial-balance, profit-and-loss, balance-sheet, cash-flow, budget-variance, "
    "project-profitability, forecast. `format` must be `csv` (422 `unsupported_format` otherwise; "
    "XLSX and server-side PDF are not built). Parameters as the screen: trial-balance "
    "`date_from`, `date_to`, `include_zero`; profit-and-loss and cash-flow `date_from`, `date_to`, "
    "`show_zero`; balance-sheet `as_at`, `compare`, `show_zero`; budget-variance `budget_id`, "
    "`date_from`, `date_to`; project-profitability `as_at`; forecast `version_id`. The file is "
    "generated by the same engine call as the screen (`text/csv`, `Content-Disposition`; headers "
    "`X-Report-Run-Id`, `X-Ledger-Fingerprint`) and writes a `report_runs` row (see `GET "
    "/exports`) and an audit row. Money columns are minor units plus a 2-decimal `amount`."
    + LiveNote,
    responses={**PROTECTED, **CSV_RESPONSE},
)
def export_report(
    kind: str,
    company_id: CompanyId,
    format: FormatParam = "csv",  # noqa: A002 (the contract's parameter name)
    date_from: OptionalDate = None,
    date_to: OptionalDate = None,
    as_at: OptionalDate = None,
    include_zero: ZeroFlag = False,
    show_zero: ZeroFlag = False,
    compare: Annotated[bool, Query()] = False,
    budget_id: OptionalId = None,
    version_id: OptionalId = None,
    db: Session = Db,
    access: AccessContext = Access,
):
    params = {
        "date_from": date_from,
        "date_to": date_to,
        "as_at": as_at,
        "include_zero": include_zero,
        "show_zero": show_zero,
        "compare": compare,
        "budget_id": budget_id,
        "version_id": version_id,
    }
    return _file(service.export_report(db, access, kind, company_id, format, params))


@router.get(
    "/exports",
    response_model=schemas.ExportRunPage,
    tags=["reports"],
    summary="List report runs (exports and issued packs)",
    description="Needs `reports.export`. The company's `report_runs`, newest first: kind, "
    "parameters, format (csv, zip or screen for an issued pack), who, when and the ledger "
    "fingerprint (`count:max_id:sum_debit` of the ledger entries up to the report date). A run "
    "holds no figure.",
    responses=PROTECTED,
)
def list_exports(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.list_exports(db, access, company_id)


# --- management accounts ---------------------------------------------------------------------


@router.get(
    "/management-accounts",
    response_model=schemas.PackPage,
    tags=["management-accounts"],
    summary="List management accounts packs",
    description="Needs `reports.read`. Newest month first. `allowed_actions`: comment, submit, "
    "issue (not for the preparer), return, export - what the server would accept from you.",
    responses=PROTECTED,
)
def list_packs(company_id: CompanyId, db: Session = Db, access: AccessContext = Access):
    return service.list_packs(db, access, company_id)


@router.post(
    "/management-accounts",
    response_model=schemas.Pack,
    status_code=201,
    tags=["management-accounts"],
    summary="Create a management accounts pack",
    description="Needs `management_accounts.prepare`. A draft pack for the company and month "
    "(`YYYY-MM`); the budget and forecast version default to the year's approved budget and "
    "latest approved forecast. 409 `pack_exists` while a non-returned pack exists for the month "
    "(a returned pack is final). Audited.",
    responses=WRITE,
)
def create_pack(body: schemas.PackCreate, db: Session = Db, access: AccessContext = Access):
    return service.create_pack(db, access, body)


@router.get(
    "/management-accounts/{pack_id}",
    response_model=schemas.Pack,
    tags=["management-accounts"],
    summary="Open a management accounts pack",
    description="Needs `reports.read`. The pack is composed live from the ledger now: KPIs, P&L "
    "(month and YTD with budget and variance), balance sheet, cash flow, trial balance, project "
    "profitability, budget versus actual and the forecast outturn, each section with its "
    "commentary. An issued pack carries `ledger_change`: when the ledger has changed since issue "
    '(`changed`, `entries_added`, `message` "the ledger has changed since this pack was issued '
    "(n entries)\"). The integrity block merges the statements' checks." + LiveNote,
    responses=PROTECTED,
)
def get_pack(pack_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.pack_detail(db, access, pack_id)


@router.put(
    "/management-accounts/{pack_id}/comments",
    response_model=schemas.Pack,
    tags=["management-accounts"],
    summary="Set the commentary of a pack",
    description="Needs `management_accounts.prepare`. Each `{section, line_code?, body}` replaces "
    "the comment of the same section and line; an empty body removes it. Draft or in-review packs "
    "only (409 `invalid_status`). Audited.",
    responses=WRITE,
)
def set_comments(
    pack_id: RowId, body: schemas.PackComments, db: Session = Db, access: AccessContext = Access
):
    return service.set_comments(db, access, pack_id, body.comments)


@router.post(
    "/management-accounts/{pack_id}/submit",
    response_model=schemas.Pack,
    tags=["management-accounts"],
    summary="Submit a pack for review",
    description="Needs `management_accounts.prepare`. Draft to in review (409 `invalid_status` "
    "otherwise). Audited.",
    responses=WRITE,
)
def submit_pack(pack_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.submit_pack(db, access, pack_id)


@router.post(
    "/management-accounts/{pack_id}/issue",
    response_model=schemas.Pack,
    tags=["management-accounts"],
    summary="Issue a pack",
    description="Needs `management_accounts.issue`. In review to issued by a user other than the "
    "preparer (403 `segregation_of_duties`). Stores the ledger fingerprint and writes a "
    "`report_runs` row. An issued pack is frozen. Audited.",
    responses=WRITE,
)
def issue_pack(pack_id: RowId, db: Session = Db, access: AccessContext = Access):
    return service.issue_pack(db, access, pack_id)


@router.post(
    "/management-accounts/{pack_id}/return",
    response_model=schemas.Pack,
    tags=["management-accounts"],
    summary="Return a pack with a reason",
    description="Needs `management_accounts.issue`. In review to returned with `reason` (5-500 "
    "characters, 422 `invalid_reason`). A returned pack is final; a new pack may then be created "
    "for the month. Audited.",
    responses=WRITE,
)
def return_pack(
    pack_id: RowId, body: schemas.PackReturn, db: Session = Db, access: AccessContext = Access
):
    return service.return_pack(db, access, pack_id, body.reason)


@router.get(
    "/management-accounts/{pack_id}/export",
    response_class=Response,
    tags=["management-accounts"],
    summary="Export a pack as a ZIP of CSVs",
    description="Needs `reports.export` and `reports.read`. `format=zip` (422 `unsupported_format` "
    "otherwise). One CSV per section written from the sections the pack composed, a README with "
    "the honesty labels and fingerprint, and a manifest with each file's SHA-256 (stdlib "
    "`zipfile`). Writes a `report_runs` row. Works for a pack in any status." + LiveNote,
    responses={**PROTECTED, **ZIP_RESPONSE},
)
def export_pack(
    pack_id: RowId,
    format: FormatParam = "zip",  # noqa: A002 (the contract's parameter name)
    db: Session = Db,
    access: AccessContext = Access,
):
    return _file(service.export_pack(db, access, pack_id, format))
