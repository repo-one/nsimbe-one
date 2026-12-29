"""Exports (Day 8 AC10): CSV for every statement, the trial balance, budget versus actual, project
profitability and the forecast; the management accounts pack as a ZIP of those CSVs (stdlib
`zipfile`, no new dependency). Server-side PDF and XLSX are not built (stated): the pack page
prints from the browser, and XLSX waits for the product owner's decision on a dependency.

Same engine, same figures: `export_report` calls the very engine function the screen calls
(`statements`, `cash_flow`, `generate_budget_variance`, `generate_project_profitability`,
`forecast_outturn`), turns the result into plain dicts with `to_plain` and writes it with a CSV
writer that adds no arithmetic; a test parses the file back and compares it with the engine output.
The pack ZIP writes the sections the pack composed (`pack.compose_pack`), by the same writers.

CSV conventions: UTF-8, header row first, CRLF line ends (csv module default). Money columns are
integer minor units (`*_minor`) plus a major-units text column (`amount`) with exactly 2 decimals;
percentages are the engine's 2-dp strings; empty = not applicable (a null with its reason is in
the JSON, not the CSV). Text cells beginning with = + - @ are prefixed with an apostrophe so a
spreadsheet cannot run them as formulas.

Every export writes a `report_runs` row (kind, parameters, format, who, when, ledger fingerprint)
and an audit row; the row holds no figure (plan D4). The ledger fingerprint is
`count:max_id:sum_debit` of the company's ledger entries with GL date up to the report date;
`describe_fingerprint_change` compares two of them.
"""

import csv
import dataclasses
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.errors import DocumentError
from app.engines.fpa import forecasts, variance
from app.engines.fpa._common import audit, load_company
from app.engines.reporting import cash_flow, statements
from app.engines.reporting import projects as projects_report
from app.engines.treasury._common import as_date, require_user
from app.models import FinancialPeriod, ForecastVersion, LedgerEntry, ReportRun

LABEL_UNAUDITED = "Management information — unaudited; VAT, CIS and corporation tax out of scope"
KINDS = (
    "trial-balance",
    "profit-and-loss",
    "balance-sheet",
    "cash-flow",
    "budget-variance",
    "project-profitability",
    "forecast",
)
PACK_KIND = "management-accounts"
CSV_TYPE = "text/csv; charset=utf-8"
ZIP_TYPE = "application/zip"
_FORMULA_PREFIXES = ("=", "+", "-", "@")


# --- helpers -----------------------------------------------------------------------------------


def to_plain(obj):
    """A dataclass / list / dict structure as plain dicts and lists (dates stay dates)."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_plain(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, dict):
        return {key: to_plain(value) for key, value in obj.items()}
    if isinstance(obj, list | tuple):
        return [to_plain(value) for value in obj]
    return obj


def minor_text(minor: int | None) -> str:
    """Integer minor units as major units with exactly 2 decimals ('-1234.50'); '' for None."""
    if minor is None:
        return ""
    sign = "-" if minor < 0 else ""
    return f"{sign}{abs(minor) // 100}.{abs(minor) % 100:02d}"


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _safe(value) -> str:
    """A text cell with spreadsheet formula injection neutralised (numbers pass through)."""
    text = _text(value)
    if text.startswith(_FORMULA_PREFIXES) and not _is_number(text):
        return "'" + text
    return text


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def write_csv(header: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe(cell) for cell in row])
    return buffer.getvalue()


# --- ledger fingerprint and run log -------------------------------------------------------------


def fingerprint_parts(session: Session, company_id: int, up_to: date) -> dict:
    count, max_id, sum_debit = session.execute(
        select(
            func.count(LedgerEntry.id),
            func.coalesce(func.max(LedgerEntry.id), 0),
            func.coalesce(func.sum(LedgerEntry.debit_minor), 0),
        ).where(LedgerEntry.company_id == company_id, LedgerEntry.gl_date <= up_to)
    ).one()
    return {"count": count, "max_id": max_id, "sum_debit_minor": sum_debit}


def ledger_fingerprint(session: Session, company_id: int, up_to: date) -> str:
    """`count:max_id:sum_debit` of the company's ledger entries with GL date <= `up_to`."""
    parts = fingerprint_parts(session, company_id, up_to)
    return f"{parts['count']}:{parts['max_id']}:{parts['sum_debit_minor']}"


def parse_fingerprint(text: str) -> dict:
    count, max_id, sum_debit = (int(part) for part in text.split(":"))
    return {"count": count, "max_id": max_id, "sum_debit_minor": sum_debit}


