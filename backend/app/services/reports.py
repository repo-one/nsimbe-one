"""Reporting (Day 8): statements, trial balance, drill-down, KPIs, project profitability,
exports and the management accounts pack.

The engines (`engines.reporting`, `engines.fpa`) compute everything live from `ledger_entries` and
write the audit rows; this module judges permissions per company (404 for an inaccessible company
or object, 403 `forbidden` without the permission), runs the engine under the transaction contract
(`services.documents.run` commits on success), attaches the honesty labels and `allowed_actions` and
shapes the response. Nothing here posts a journal or stores a figure.

Permissions (plan "Permissions added on Day 8", judged in the object's company): statements, trial
balance, drill, KPIs and pack reading need `reports.read`; project profitability needs
`reports.projects.read` (project managers hold it, not `reports.read`); every export needs
`reports.export` plus the read permission of what it exports; preparing a pack needs
`management_accounts.prepare`, issuing or returning one `management_accounts.issue`.
"""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.engines.fpa import variance
from app.engines.reporting import cash_flow, statements
from app.engines.reporting import drill as drill_engine
from app.engines.reporting import export as export_engine
from app.engines.reporting import kpis as kpi_engine
from app.engines.reporting import pack as pack_engine
from app.engines.reporting import projects as projects_engine
from app.engines.reporting.export import LABEL_UNAUDITED, minor_text, to_plain
from app.models import Company, ManagementAccount
from app.permissions import codes
from app.permissions.access import AccessContext
from app.schemas.reports import PackCommentInput, PackCreate
from app.services.documents import Users, load_row, require_any, run
from app.services.errors import ApiError

OVERHEADS_POLICY = "Policy: LCT site costs stay in overheads (CONVENTIONS section 9)."
SYNTHETIC_BUDGET = "Synthetic demonstration budget"
NOT_BUILT = (
    "Not built (stated): group consolidation, intercompany elimination, multi-currency "
    "translation, server-side PDF, scheduled distribution."
)
CASH_FLOW_NOTE = (
    "Indirect method from ledger movements; only the revaluation of cash is separated, disposals "
    "are not modelled and intercompany and suspense movements are operating."
)
STATEMENT_LABELS = [LABEL_UNAUDITED, OVERHEADS_POLICY, NOT_BUILT]
EXPORT_READ = {
    "trial-balance": codes.REPORTS_READ,
    "profit-and-loss": codes.REPORTS_READ,
    "balance-sheet": codes.REPORTS_READ,
    "cash-flow": codes.REPORTS_READ,
    "budget-variance": codes.BUDGETS_READ,
    "project-profitability": codes.REPORTS_PROJECTS_READ,
    "forecast": codes.FORECASTS_READ,
}
SOURCE_LINKS = {
    "supplier_invoice": "/ap/invoices/{id}",
    "supplier_credit_note": "/ap/credit-notes/{id}",
    "customer_invoice": "/ar/invoices/{id}",
    "customer_receipt": "/ar/receipts/{id}",
    "payroll_run": "/payroll/runs/{id}",
    "expense_claim": "/expenses/claims/{id}",
}


# --- helpers ---------------------------------------------------------------------------------


def held(access: AccessContext, company_id: int) -> frozenset[str]:
    return access.permissions_for(company_id)


def need(value: Any, name: str) -> Any:
    """A parameter the route cannot mark required (it depends on the statement or kind)."""
    if value is None:
        raise ApiError(422, "validation_error", f"{name} is required.")
    return value


def report_actions(access: AccessContext, company_id: int, *, drill: bool) -> list[str]:
    actions = ["drill"] if drill else []
    if codes.REPORTS_EXPORT in held(access, company_id):
        actions.append("export")
    return actions


def _comparative_ranges(data: dict) -> dict:
    return {
        key: {"date_from": value[0], "date_to": value[1]}
        for key, value in data["comparative_ranges"].items()
    }


def statement_view(
    access: AccessContext,
    statement: statements.Statement,
    *,
    show_zero: bool,
    extra_labels: tuple[str, ...] = (),
) -> dict:
    data = to_plain(statement)
    lines = []
    for line in data["lines"]:
        drill = None
        if line["drillable"]:
            drill = {
                "statement": data["statement"],
                "line_code": line["code"],
                "date_from": data["date_from"],
                "date_to": data["date_to"],
            }
        lines.append({**line, "amount": minor_text(line["amount_minor"]), "drill": drill})
    return {
        "company_id": data["company_id"],
        "company_code": data["company_code"],
        "currency_code": data["currency_code"],
        "statement": data["statement"],
        "definition_code": data["definition_code"],
        "date_from": data["date_from"],
        "date_to": data["date_to"],
        "as_at": data["date_to"] if data["statement"] == "bs" else None,
        "show_zero": show_zero,
        "lines": lines,
        "comparative_ranges": _comparative_ranges(data),
        "notes": data["notes"],
        "integrity": data["integrity"],
        "policies": data["policies"],
        "labels": [*STATEMENT_LABELS, *extra_labels],
        "budget": None,
        "allowed_actions": report_actions(access, statement.company_id, drill=True),
    }


