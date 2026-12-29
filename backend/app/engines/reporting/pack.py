"""Management accounts pack (Day 8 AC9): the monthly pack per company and month.

A pack row holds workflow state only (status, who and when, the budget and forecast version it
refers to, commentary); every figure is COMPOSED LIVE from the ledger when the pack is opened
(`compose_pack`, plan D4): KPIs, P&L (month and year to date, with budget and variance columns),
balance sheet (with the prior month end), cash flow, trial balance (opening, period, closing),
project profitability, budget versus actual and the latest approved forecast outturn. Nothing is
copied into a table. The integrity block merges the statements' checks and adds
`budget_variance_agrees_pl` (the variance engine's actuals equal the P&L statement lines).

Workflow: `create_pack` (draft; budget and forecast default to the year's approved budget and
latest approved forecast) -> `set_comments` (per section, draft or in review) -> `submit_pack`
(in_review) -> `issue_pack` (issuer != preparer, 403 `segregation_of_duties`) or `return_pack`
(reason 5-500 characters). An issued pack is frozen; a returned pack is FINAL (a new pack may then
be created for the month). Issuing stores the ledger fingerprint (`export.ledger_fingerprint`:
count, max id and sum of debits of the company's entries up to the period end) and writes a
`report_runs` row. Opening an issued pack recomputes the fingerprint; when it differs the pack says
"the ledger has changed since this pack was issued (n entries)". Every call writes `audit_logs`
(`management_account.*`). Nothing posts a journal.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utc_now
from app.engines.fpa import budgets, forecasts, variance
from app.engines.fpa._common import audit, err
from app.engines.reporting import cash_flow, kpis, statements
from app.engines.reporting import projects as projects_report
from app.engines.reporting.export import (
    LABEL_UNAUDITED,
    PACK_KIND,
    describe_fingerprint_change,
    ledger_fingerprint,
    record_report_run,
    to_plain,
)
from app.engines.reporting.integrity import IntegrityCheck, build_integrity, merge_integrity
from app.engines.treasury._common import clean_reason, require_user
from app.models import (
    Budget,
    Company,
    FinancialPeriod,
    ForecastVersion,
    ManagementAccount,
    ManagementAccountComment,
)

SECTIONS = (
    ("kpis", "Key performance indicators"),
    ("profit_and_loss", "Profit and loss, month and year to date, against budget"),
    ("balance_sheet", "Balance sheet"),
    ("cash_flow", "Cash flow"),
    ("trial_balance", "Trial balance"),
    ("project_profitability", "Project profitability"),
    ("budget_variance", "Budget versus actual"),
    ("forecast", "Latest approved forecast outturn"),
)
SECTION_CODES = tuple(code for code, _ in SECTIONS)
MAX_COMMENT = 4000
LABELS = (
    LABEL_UNAUDITED,
    "Policy: LCT site costs stay in overheads (CONVENTIONS section 9).",
    "Budgets in the demonstration data are a synthetic demonstration budget.",
    "Project work-in-progress, earned revenue and the onerous-contract provision are illustrative "
    "and not posted; take-on amounts are pre-ledger take-on, not posted to this ledger.",
    "Forecast actual months are read live from the ledger; only forecast months are stored.",
    "Not built (stated): group consolidation, intercompany elimination, multi-currency "
    "translation, server-side PDF, scheduled distribution.",
)


def load_pack(session: Session, pack_id: object) -> ManagementAccount:
    pack = None
    if isinstance(pack_id, int) and not isinstance(pack_id, bool):
        pack = session.get(ManagementAccount, pack_id)
    if pack is None:
        raise err("not_found", "Management accounts pack not found.", 404)
    return pack


def _period_of(session: Session, pack: ManagementAccount) -> FinancialPeriod:
    return session.get(FinancialPeriod, pack.period_id)


def create_pack(
    session: Session,
    user_id: int,
    company_id: int,
    period: object,
    *,
    budget_id: int | None = None,
    forecast_version_id: int | None = None,
) -> ManagementAccount:
    """A DRAFT pack for the company and month (`YYYY-MM`, a period id or a period)."""
    require_user(session, user_id)
    company = session.get(Company, company_id) if isinstance(company_id, int) else None
    if company is None:
        raise err("not_found", "Company not found.", 404)
    period_row = kpis.resolve_period(session, company.id, period)
    live = session.scalars(
        select(ManagementAccount).where(
            ManagementAccount.company_id == company.id,
            ManagementAccount.period_id == period_row.id,
            ManagementAccount.status != "returned",
        )
    ).first()
    if live is not None:
        raise err(
            "pack_exists",
            f"A pack for {company.code} {period_row.start_date:%Y-%m} already exists "
            f"({live.status}); a returned pack is final, and only then can a new one be made.",
            409,
            pack_id=live.id,
        )
    if budget_id is None:
        default = budgets.approved_budget(session, company.id, period_row.fiscal_year)
        budget_id = default.id if default else None
    else:
        budget = budgets.load_budget(session, budget_id)
        if budget.company_id != company.id or budget.fiscal_year != period_row.fiscal_year:
            raise err("validation_error", "The budget must be of this company and financial year.")
    if forecast_version_id is None:
        latest = forecasts.latest_approved_forecast(session, company.id, period_row.fiscal_year)
        forecast_version_id = latest.id if latest else None
    else:
        version = forecasts.load_version(session, forecast_version_id)
        if version.company_id != company.id or version.fiscal_year != period_row.fiscal_year:
            raise err(
                "validation_error", "The forecast must be of this company and financial year."
            )
    pack = ManagementAccount(
        company_id=company.id,
        period_id=period_row.id,
        status="draft",
        budget_id=budget_id,
        forecast_version_id=forecast_version_id,
        prepared_by_user_id=user_id,
    )
    session.add(pack)
    session.flush()
    audit(
        session,
        user_id,
        [company.id],
        "management_account",
        pack.id,
        "created",
        period=f"{period_row.start_date:%Y-%m}",
        budget_id=budget_id,
        forecast_version_id=forecast_version_id,
    )
    return pack


def set_pack_references(
    session: Session,
    user_id: int,
    pack_id: int,
    *,
    budget_id: int | None,
    forecast_version_id: int | None,
) -> ManagementAccount:
    """Change the budget and forecast version of a DRAFT pack (None = none)."""
    require_user(session, user_id)
    pack = load_pack(session, pack_id)
    _require_status(pack, ("draft",))
    period_row = _period_of(session, pack)
    if budget_id is not None:
        budget = budgets.load_budget(session, budget_id)
        if budget.company_id != pack.company_id or budget.fiscal_year != period_row.fiscal_year:
            raise err("validation_error", "The budget must be of this company and financial year.")
    if forecast_version_id is not None:
        version = forecasts.load_version(session, forecast_version_id)
        if version.company_id != pack.company_id or version.fiscal_year != period_row.fiscal_year:
            raise err(
                "validation_error", "The forecast must be of this company and financial year."
            )
    pack.budget_id = budget_id
    pack.forecast_version_id = forecast_version_id
    session.flush()
    audit(
        session,
        user_id,
        [pack.company_id],
        "management_account",
        pack.id,
        "references_set",
        budget_id=budget_id,
        forecast_version_id=forecast_version_id,
    )
    return pack


def _require_status(pack: ManagementAccount, allowed: tuple[str, ...]) -> None:
    if pack.status not in allowed:
        raise err(
            "invalid_status",
            f"The pack is {pack.status}; this action needs {' or '.join(allowed)}.",
            409,
            status=pack.status,
        )


def set_comments(
    session: Session, user_id: int, pack_id: int, comments: list[dict]
) -> ManagementAccount:
    """Set commentary: each `{section, line_code?, body}` replaces the comment of the same section
    and line (an empty body removes it). Draft or in-review packs only."""
    require_user(session, user_id)
    pack = load_pack(session, pack_id)
    _require_status(pack, ("draft", "in_review"))
    if not isinstance(comments, list):
        raise err("validation_error", "comments must be a list.")
    parsed = []
    for index, item in enumerate(comments, start=1):
        if not isinstance(item, dict):
            raise err("validation_error", f"Comment {index} must be an object.")
        section = item.get("section")
        if section not in SECTION_CODES:
            raise err(
                "invalid_section",
                f"Comment {index}: section must be one of {', '.join(SECTION_CODES)}.",
            )
        line_code = item.get("line_code")
        if line_code is not None and (
            not isinstance(line_code, str) or not 1 <= len(line_code) <= 60
        ):
            raise err(
                "validation_error", f"Comment {index}: line_code must be text up to 60 characters."
            )
        body = item.get("body")
        body = body.strip() if isinstance(body, str) else ""
        if len(body) > MAX_COMMENT:
            raise err("validation_error", f"Comment {index}: at most {MAX_COMMENT} characters.")
        parsed.append((section, line_code, body))
    for section, line_code, body in parsed:
        existing = session.scalars(
            select(ManagementAccountComment).where(
                ManagementAccountComment.pack_id == pack.id,
                ManagementAccountComment.section == section,
                ManagementAccountComment.line_code.is_(None)
                if line_code is None
                else ManagementAccountComment.line_code == line_code,
            )
        ).all()
        for row in existing:
            session.delete(row)
        session.flush()
        if body:
            session.add(
                ManagementAccountComment(
                    pack_id=pack.id,
                    section=section,
                    line_code=line_code,
                    body=body,
                    author_user_id=user_id,
                )
            )
    session.flush()
    audit(
        session,
        user_id,
        [pack.company_id],
        "management_account",
        pack.id,
        "comments_set",
        sections=sorted({s for s, _, _ in parsed}),
    )
    return pack


def submit_pack(session: Session, user_id: int, pack_id: int) -> ManagementAccount:
    require_user(session, user_id)
    pack = load_pack(session, pack_id)
    _require_status(pack, ("draft",))
    pack.status = "in_review"
    pack.submitted_by_user_id = user_id
    pack.submitted_at = utc_now()
    session.flush()
    audit(session, user_id, [pack.company_id], "management_account", pack.id, "submitted")
    return pack


def issue_pack(session: Session, user_id: int, pack_id: int) -> ManagementAccount:
    """In review -> issued by a user other than the preparer. Stores the ledger fingerprint and
    writes the `report_runs` row."""
    require_user(session, user_id)
    pack = load_pack(session, pack_id)
    _require_status(pack, ("in_review",))
    if pack.prepared_by_user_id == user_id:
        raise err(
            "segregation_of_duties",
            "A pack must be issued by a different user from the preparer.",
            403,
        )
    period_row = _period_of(session, pack)
    fingerprint = ledger_fingerprint(session, pack.company_id, period_row.end_date)
    pack.status = "issued"
    pack.issued_by_user_id = user_id
    pack.issued_at = utc_now()
    pack.issued_fingerprint = fingerprint
    session.flush()
    record_report_run(
        session,
        user_id,
        pack.company_id,
        PACK_KIND,
        {
            "pack_id": pack.id,
            "period": f"{period_row.start_date:%Y-%m}",
            "budget_id": pack.budget_id,
            "forecast_version_id": pack.forecast_version_id,
            "event": "issued",
        },
        "screen",
        period_row.end_date,
        management_account_id=pack.id,
    )
    audit(
        session,
        user_id,
        [pack.company_id],
        "management_account",
        pack.id,
        "issued",
        ledger_fingerprint=fingerprint,
    )
    return pack


def return_pack(session: Session, user_id: int, pack_id: int, reason: str) -> ManagementAccount:
    """In review -> returned with a reason. A returned pack is final."""
    require_user(session, user_id)
    pack = load_pack(session, pack_id)
    _require_status(pack, ("in_review",))
    text = clean_reason(reason)
    pack.status = "returned"
    pack.returned_by_user_id = user_id
    pack.returned_at = utc_now()
    pack.return_reason = text
    session.flush()
    audit(
        session, user_id, [pack.company_id], "management_account", pack.id, "returned", reason=text
    )
    return pack


# --- reads and composition ------------------------------------------------------------------------


def pack_header(session: Session, pack: ManagementAccount) -> dict:
    period_row = _period_of(session, pack)
    return {
        "id": pack.id,
        "company_id": pack.company_id,
        "period": f"{period_row.start_date:%Y-%m}",
        "period_id": pack.period_id,
        "fiscal_year": period_row.fiscal_year,
        "status": pack.status,
        "budget_id": pack.budget_id,
        "forecast_version_id": pack.forecast_version_id,
        "prepared_by_user_id": pack.prepared_by_user_id,
        "prepared_at": pack.prepared_at,
        "submitted_by_user_id": pack.submitted_by_user_id,
        "submitted_at": pack.submitted_at,
        "issued_by_user_id": pack.issued_by_user_id,
        "issued_at": pack.issued_at,
        "returned_by_user_id": pack.returned_by_user_id,
        "returned_at": pack.returned_at,
        "return_reason": pack.return_reason,
        "issued_fingerprint": pack.issued_fingerprint,
    }


def list_packs(session: Session, company_id: int) -> dict:
    items = [
        pack_header(session, p)
        for p in session.scalars(
            select(ManagementAccount)
            .where(ManagementAccount.company_id == company_id)
            .order_by(ManagementAccount.period_id.desc(), ManagementAccount.id.desc())
        )
    ]
    return {"items": items, "total": len(items)}


def _comments_by_section(session: Session, pack_id: int) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {code: [] for code in SECTION_CODES}
    for row in session.scalars(
        select(ManagementAccountComment)
        .where(ManagementAccountComment.pack_id == pack_id)
        .order_by(ManagementAccountComment.id)
    ):
        out.setdefault(row.section, []).append(
            {
                "id": row.id,
                "section": row.section,
                "line_code": row.line_code,
                "body": row.body,
                "author_user_id": row.author_user_id,
                "created_at": row.created_at,
            }
        )
    return out


def _variance_columns(pl_plain: dict, var: dict | None) -> tuple[dict, bool]:
    """Budget and variance per P&L line from the variance engine, and whether its actuals equal
    the statement's lines (month and year to date)."""
    if var is None:
        return {"available": False, "lines": {}}, True
    by_code = {line["code"]: line for line in pl_plain["lines"]}
    agrees = True
    lines = {}
    for line in var["lines"]:
        code = line["line_code"]
        lines[code] = {"month": line["month"], "ytd": line["ytd"]}
        statement_line = by_code.get(code)
        if statement_line is None:
            continue
        if line["month"]["actual_minor"] != statement_line["amount_minor"] or line["ytd"][
            "actual_minor"
        ] != statement_line["comparatives"].get("ytd", line["ytd"]["actual_minor"]):
            agrees = False
    return {"available": True, "budget_code": var["budget"]["code"], "lines": lines}, agrees