def describe_fingerprint_change(issued: str, current: str) -> dict:
    """`{changed, entries_added, message}`: the ledger has changed when the fingerprints differ."""
    if issued == current:
        return {"changed": False, "entries_added": 0, "message": None}
    added = parse_fingerprint(current)["count"] - parse_fingerprint(issued)["count"]
    entries = max(added, 0)
    return {
        "changed": True,
        "entries_added": entries,
        "message": f"the ledger has changed since this pack was issued ({entries} entries)",
    }


def record_report_run(
    session: Session,
    user_id: int,
    company_id: int,
    kind: str,
    parameters: dict,
    fmt: str,
    up_to: date,
    *,
    management_account_id: int | None = None,
) -> ReportRun:
    """Insert the (figure-free) `report_runs` row and its audit row; returns the run."""
    run = ReportRun(
        company_id=company_id,
        kind=kind,
        parameters=json.dumps(parameters, sort_keys=True, default=str),
        format=fmt,
        ledger_fingerprint=ledger_fingerprint(session, company_id, up_to),
        management_account_id=management_account_id,
        generated_by_user_id=user_id,
    )
    session.add(run)
    session.flush()
    audit(
        session,
        user_id,
        [company_id],
        "report_run",
        run.id,
        "exported" if fmt in ("csv", "zip") else "generated",
        kind=kind,
        format=fmt,
        management_account_id=management_account_id,
    )
    return run


def list_report_runs(session: Session, company_id: int, limit: int = 200) -> dict:
    """The company's report runs, newest first (serves `GET /exports`)."""
    rows = session.scalars(
        select(ReportRun)
        .where(ReportRun.company_id == company_id)
        .order_by(ReportRun.id.desc())
        .limit(limit)
    ).all()
    items = [
        {
            "id": r.id,
            "company_id": r.company_id,
            "kind": r.kind,
            "parameters": json.loads(r.parameters),
            "format": r.format,
            "ledger_fingerprint": r.ledger_fingerprint,
            "management_account_id": r.management_account_id,
            "generated_by_user_id": r.generated_by_user_id,
            "generated_at": r.generated_at,
        }
        for r in rows
    ]
    return {"items": items, "total": len(items)}


# --- CSV writers (plain dicts in, text out; no arithmetic) ----------------------------------------


def csv_statement(data: dict) -> str:
    """A profit and loss, balance sheet or cash flow (the `to_plain` of a `Statement`)."""
    comparative_keys = sorted({key for line in data["lines"] for key in line["comparatives"]})
    header = [
        "company",
        "currency",
        "statement",
        "date_from",
        "date_to",
        "line_code",
        "label",
        "line_type",
        "amount_minor",
        "amount",
        *[f"{key}_minor" for key in comparative_keys],
    ]
    rows = [
        [
            data["company_code"],
            data["currency_code"],
            data["statement"],
            data["date_from"],
            data["date_to"],
            line["code"],
            line["label"],
            line["line_type"],
            line["amount_minor"],
            minor_text(line["amount_minor"]),
            *[line["comparatives"].get(key) for key in comparative_keys],
        ]
        for line in data["lines"]
    ]
    return write_csv(header, rows)


def csv_trial_balance(data: dict) -> str:
    """The trial balance with opening, period and closing columns (a `TrialBalanceColumns`)."""
    columns = [
        "opening_debit_minor",
        "opening_credit_minor",
        "period_debit_minor",
        "period_credit_minor",
        "closing_debit_minor",
        "closing_credit_minor",
    ]
    header = [
        "company",
        "currency",
        "date_from",
        "date_to",
        "account_code",
        "account_name",
        "account_type",
        *columns,
    ]
    rows = [
        [
            data["company_code"],
            data["currency_code"],
            data["date_from"],
            data["date_to"],
            row["code"],
            row["name"],
            row["account_type"],
            *[row[c] for c in columns],
        ]
        for row in data["rows"]
    ]
    rows.append(
        [
            data["company_code"],
            data["currency_code"],
            data["date_from"],
            data["date_to"],
            "TOTAL",
            "Total",
            "",
            data["opening_debit_total_minor"],
            data["opening_credit_total_minor"],
            data["period_debit_total_minor"],
            data["period_credit_total_minor"],
            data["closing_debit_total_minor"],
            data["closing_credit_total_minor"],
        ]
    )
    return write_csv(header, rows)


_VARIANCE_FIELDS = (
    "actual_minor",
    "budget_minor",
    "variance_minor",
    "variance_pct",
    "status",
)