# --- statements ------------------------------------------------------------------------------


def trial_balance(
    db: Session,
    access: AccessContext,
    company_id: int,
    date_from: date | None,
    date_to: date | None,
    include_zero: bool,
) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    start, end = need(date_from, "date_from"), need(date_to, "date_to")
    result = run(
        db,
        lambda: statements.generate_trial_balance_columns(
            db, company_id, start, end, include_zero=include_zero
        ),
    )
    data = to_plain(result)
    return {
        **data,
        "include_zero": include_zero,
        "labels": STATEMENT_LABELS,
        "allowed_actions": report_actions(access, company_id, drill=False),
    }


def _budget_columns(
    db: Session, company_id: int, budget_id: int, date_from: date, date_to: date, view: dict
) -> tuple[dict, dict]:
    """Budget and variance per P&L line from the variance engine, and the integrity block with the
    check that the variance engine's actuals equal the statement's lines."""
    var = variance.generate_budget_variance(db, company_id, budget_id, date_from, date_to)
    by_code = {line["code"]: line for line in view["lines"]}
    agrees = True
    lines = {}
    for line in var["lines"]:
        lines[line["line_code"]] = {"month": line["month"], "ytd": line["ytd"]}
        shown = by_code.get(line["line_code"])
        if shown is None:
            continue
        ytd = shown["comparatives"].get("ytd", line["ytd"]["actual_minor"])
        if line["month"]["actual_minor"] != shown["amount_minor"] or (
            line["ytd"]["actual_minor"] != ytd
        ):
            agrees = False
    check = {
        "code": "budget_variance_agrees_pl",
        "ok": agrees,
        "detail": "Budget-variance actuals equal the P&L statement lines (month and year to date)."
        if agrees
        else "Budget-variance actuals differ from the P&L statement lines.",
    }
    integrity = {
        **view["integrity"],
        "checks": [*view["integrity"]["checks"], check],
        "ok": view["integrity"]["ok"] and agrees,
    }
    budget = {
        "available": True,
        "budget_id": var["budget"]["id"],
        "budget_code": var["budget"]["code"],
        "label": SYNTHETIC_BUDGET,
        "lines": lines,
    }
    return budget, integrity


def profit_and_loss(
    db: Session,
    access: AccessContext,
    company_id: int,
    date_from: date | None,
    date_to: date | None,
    budget_id: int | None,
    show_zero: bool,
) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    if budget_id is not None:
        require_any(access, company_id, codes.BUDGETS_READ)
    start, end = need(date_from, "date_from"), need(date_to, "date_to")

    def action() -> dict:
        result = statements.generate_profit_and_loss(
            db, company_id, start, end, show_zero=show_zero
        )
        view = statement_view(access, result, show_zero=show_zero)
        if budget_id is None:
            return view
        budget, integrity = _budget_columns(db, company_id, budget_id, start, end, view)
        return {
            **view,
            "budget": budget,
            "integrity": integrity,
            "labels": [*view["labels"], SYNTHETIC_BUDGET],
        }

    return run(db, action)


def balance_sheet(
    db: Session,
    access: AccessContext,
    company_id: int,
    as_at: date | None,
    compare: bool,
    show_zero: bool,
) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    day = need(as_at, "as_at")
    result = run(
        db,
        lambda: statements.generate_balance_sheet(
            db, company_id, day, compare=compare, show_zero=show_zero
        ),
    )
    return statement_view(
        access,
        result,
        show_zero=show_zero,
        extra_labels=(
            "Retentions held are a contract asset; the part due after more than one year is "
            "disclosed in the note (Day 6 retention schedule).",
        ),
    )


def cash_flow_statement(
    db: Session,
    access: AccessContext,
    company_id: int,
    date_from: date | None,
    date_to: date | None,
    show_zero: bool,
) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    start, end = need(date_from, "date_from"), need(date_to, "date_to")
    result = run(
        db,
        lambda: cash_flow.generate_cash_flow(db, company_id, start, end, show_zero=show_zero),
    )
    return statement_view(access, result, show_zero=show_zero, extra_labels=(CASH_FLOW_NOTE,))