def compose_pack(session: Session, pack: ManagementAccount) -> dict:
    """The whole pack, computed live from the ledger now. Nothing here is stored."""
    company = session.get(Company, pack.company_id)
    period_row = _period_of(session, pack)
    start, end = period_row.start_date, period_row.end_date
    comments = _comments_by_section(session, pack.id)

    kpi = to_plain(kpis.generate_kpis(session, company.id, period_row))
    pl = statements.generate_profit_and_loss(session, company.id, start, end)
    bs = statements.generate_balance_sheet(session, company.id, end, compare=True)
    cf = cash_flow.generate_cash_flow(session, company.id, start, end)
    tb = statements.generate_trial_balance_columns(session, company.id, start, end)
    projects = projects_report.generate_project_profitability(session, company.id, end)

    budget = session.get(Budget, pack.budget_id) if pack.budget_id else None
    var = None
    if budget is not None:
        var = variance.generate_budget_variance(session, company.id, budget.id, start, end)
        var["company_code"] = company.code
    pl_plain = to_plain(pl)
    pl_plain["budget"], agrees = _variance_columns(pl_plain, var)

    version = None
    if pack.forecast_version_id:
        version = session.get(ForecastVersion, pack.forecast_version_id)
    outturn = None
    if version is not None:
        outturn = forecasts.forecast_outturn(session, version.id)
        outturn["company_code"] = company.code

    extra = build_integrity(
        [
            IntegrityCheck(
                "budget_variance_agrees_pl",
                agrees,
                "Budget-variance actuals equal the P&L statement lines (month and year to date)."
                if agrees
                else "Budget-variance actuals differ from the P&L statement lines.",
            )
        ]
    )
    integrity = merge_integrity(pl.integrity, bs.integrity, cf.integrity, tb.integrity, extra)

    data = {
        "kpis": kpi,
        "profit_and_loss": pl_plain,
        "balance_sheet": to_plain(bs),
        "cash_flow": to_plain(cf),
        "trial_balance": to_plain(tb),
        "project_profitability": projects,
        "budget_variance": var,
        "forecast": outturn,
    }
    notes = {
        "budget_variance": None if var is not None else "No budget is attached to this pack.",
        "forecast": None
        if outturn is not None
        else "No approved forecast version is attached to this pack.",
    }
    sections = {
        code: {
            "code": code,
            "title": title,
            "data": data[code],
            "note": notes.get(code),
            "comments": comments.get(code, []),
        }
        for code, title in SECTIONS
    }
    current = ledger_fingerprint(session, company.id, end)
    change = (
        describe_fingerprint_change(pack.issued_fingerprint, current)
        if pack.status == "issued" and pack.issued_fingerprint
        else {"changed": False, "entries_added": 0, "message": None}
    )
    return {
        **pack_header(session, pack),
        "company_code": company.code,
        "currency_code": company.functional_currency_code,
        "date_from": start,
        "date_to": end,
        "budget": budgets.budget_header(budget) if budget else None,
        "forecast_version": (outturn["version"] if outturn is not None else None),
        "ledger_fingerprint": current,
        "ledger_change": change,
        "integrity": to_plain(integrity),
        "labels": list(LABELS),
        "section_order": list(SECTION_CODES),
        "sections": sections,
    }


def open_pack(session: Session, pack_id: int) -> dict:
    """Open a pack: composed live; an issued pack carries the ledger-change warning if any."""
    return compose_pack(session, load_pack(session, pack_id))


__all__ = [
    "LABELS",
    "SECTIONS",
    "SECTION_CODES",
    "compose_pack",
    "create_pack",
    "issue_pack",
    "list_packs",
    "load_pack",
    "open_pack",
    "return_pack",
    "set_comments",
    "set_pack_references",
    "submit_pack",
]