def csv_budget_variance(data: dict) -> str:
    """Budget versus actual: account rows, line rows and the profit row, month and YTD."""
    header = [
        "company",
        "currency",
        "budget_code",
        "date_from",
        "date_to",
        "level",
        "code",
        "label",
        "nature",
        *[f"month_{f}" for f in _VARIANCE_FIELDS],
        *[f"ytd_{f}" for f in _VARIANCE_FIELDS],
    ]

    def build(level, code, label, nature, item):
        return [
            data["company_code"],
            data["currency_code"],
            data["budget"]["code"],
            data["date_from"],
            data["date_to"],
            level,
            code,
            label,
            nature,
            *[item["month"][f] for f in _VARIANCE_FIELDS],
            *[item["ytd"][f] for f in _VARIANCE_FIELDS],
        ]

    rows = [
        build("account", a["account_code"], a["account_name"], a["nature"], a)
        for a in data["accounts"]
    ]
    rows += [build("line", x["line_code"], x["label"], "profit effect", x) for x in data["lines"]]
    rows.append(
        build("profit", "profit", "Profit (presentation signs)", "profit effect", data["profit"])
    )
    return write_csv(header, rows)


_F_KEYS = (
    "contract_value_minor",
    "original_budget_minor",
    "original_margin_minor",
    "original_margin_pct",
    "actual_cost_to_date_minor",
    "open_commitments_minor",
    "actual_plus_committed_minor",
    "actual_plus_committed_over_original_budget_minor",
    "overrun_flag",
    "uncommitted_estimate_to_complete_minor",
    "revised_estimated_total_cost_eac_minor",
    "cost_to_complete_etc_minor",
    "forecast_overrun_vs_budget_minor",
    "forecast_overrun_pct_of_budget_pct",
    "revised_forecast_margin_minor",
    "revised_margin_pct",
    "margin_erosion_minor",
    "margin_erosion_pp",
    "onerous_contract_provision_minor",
    "percent_complete_cost_to_cost_pct",
    "earned_revenue_to_date_minor",
    "earned_margin_to_date_minor",
    "billed_to_date_minor",
    "contract_asset_under_billed_minor",
)


def csv_project_profitability(data: dict) -> str:
    """One row per project: Day 6's figures (the 24 scenario-F keys), the separately shown take-on
    and the ledger tie-out. WIP columns are illustrative, not posted."""
    header = [
        "company",
        "currency",
        "as_at",
        "project_code",
        "project_name",
        "status",
        *_F_KEYS,
        "contract_position",
        "take_on_actual_cost_minor",
        "take_on_billed_minor",
        "posted_actual_cost_minor",
        "posted_revenue_minor",
        "tie_out_agrees",
        "wip_label",
        "take_on_label",
    ]
    rows = [
        [
            data["company_code"],
            data["currency_code"],
            data["as_at"],
            r["project_code"],
            r["project_name"],
            r["status"],
            *[r["figures"].get(key) for key in _F_KEYS],
            r["contract_position"],
            r["take_on"]["actual_cost_minor"],
            r["take_on"]["billed_minor"],
            r["tie_out"]["posted_actual_cost_minor"],
            r["tie_out"]["posted_revenue_minor"],
            r["tie_out"]["agrees"],
            r["wip"]["label"],
            r["take_on"]["label"],
        ]
        for r in data["items"]
    ]
    return write_csv(header, rows)


def csv_forecast(data: dict) -> str:
    """The forecast outturn: months (actual from the ledger / forecast stored), full-year outturn
    against budget, then a profit row."""
    month_columns = [f"{m['period']} ({m['source']})" for m in data["months"]]
    header = [
        "company",
        "currency",
        "forecast_code",
        "status",
        "account_code",
        "account_name",
        "nature",
        *month_columns,
        "actual_to_date_minor",
        "forecast_remaining_minor",
        "outturn_minor",
        "budget_minor",
        "variance_minor",
        "variance_pct",
        "variance_status",
    ]
    version = data["version"]
    rows = [
        [
            data["company_code"],
            data["currency_code"],
            version["code"],
            version["status"],
            a["account_code"],
            a["account_name"],
            a["nature"],
            *[m["amount_minor"] for m in a["months"]],
            a["actual_to_date_minor"],
            a["forecast_remaining_minor"],
            a["outturn_minor"],
            a["budget_minor"],
            a["variance_minor"],
            a["variance_pct"],
            a["status"],
        ]
        for a in data["accounts"]
    ]
    profit = data["profit"]
    rows.append(
        [
            data["company_code"],
            data["currency_code"],
            version["code"],
            version["status"],
            "PROFIT",
            "Profit (presentation signs)",
            "profit effect",
            *[""] * len(month_columns),
            profit["actual_to_date_minor"],
            profit["outturn_minor"] - profit["actual_to_date_minor"],
            profit["outturn_minor"],
            profit["budget_minor"],
            profit["variance_minor"],
            profit["variance_pct"],
            profit["status"],
        ]
    )
    return write_csv(header, rows)