# --- drill-down ------------------------------------------------------------------------------


def _source_document(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    template = SOURCE_LINKS.get(doc["type"])
    return {**doc, "link": template.format(id=doc["id"]) if template else None}


def _entries(db: Session, company_id: int, account: dict) -> dict:
    detail = drill_engine.drill_account(
        db,
        company_id,
        account["account_id"],
        account["date_from"],
        account["date_to"],
        source=account["source"],
    )
    entries = [
        {
            **entry,
            "journal_link": f"/gl/journals/{entry['journal_id']}",
            "source_document": _source_document(entry["source_document"]),
        }
        for entry in to_plain(detail)["entries"]
    ]
    return {"entries": entries, "entries_total_net_debit_minor": detail.total_net_debit_minor}


def drill(
    db: Session,
    access: AccessContext,
    company_id: int,
    statement: str,
    line: str,
    date_from: date | None,
    date_to: date | None,
    as_at: date | None,
    column: str,
    include_entries: bool,
    account_id: int | None,
) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    start = None
    if statement == "bs":
        end = need(as_at or date_to, "as_at")
    else:
        end, start = need(date_to, "date_to"), need(date_from, "date_from")
    want_entries = include_entries or account_id is not None

    def action() -> dict:
        detail = to_plain(
            drill_engine.drill_line(
                db, company_id, statement, line, date_from=start, date_to=end, column=column
            )
        )
        accounts = []
        for account in detail["accounts"]:
            extra: dict = {}
            if want_entries and account_id in (None, account["account_id"]):
                extra = _entries(db, company_id, account)
            accounts.append({**account, **extra})
        if account_id is not None and not any(a["account_id"] == account_id for a in accounts):
            raise ApiError(404, "not_found", "The account is not part of this line.")
        return {
            **detail,
            "accounts": accounts,
            "amount": minor_text(detail["amount_minor"]),
            "labels": STATEMENT_LABELS,
            "allowed_actions": report_actions(access, company_id, drill=True),
        }

    return run(db, action)


# --- KPIs and project profitability ----------------------------------------------------------


def kpis(db: Session, access: AccessContext, company_id: int, period: str | None) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    month = need(period, "period")
    result = run(db, lambda: kpi_engine.generate_kpis(db, company_id, month))
    return {
        **result,
        "labels": [LABEL_UNAUDITED],
        "allowed_actions": report_actions(access, company_id, drill=True),
    }


def project_profitability(
    db: Session, access: AccessContext, company_id: int, as_at: date | None
) -> dict:
    require_any(access, company_id, codes.REPORTS_PROJECTS_READ)
    day = need(as_at, "as_at")
    result = run(db, lambda: projects_engine.generate_project_profitability(db, company_id, day))
    return {
        **result,
        "honesty": [
            LABEL_UNAUDITED,
            projects_engine.WIP_LABEL,
            projects_engine.TAKE_ON_LABEL,
            OVERHEADS_POLICY,
        ],
        "allowed_actions": report_actions(access, company_id, drill=False),
    }


# --- exports ---------------------------------------------------------------------------------


def export_report(
    db: Session,
    access: AccessContext,
    kind: str,
    company_id: int,
    fmt: str,
    params: dict[str, Any],
) -> export_engine.ExportResult:
    require_any(access, company_id, codes.REPORTS_EXPORT)
    if kind not in EXPORT_READ:
        raise ApiError(
            422,
            "invalid_kind",
            f"Export kind must be one of {', '.join(export_engine.KINDS)}.",
            {"kinds": list(export_engine.KINDS)},
        )
    require_any(access, company_id, EXPORT_READ[kind])
    if fmt != "csv":
        raise ApiError(
            422,
            "unsupported_format",
            "Only format=csv is built for a single report (XLSX and server-side PDF are not "
            "built); a pack exports as format=zip.",
        )
    return run(
        db,
        lambda: export_engine.export_report(db, access.user.id, kind, company_id, **params),
    )


def export_pack(db: Session, access: AccessContext, pack_id: int, fmt: str):
    row = load_row(db, access, ManagementAccount, pack_id, codes.REPORTS_EXPORT)
    require_any(access, row.company_id, codes.REPORTS_READ)
    if fmt != "zip":
        raise ApiError(422, "unsupported_format", "A pack exports as format=zip.")
    return run(db, lambda: export_engine.export_pack_zip(db, access.user.id, pack_id))


def list_exports(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.REPORTS_EXPORT)
    result = run(db, lambda: export_engine.list_report_runs(db, company_id))
    users = Users(db)
    items = []
    for item in result["items"]:
        generated_by = item.pop("generated_by_user_id")
        items.append({**item, "generated_by": users.ref(generated_by)})
    return {"items": items, "total": result["total"]}


# --- management accounts ---------------------------------------------------------------------


def pack_actions(access: AccessContext, pack: ManagementAccount) -> list[str]:
    """What the server would accept from this caller on this pack now."""
    permissions = held(access, pack.company_id)
    prepare = codes.MANAGEMENT_ACCOUNTS_PREPARE in permissions
    issue = codes.MANAGEMENT_ACCOUNTS_ISSUE in permissions
    actions: list[str] = []
    if pack.status in ("draft", "in_review") and prepare:
        actions.append("comment")
    if pack.status == "draft" and prepare:
        actions.append("submit")
    if pack.status == "in_review" and issue:
        if pack.prepared_by_user_id != access.user.id:
            actions.append("issue")
        actions.append("return")
    if codes.REPORTS_EXPORT in permissions:
        actions.append("export")
    return actions


def _pack_refs(users: Users, data: dict) -> dict:
    out = dict(data)
    for role in ("prepared", "submitted", "issued", "returned"):
        out[f"{role}_by"] = users.ref(out.pop(f"{role}_by_user_id", None))
    return out


def _pack_header(db: Session, access: AccessContext, users: Users, pack: ManagementAccount) -> dict:
    header = _pack_refs(users, pack_engine.pack_header(db, pack))
    header["company_code"] = db.get(Company, pack.company_id).code
    header["allowed_actions"] = pack_actions(access, pack)
    return header


def list_packs(db: Session, access: AccessContext, company_id: int) -> dict:
    require_any(access, company_id, codes.REPORTS_READ)
    result = run(db, lambda: pack_engine.list_packs(db, company_id))
    users = Users(db)
    items = [
        _pack_header(db, access, users, db.get(ManagementAccount, item["id"]))
        for item in result["items"]
    ]
    return {"items": items, "total": result["total"]}


def pack_detail(db: Session, access: AccessContext, pack_id: int) -> dict:
    """The pack composed live from the ledger now (the ledger-change warning for an issued pack)."""
    pack = load_row(db, access, ManagementAccount, pack_id, codes.REPORTS_READ)
    users = Users(db)
    composed = run(db, lambda: pack_engine.open_pack(db, pack_id))
    out = _pack_refs(users, composed)
    out["allowed_actions"] = pack_actions(access, pack)
    for section in out["sections"].values():
        section["comments"] = [
            {**c, "author": users.ref(c["author_user_id"])} for c in section["comments"]
        ]
    return out


def create_pack(db: Session, access: AccessContext, body: PackCreate) -> dict:
    require_any(access, body.company_id, codes.MANAGEMENT_ACCOUNTS_PREPARE)
    pack = run(
        db,
        lambda: pack_engine.create_pack(
            db,
            access.user.id,
            body.company_id,
            body.period,
            budget_id=body.budget_id,
            forecast_version_id=body.forecast_version_id,
        ),
    )
    return pack_detail(db, access, pack.id)


def set_comments(
    db: Session, access: AccessContext, pack_id: int, comments: list[PackCommentInput]
) -> dict:
    load_row(db, access, ManagementAccount, pack_id, codes.MANAGEMENT_ACCOUNTS_PREPARE)
    run(
        db,
        lambda: pack_engine.set_comments(
            db, access.user.id, pack_id, [c.model_dump() for c in comments]
        ),
    )
    return pack_detail(db, access, pack_id)


def submit_pack(db: Session, access: AccessContext, pack_id: int) -> dict:
    load_row(db, access, ManagementAccount, pack_id, codes.MANAGEMENT_ACCOUNTS_PREPARE)
    run(db, lambda: pack_engine.submit_pack(db, access.user.id, pack_id))
    return pack_detail(db, access, pack_id)


def issue_pack(db: Session, access: AccessContext, pack_id: int) -> dict:
    load_row(db, access, ManagementAccount, pack_id, codes.MANAGEMENT_ACCOUNTS_ISSUE)
    run(db, lambda: pack_engine.issue_pack(db, access.user.id, pack_id))
    return pack_detail(db, access, pack_id)


def return_pack(db: Session, access: AccessContext, pack_id: int, reason: str) -> dict:
    load_row(db, access, ManagementAccount, pack_id, codes.MANAGEMENT_ACCOUNTS_ISSUE)
    run(db, lambda: pack_engine.return_pack(db, access.user.id, pack_id, reason))
    return pack_detail(db, access, pack_id)