def csv_kpis(data: dict) -> str:
    header = ["company", "currency", "period", "kpi", "label", "unit", "month", "ytd", "formula"]
    rows = [
        [
            data["company_code"],
            data["currency_code"],
            data["period"],
            k["code"],
            k["label"],
            k["unit"],
            k["month"],
            k["ytd"],
            k["formula"],
        ]
        for k in data["kpis"]
    ]
    return write_csv(header, rows)


# --- single-report export ------------------------------------------------------------------------


@dataclass(frozen=True)
class ExportResult:
    kind: str
    filename: str
    content_type: str
    content: bytes
    run_id: int
    ledger_fingerprint: str
    company_id: int


def _as_bool(value) -> bool:
    return bool(value)


def _build(session: Session, kind: str, company_id: int, params: dict):
    """(engine result as plain dict, csv writer, up_to date, label date, parameters) for `kind`."""
    company = load_company(session, company_id)
    if kind == "trial-balance":
        date_from, date_to = (
            as_date(params.get("date_from"), "date_from"),
            as_date(params.get("date_to"), "date_to"),
        )
        result = statements.generate_trial_balance_columns(
            session,
            company.id,
            date_from,
            date_to,
            include_zero=_as_bool(params.get("include_zero")),
        )
        return (
            to_plain(result),
            csv_trial_balance,
            date_to,
            {
                "date_from": date_from,
                "date_to": date_to,
                "include_zero": _as_bool(params.get("include_zero")),
            },
        )
    if kind in ("profit-and-loss", "cash-flow"):
        date_from, date_to = (
            as_date(params.get("date_from"), "date_from"),
            as_date(params.get("date_to"), "date_to"),
        )
        engine = (
            statements.generate_profit_and_loss
            if kind == "profit-and-loss"
            else cash_flow.generate_cash_flow
        )
        show_zero = _as_bool(params.get("show_zero"))
        result = engine(session, company.id, date_from, date_to, show_zero=show_zero)
        return (
            to_plain(result),
            csv_statement,
            date_to,
            {
                "date_from": date_from,
                "date_to": date_to,
                "show_zero": show_zero,
            },
        )
    if kind == "balance-sheet":
        as_at = as_date(params.get("as_at"), "as_at")
        compare, show_zero = _as_bool(params.get("compare")), _as_bool(params.get("show_zero"))
        result = statements.generate_balance_sheet(
            session, company.id, as_at, compare=compare, show_zero=show_zero
        )
        return (
            to_plain(result),
            csv_statement,
            as_at,
            {
                "as_at": as_at,
                "compare": compare,
                "show_zero": show_zero,
            },
        )
    if kind == "budget-variance":
        date_from, date_to = (
            as_date(params.get("date_from"), "date_from"),
            as_date(params.get("date_to"), "date_to"),
        )
        result = variance.generate_budget_variance(
            session, company.id, params.get("budget_id"), date_from, date_to
        )
        result["company_code"] = company.code
        return (
            result,
            csv_budget_variance,
            date_to,
            {
                "budget_id": params.get("budget_id"),
                "date_from": date_from,
                "date_to": date_to,
            },
        )
    if kind == "project-profitability":
        as_at = as_date(params.get("as_at"), "as_at")
        result = projects_report.generate_project_profitability(session, company.id, as_at)
        return result, csv_project_profitability, as_at, {"as_at": as_at}
    if kind == "forecast":
        version = session.get(ForecastVersion, params.get("version_id"))
        if version is None or version.company_id != company.id:
            raise DocumentError("not_found", "Forecast version not found.", 404)
        result = forecasts.forecast_outturn(session, version.id)
        result["company_code"] = company.code
        through = session.get(FinancialPeriod, version.actuals_through_period_id)
        return result, csv_forecast, through.end_date, {"version_id": version.id}
    raise DocumentError(
        "invalid_kind", f"Export kind must be one of {', '.join(KINDS)}.", 422, {"kinds": KINDS}
    )


def export_report(
    session: Session, user_id: int, kind: str, company_id: int, **params
) -> ExportResult:
    """Generate `kind` for the company with the engine the screen uses and return it as CSV,
    writing the `report_runs` and audit rows. Parameters by kind: trial-balance
    (date_from, date_to, include_zero), profit-and-loss / cash-flow (date_from, date_to, show_zero),
    balance-sheet (as_at, compare, show_zero), budget-variance (budget_id, date_from, date_to),
    project-profitability (as_at), forecast (version_id)."""
    require_user(session, user_id)
    data, writer, up_to, parameters = _build(session, kind, company_id, params)
    text = writer(data)
    run = record_report_run(session, user_id, company_id, kind, parameters, "csv", up_to)
    company_code = data.get("company_code", str(company_id))
    return ExportResult(
        kind=kind,
        filename=f"{company_code}_{kind}_{up_to.isoformat()}.csv",
        content_type=CSV_TYPE,
        content=text.encode("utf-8"),
        run_id=run.id,
        ledger_fingerprint=run.ledger_fingerprint,
        company_id=company_id,
    )


# --- pack ZIP ------------------------------------------------------------------------------------

PACK_FILES = (
    ("01-kpis.csv", "kpis", csv_kpis),
    ("02-profit-and-loss.csv", "profit_and_loss", csv_statement),
    ("03-balance-sheet.csv", "balance_sheet", csv_statement),
    ("04-cash-flow.csv", "cash_flow", csv_statement),
    ("05-trial-balance.csv", "trial_balance", csv_trial_balance),
    ("06-project-profitability.csv", "project_profitability", csv_project_profitability),
    ("07-budget-variance.csv", "budget_variance", csv_budget_variance),
    ("08-forecast.csv", "forecast", csv_forecast),
)


def _pack_readme(pack: dict, comments: list[str]) -> str:
    lines = [
        f"Management accounts pack: {pack['company_code']} {pack['period']} ({pack['status']})",
        LABEL_UNAUDITED,
        "",
        *pack["labels"],
        "",
        f"Ledger fingerprint (count:max_id:sum_debit, up to {pack['date_to']}): "
        f"{pack['ledger_fingerprint']}",
        "Every file is generated by the same engine calls as the pack on screen; no figure is "
        "stored anywhere. Money columns are minor units (*_minor) and, where shown, major units.",
    ]
    if pack.get("ledger_change", {}).get("changed"):
        lines.append(pack["ledger_change"]["message"])
    if comments:
        lines += ["", "Commentary:", *comments]
    return "\n".join(lines) + "\n"


def export_pack_zip(session: Session, user_id: int, pack_id: int) -> ExportResult:
    """The pack as a ZIP: one CSV per section (written from the sections the pack composed), a
    README with the honesty labels, the fingerprint and the commentary, and a manifest with each
    file's SHA-256. Writes one `report_runs` row (format zip) linked to the pack."""
    from app.engines.reporting import pack as pack_engine

    require_user(session, user_id)
    pack_row = pack_engine.load_pack(session, pack_id)
    composed = pack_engine.compose_pack(session, pack_row)
    files: dict[str, bytes] = {}
    for name, section, writer in PACK_FILES:
        data = composed["sections"].get(section, {}).get("data")
        if data is None:
            continue
        files[name] = writer(data).encode("utf-8")
    comments = [
        f"[{section}] {c['body']}"
        for section, body in composed["sections"].items()
        for c in body["comments"]
    ]
    files["README.txt"] = _pack_readme(composed, comments).encode("utf-8")
    manifest = {
        "company": composed["company_code"],
        "period": composed["period"],
        "pack_id": pack_row.id,
        "status": composed["status"],
        "ledger_fingerprint": composed["ledger_fingerprint"],
        "label": LABEL_UNAUDITED,
        "files": [
            {"name": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            for name, content in files.items()
        ],
    }
    files["manifest.json"] = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    run = record_report_run(
        session,
        user_id,
        pack_row.company_id,
        PACK_KIND,
        {"pack_id": pack_row.id, "period": composed["period"], "status": composed["status"]},
        "zip",
        composed["date_to"],
        management_account_id=pack_row.id,
    )
    return ExportResult(
        kind=PACK_KIND,
        filename=f"{composed['company_code']}_management-accounts_{composed['period']}.zip",
        content_type=ZIP_TYPE,
        content=buffer.getvalue(),
        run_id=run.id,
        ledger_fingerprint=run.ledger_fingerprint,
        company_id=pack_row.company_id,
    )
